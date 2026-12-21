import base64
import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.responses import RedirectResponse

from app.auth import AuthIdentity, get_identity
from app.models import Membership, OAuthAttempt, PlatformAccount
from app.token_vault import encrypt_token
from database.session import get_db

router = APIRouter(prefix="/api/integrations", tags=["integrations"])
META_SCOPES = (
    "pages_show_list,pages_read_engagement,pages_manage_posts,"
    "instagram_basic,instagram_content_publish"
)


def _meta_config() -> tuple[str, str, str, str]:
    values = (
        os.getenv("META_APP_ID"),
        os.getenv("META_APP_SECRET"),
        os.getenv("META_REDIRECT_URI"),
        os.getenv("META_GRAPH_API_VERSION", "v27.0"),
    )
    if not all(values[:3]):
        raise HTTPException(status_code=503, detail="Meta integration is not configured.")
    return values  # type: ignore[return-value]


def _require_admin(identity: AuthIdentity) -> None:
    if identity.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403, detail="Only workspace admins can manage platform accounts."
        )


def _provider_config(provider: str) -> dict[str, str]:
    configs = {
        "linkedin": {
            "client_id": "LINKEDIN_CLIENT_ID",
            "client_secret": "LINKEDIN_CLIENT_SECRET",
            "redirect_uri": "LINKEDIN_REDIRECT_URI",
            "scopes": "openid profile w_member_social",
            "authorize": "https://www.linkedin.com/oauth/v2/authorization",
            "token": "https://www.linkedin.com/oauth/v2/accessToken",
        },
        "x": {
            "client_id": "X_CLIENT_ID",
            "client_secret": "X_CLIENT_SECRET",
            "redirect_uri": "X_REDIRECT_URI",
            "scopes": "tweet.read tweet.write users.read offline.access",
            "authorize": "https://x.com/i/oauth2/authorize",
            "token": "https://api.x.com/2/oauth2/token",
        },
        "tiktok": {
            "client_id": "TIKTOK_CLIENT_KEY",
            "client_secret": "TIKTOK_CLIENT_SECRET",
            "redirect_uri": "TIKTOK_REDIRECT_URI",
            "scopes": "user.info.basic,video.upload",
            "authorize": "https://www.tiktok.com/v2/auth/authorize/",
            "token": "https://open.tiktokapis.com/v2/oauth/token/",
        },
    }
    config = configs.get(provider)
    if config is None:
        raise HTTPException(status_code=404, detail="Unsupported platform provider.")
    resolved = {
        key: os.getenv(value, "")
        for key, value in config.items()
        if key not in {"authorize", "token"}
    }
    resolved.update({key: config[key] for key in ("authorize", "token")})
    if not all(resolved[key] for key in ("client_id", "client_secret", "redirect_uri")):
        raise HTTPException(
            status_code=503, detail=f"{provider.title()} integration is not configured."
        )
    if not os.getenv("TOKEN_ENCRYPTION_KEY"):
        raise HTTPException(status_code=503, detail="TOKEN_ENCRYPTION_KEY must be configured.")
    return resolved


def _frontend_redirect(
    result: str, detail: str | None = None, provider: str | None = None
) -> RedirectResponse:
    target = os.getenv("FRONTEND_URL", "http://127.0.0.1:8000/posts")
    query = {"integration": result}
    if detail:
        query["detail"] = detail[:300]
    if provider:
        query["provider"] = provider
    separator = "&" if "?" in target else "?"
    return RedirectResponse(f"{target}{separator}{urlencode(query)}", status_code=303)


@router.get("/accounts")
def list_accounts(
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    accounts = db.scalars(
        select(PlatformAccount)
        .where(PlatformAccount.tenant_id == identity.tenant_id)
        .order_by(PlatformAccount.platform, PlatformAccount.display_name)
    ).all()
    configured = {
        "meta": all(
            os.getenv(key)
            for key in (
                "META_APP_ID",
                "META_APP_SECRET",
                "META_REDIRECT_URI",
                "TOKEN_ENCRYPTION_KEY",
            )
        ),
        **{
            provider: all(
                os.getenv(key)
                for key in (
                    f"{prefix}_CLIENT_ID" if provider != "tiktok" else "TIKTOK_CLIENT_KEY",
                    f"{prefix}_CLIENT_SECRET",
                    f"{prefix}_REDIRECT_URI",
                    "TOKEN_ENCRYPTION_KEY",
                )
            )
            for provider, prefix in (("linkedin", "LINKEDIN"), ("x", "X"), ("tiktok", "TIKTOK"))
        },
    }
    return {
        "providers": configured,
        "manual_platforms": ["WhatsApp Business"],
        "meta_configured": configured["meta"],
        "accounts": [
            {
                "id": account.id,
                "platform": account.platform,
                "external_id": account.external_id,
                "display_name": account.display_name,
                "expires_at": account.expires_at,
                "platform_data": account.platform_data,
            }
            for account in accounts
        ],
    }


@router.get("/meta/authorize")
def authorize_meta(
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    _require_admin(identity)
    app_id, _, redirect_uri, version = _meta_config()
    if not os.getenv("TOKEN_ENCRYPTION_KEY"):
        raise HTTPException(status_code=503, detail="TOKEN_ENCRYPTION_KEY must be configured.")
    state = secrets.token_urlsafe(32)
    db.add(
        OAuthAttempt(
            state=state,
            tenant_id=identity.tenant_id,
            user_id=identity.user_id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
    )
    db.commit()
    query = urlencode(
        {
            "client_id": app_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "scope": META_SCOPES,
            "response_type": "code",
        }
    )
    return {"authorization_url": f"https://www.facebook.com/{version}/dialog/oauth?{query}"}


@router.get("/providers/{provider}/authorize")
def authorize_provider(
    provider: str,
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    provider = provider.lower()
    _require_admin(identity)
    config = _provider_config(provider)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64) if provider == "x" else None
    db.add(
        OAuthAttempt(
            state=state,
            platform=provider.title(),
            tenant_id=identity.tenant_id,
            user_id=identity.user_id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            code_verifier=verifier,
        )
    )
    db.commit()
    params = {
        "client_id": config["client_id"],
        "redirect_uri": config["redirect_uri"],
        "response_type": "code",
        "scope": config["scopes"],
        "state": state,
    }
    if provider == "x":
        params["code_challenge"] = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        params["code_challenge_method"] = "S256"
    if provider == "tiktok":
        params["client_key"] = params.pop("client_id")
    return {"authorization_url": f"{config['authorize']}?{urlencode(params)}"}


@router.get("/providers/{provider}/callback")
async def provider_callback(
    provider: str,
    state: str = Query(min_length=32, max_length=96),
    code: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    provider = provider.lower()
    attempt = db.get(OAuthAttempt, state)
    if (
        attempt is None
        or attempt.platform.lower() != provider
        or attempt.expires_at <= datetime.now(timezone.utc)
    ):
        return _frontend_redirect(
            "error", f"{provider.title()} authorization expired. Start again."
        )
    tenant_id, user_id, verifier = attempt.tenant_id, attempt.user_id, attempt.code_verifier
    db.delete(attempt)
    db.commit()
    if error or not code:
        return _frontend_redirect("error", f"{provider.title()} authorization was cancelled.")
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.tenant_id == tenant_id,
            Membership.role.in_(["owner", "admin"]),
        )
    )
    if membership is None:
        return _frontend_redirect("error", "Workspace admin access changed during authorization.")

    config = _provider_config(provider)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            token_response = await _exchange_provider_code(client, provider, config, code, verifier)
            access_token = token_response["access_token"]
            profile = await _provider_profile(client, provider, access_token)
        external_id, display_name = profile
    except (httpx.HTTPError, KeyError, ValueError):
        return _frontend_redirect(
            "error", f"Could not finish {provider.title()} account authorization."
        )

    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=int(token_response.get("expires_in", 3600))
    )
    _save_account(
        db,
        tenant_id,
        provider.title(),
        external_id,
        display_name,
        access_token,
        expires_at,
        refresh_token=token_response.get("refresh_token"),
        platform_data={"username": display_name},
    )
    db.commit()
    return _frontend_redirect("connected", provider=provider)


async def _exchange_provider_code(
    client: httpx.AsyncClient,
    provider: str,
    config: dict[str, str],
    code: str,
    verifier: str | None,
) -> dict[str, object]:
    if provider == "linkedin":
        response = await client.post(
            config["token"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": config["redirect_uri"],
                "client_id": config["client_id"],
                "client_secret": config["client_secret"],
            },
        )
    elif provider == "x":
        response = await client.post(
            config["token"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": config["redirect_uri"],
                "client_id": config["client_id"],
                "code_verifier": verifier,
            },
            auth=(config["client_id"], config["client_secret"]),
        )
    else:
        response = await client.post(
            config["token"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": config["redirect_uri"],
                "client_key": config["client_id"],
                "client_secret": config["client_secret"],
            },
        )
    response.raise_for_status()
    result = response.json()
    return result.get("data", result) if provider == "tiktok" else result


async def _provider_profile(
    client: httpx.AsyncClient,
    provider: str,
    access_token: str,
) -> tuple[str, str]:
    if provider == "linkedin":
        response = await client.get(
            "https://api.linkedin.com/v2/userinfo",
            headers={
                "Authorization": f"Bearer {access_token}",
            },
        )
        response.raise_for_status()
        profile = response.json()
        return str(profile["sub"]), profile.get("name") or str(profile["sub"])
    if provider == "x":
        response = await client.get(
            "https://api.x.com/2/users/me",
            params={"user.fields": "name,username"},
            headers={
                "Authorization": f"Bearer {access_token}",
            },
        )
        response.raise_for_status()
        profile = response.json()["data"]
        return str(profile["id"]), "@" + profile.get("username", profile["id"])
    response = await client.get(
        "https://open.tiktokapis.com/v2/user/info/",
        params={
            "fields": "open_id,display_name,avatar_url",
        },
        headers={"Authorization": f"Bearer {access_token}"},
    )
    response.raise_for_status()
    profile = response.json()["data"]["user"]
    return str(profile["open_id"]), profile.get("display_name") or profile["open_id"]


@router.get("/meta/callback")
async def meta_callback(
    state: str = Query(min_length=32, max_length=64),
    code: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    attempt = db.get(OAuthAttempt, state)
    if (
        attempt is None
        or attempt.platform != "Meta"
        or attempt.expires_at <= datetime.now(timezone.utc)
    ):
        if attempt is not None:
            db.delete(attempt)
            db.commit()
        return _frontend_redirect(
            "error", "The Meta authorization request expired. Please try again."
        )
    tenant_id, user_id = attempt.tenant_id, attempt.user_id
    db.delete(attempt)
    db.commit()
    if error or not code:
        return _frontend_redirect("error", "Meta authorization was cancelled or denied.")
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.tenant_id == tenant_id,
            Membership.role.in_(["owner", "admin"]),
        )
    )
    if membership is None:
        return _frontend_redirect("error", "Workspace admin access changed during authorization.")

    app_id, app_secret, redirect_uri, version = _meta_config()
    base = f"https://graph.facebook.com/{version}"
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                f"{base}/oauth/access_token",
                params={
                    "client_id": app_id,
                    "client_secret": app_secret,
                    "redirect_uri": redirect_uri,
                    "code": code,
                },
            )
            response.raise_for_status()
            short_token = response.json()["access_token"]
            response = await client.get(
                f"{base}/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": app_id,
                    "client_secret": app_secret,
                    "fb_exchange_token": short_token,
                },
            )
            response.raise_for_status()
            token_data = response.json()
            user_token = token_data["access_token"]
            response = await client.get(
                f"{base}/me/accounts",
                params={
                    "fields": "id,name,access_token,instagram_business_account{id,username}",
                    "limit": 100,
                    "access_token": user_token,
                },
            )
            response.raise_for_status()
            pages = response.json().get("data", [])
    except (httpx.HTTPError, KeyError, ValueError):
        return _frontend_redirect("error", "Meta could not complete account authorization.")

    if not pages:
        return _frontend_redirect("error", "No manageable Facebook Pages were granted.")

    expires_in = int(token_data.get("expires_in") or 0)
    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=expires_in) if expires_in > 0 else None
    )
    for page in pages:
        if not all(page.get(key) for key in ("id", "name", "access_token")):
            continue
        _save_account(
            db, tenant_id, "Facebook", page["id"], page["name"], page["access_token"], expires_at
        )
        instagram = page.get("instagram_business_account") or {}
        if instagram.get("id"):
            _save_account(
                db,
                tenant_id,
                "Instagram",
                instagram["id"],
                instagram.get("username") or page["name"],
                page["access_token"],
                expires_at,
                {"page_id": page["id"]},
            )
    db.commit()
    return _frontend_redirect("connected")


def _save_account(
    db: Session,
    tenant_id: UUID,
    platform: str,
    external_id: str,
    display_name: str,
    access_token: str,
    expires_at: datetime | None,
    platform_data: dict[str, str] | None = None,
    refresh_token: str | None = None,
) -> None:
    account = db.scalar(
        select(PlatformAccount).where(
            PlatformAccount.tenant_id == tenant_id,
            PlatformAccount.platform == platform,
            PlatformAccount.external_id == external_id,
        )
    )
    if account is None:
        account = PlatformAccount(
            tenant_id=tenant_id,
            platform=platform,
            external_id=external_id,
            display_name=display_name,
            access_token_encrypted=encrypt_token(access_token),
        )
        db.add(account)
    account.display_name = display_name
    account.access_token_encrypted = encrypt_token(access_token)
    if refresh_token:
        account.refresh_token_encrypted = encrypt_token(refresh_token)
    account.expires_at = expires_at
    account.platform_data = platform_data or {}


@router.delete("/accounts/{account_id}", status_code=204)
def disconnect_account(
    account_id: UUID,
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> None:
    _require_admin(identity)
    account = db.get(PlatformAccount, account_id)
    if account is None or account.tenant_id != identity.tenant_id:
        raise HTTPException(status_code=404, detail="Platform account not found.")
    db.delete(account)
    db.commit()

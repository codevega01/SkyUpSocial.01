import os
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import SESSION_COOKIE_NAME, AuthIdentity, get_optional_identity
from app.config import publishing_enabled
from app.models import Membership, PlatformAccount, Post, Publication, Tenant, User
from database.session import get_db

router = APIRouter(tags=["pages"], include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))

PLATFORM_ICONS = {
    "TikTok": "tiktok",
    "Facebook": "facebook",
    "Instagram": "instagram",
    "X": "x",
    "LinkedIn": "linkedin",
    "WhatsApp Business": "whatsapp",
    "Meta": "meta",
}
ALL_PLATFORMS = ["TikTok", "Facebook", "Instagram", "X", "LinkedIn", "WhatsApp Business"]
STATUS_LABELS = {
    "pending_approval": ("Pending approval", "g"),
    "approved": ("Approved", ""),
    "rejected": ("Rejected", "w"),
    "posted": ("Posted", ""),
}


def _require_page_identity(
    identity: AuthIdentity | None, db: Session
) -> tuple[AuthIdentity, Tenant] | RedirectResponse:
    if identity is None:
        return RedirectResponse("/login", status_code=303)
    tenant = db.get(Tenant, identity.tenant_id)
    if tenant is None:
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return response
    return identity, tenant


@router.get("/login", response_class=HTMLResponse)
def login_page(
    request: Request,
    identity: AuthIdentity | None = Depends(get_optional_identity),
) -> Response:
    if identity is not None and not ({"join", "invite"} & request.query_params.keys()):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="auth.html",
        context={"invite_code_required": bool(os.getenv("REGISTRATION_INVITE_CODE"))},
    )


@router.post("/logout")
def logout_page() -> RedirectResponse:
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return response


@router.get("/", response_class=HTMLResponse)
def compose_page(
    request: Request,
    identity: AuthIdentity | None = Depends(get_optional_identity),
    db: Session = Depends(get_db),
) -> Response:
    resolved = _require_page_identity(identity, db)
    if isinstance(resolved, RedirectResponse):
        return resolved
    auth, tenant = resolved

    accounts_db = db.scalars(
        select(PlatformAccount)
        .where(PlatformAccount.tenant_id == auth.tenant_id)
        .order_by(PlatformAccount.platform, PlatformAccount.display_name)
    ).all()
    accounts_by_platform: dict[str, list[dict[str, str]]] = {}
    for acc in accounts_db:
        accounts_by_platform.setdefault(acc.platform, []).append(
            {"id": str(acc.id), "display_name": acc.display_name}
        )
    platforms = [
        {
            "name": name,
            "icon": PLATFORM_ICONS[name],
            "connected": name in accounts_by_platform,
            "accounts": accounts_by_platform.get(name, []),
        }
        for name in ALL_PLATFORMS
    ]
    return templates.TemplateResponse(
        request=request,
        name="compose.html",
        context={
            "active_page": "compose",
            "tenant": tenant,
            "platforms": platforms,
            "accounts_by_platform": accounts_by_platform,
        },
    )


@router.get("/posts", response_class=HTMLResponse)
def posts_page(
    request: Request,
    status: str = "all",
    integration: str | None = None,
    detail: str | None = None,
    provider: str | None = None,
    identity: AuthIdentity | None = Depends(get_optional_identity),
    db: Session = Depends(get_db),
) -> Response:
    resolved = _require_page_identity(identity, db)
    if isinstance(resolved, RedirectResponse):
        return resolved
    auth, tenant = resolved

    accounts_db = db.scalars(
        select(PlatformAccount)
        .where(PlatformAccount.tenant_id == auth.tenant_id)
        .order_by(PlatformAccount.platform, PlatformAccount.display_name)
    ).all()
    meta_ready = all(
        os.getenv(k)
        for k in ("META_APP_ID", "META_APP_SECRET", "META_REDIRECT_URI", "TOKEN_ENCRYPTION_KEY")
    )
    provider_cards = [
        {
            "name": "Meta (Facebook Pages + Instagram)",
            "icon": "meta",
            "ready": meta_ready,
            "authorize_url": "/api/integrations/meta/authorize",
        }
    ]
    for prov, prefix, label in (
        ("linkedin", "LINKEDIN", "LinkedIn"),
        ("x", "X", "X"),
        ("tiktok", "TIKTOK", "TikTok"),
    ):
        id_key = "TIKTOK_CLIENT_KEY" if prov == "tiktok" else f"{prefix}_CLIENT_ID"
        ready = all(
            os.getenv(k)
            for k in (
                id_key,
                f"{prefix}_CLIENT_SECRET",
                f"{prefix}_REDIRECT_URI",
                "TOKEN_ENCRYPTION_KEY",
            )
        )
        provider_cards.append(
            {
                "name": label,
                "icon": prov,
                "ready": ready,
                "authorize_url": f"/api/integrations/providers/{prov}/authorize",
            }
        )

    accounts = [
        {
            "id": str(acc.id),
            "platform": acc.platform,
            "display_name": acc.display_name,
            "icon": PLATFORM_ICONS.get(acc.platform, "meta"),
        }
        for acc in accounts_db
    ]

    valid_filters = {"all", "pending_approval", "approved", "rejected", "posted"}
    status_filter = status if status in valid_filters else "all"

    stmt = select(Post).where(Post.tenant_id == auth.tenant_id).order_by(Post.created_at.desc())
    if status_filter != "all":
        stmt = stmt.where(Post.status == status_filter)
    posts = list(db.scalars(stmt).all())

    by_post: dict[UUID, list[Publication]] = {}
    if posts:
        pubs = db.scalars(
            select(Publication).where(Publication.post_id.in_([p.id for p in posts]))
        ).all()
        for pub in pubs:
            by_post.setdefault(pub.post_id, []).append(pub)

    can_review = auth.role in {"owner", "admin"}
    rows = []
    for post in posts:
        pubs = by_post.get(post.id, [])
        detail_parts = [post.media_name] if post.media_name else []
        for pub in pubs:
            part = f"{pub.platform}: {pub.status}"
            if pub.error:
                part += f" ({pub.error})"
            detail_parts.append(part)
        status_label, status_class = STATUS_LABELS.get(post.status, ("Unknown", "g"))
        manual = [pub for pub in pubs if pub.status in {"manual_required", "draft_sent"}]
        if manual:
            status_label = "Awaiting manual posting"
        when_dt = post.scheduled_at or post.created_at
        when_prefix = "Scheduled: " if post.scheduled_at else ""
        rows.append(
            {
                "id": str(post.id),
                "title": ("Article: " if post.kind == "article" else "")
                + (post.caption or post.media_name or "Untitled post"),
                "detail": " | ".join(detail_parts),
                "platforms": [
                    {"name": name, "icon": PLATFORM_ICONS.get(name, "meta")}
                    for name in post.platforms
                ],
                "status_label": status_label,
                "status_class": status_class,
                "when": f"{when_prefix}{when_dt.strftime('%Y-%m-%d %H:%M UTC')}",
                "can_review": can_review and post.status == "pending_approval",
                "can_retry": can_review and any(pub.status == "failed" for pub in pubs),
                "manual": manual if can_review else [],
                "can_delete": (can_review or post.created_by == auth.user_id)
                and not any(pub.status == "publishing" for pub in pubs),
                "can_share": any(
                    pub.platform == "WhatsApp Business" and pub.status == "manual_required"
                    for pub in pubs
                ),
                "article_url": f"/articles/{post.id}"
                if post.kind == "article" and post.status in {"approved", "posted"}
                else None,
                "caption": post.caption,
                "media_url": post.media_url,
                "media_name": post.media_name,
            }
        )

    integration_notice = None
    if integration == "connected":
        integration_notice = f"{provider.upper() if provider else 'Meta'} account connected."
    elif integration:
        integration_notice = detail or "Account connection failed."

    return templates.TemplateResponse(
        request=request,
        name="posts.html",
        context={
            "active_page": "posts",
            "publishing_enabled": publishing_enabled(),
            "tenant": tenant,
            "provider_cards": provider_cards,
            "accounts": accounts,
            "integration_notice": integration_notice,
            "status_filter": status_filter,
            "filters": [
                ("all", "All"),
                ("pending_approval", "Pending"),
                ("approved", "Approved"),
                ("rejected", "Rejected"),
                ("posted", "Posted"),
            ],
            "rows": rows,
        },
    )


@router.get("/settings", response_class=HTMLResponse)
def settings_page(
    request: Request,
    identity: AuthIdentity | None = Depends(get_optional_identity),
    db: Session = Depends(get_db),
) -> Response:
    resolved = _require_page_identity(identity, db)
    if isinstance(resolved, RedirectResponse):
        return resolved
    auth, tenant = resolved
    member_rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.tenant_id == auth.tenant_id)
        .order_by(Membership.created_at)
    ).all()
    members = [
        {
            "user_id": str(user.id),
            "email": user.email,
            "role": membership.role,
            "is_self": user.id == auth.user_id,
        }
        for membership, user in member_rows
    ]
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={
            "active_page": "settings",
            "tenant": tenant,
            "is_admin": auth.role in {"owner", "admin"},
            "members": members,
        },
    )


@router.get("/articles/{post_id}", response_class=HTMLResponse)
def article_page(
    request: Request,
    post_id: UUID,
    db: Session = Depends(get_db),
) -> Response:
    post = db.get(Post, post_id)
    if post is None or post.kind != "article" or post.status not in {"approved", "posted"}:
        raise HTTPException(status_code=404, detail="Article not found.")
    tenant = db.get(Tenant, post.tenant_id) if post.tenant_id else None
    return templates.TemplateResponse(
        request=request,
        name="article.html",
        context={"post": post, "tenant": tenant},
    )

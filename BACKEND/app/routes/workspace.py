import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthIdentity, get_identity, hash_password, verify_password
from app.models import Membership, Tenant, User, WorkspaceInvite
from app.routes.auth import auth_response
from app.schemas import (
    AcceptInviteRequest,
    AuthResponse,
    WorkspaceInviteCreate,
    WorkspaceSettingsUpdate,
)
from database.session import get_db

router = APIRouter(prefix="/api/workspace", tags=["workspace"])
DOMAIN_PATTERN = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+(/.*)?$", re.IGNORECASE)


def _require_admin(identity: AuthIdentity) -> None:
    if identity.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403, detail="Only workspace admins can manage settings or members."
        )


@router.get("/settings")
def get_settings(
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    tenant = db.get(Tenant, identity.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    return {
        "website_url": tenant.website_url,
        "utm_enabled": tenant.utm_enabled,
    }


@router.patch("/settings")
def update_settings(
    payload: WorkspaceSettingsUpdate,
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    _require_admin(identity)
    tenant = db.get(Tenant, identity.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    url = (payload.website_url or "").strip()
    if url:
        url = re.sub(r"^https?://", "", url, flags=re.IGNORECASE).rstrip("/")
        if not DOMAIN_PATTERN.match(url):
            raise HTTPException(
                status_code=422, detail="Enter a website address like www.yourbusiness.com"
            )
    tenant.website_url = url or None
    tenant.utm_enabled = payload.utm_enabled
    db.commit()
    return {
        "website_url": tenant.website_url,
        "utm_enabled": tenant.utm_enabled,
    }


@router.get("/members")
def list_members(
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.tenant_id == identity.tenant_id)
        .order_by(Membership.created_at)
    ).all()
    invites = db.scalars(
        select(WorkspaceInvite)
        .where(
            WorkspaceInvite.tenant_id == identity.tenant_id,
            WorkspaceInvite.accepted_at.is_(None),
            WorkspaceInvite.expires_at > datetime.now(timezone.utc),
        )
        .order_by(WorkspaceInvite.created_at.desc())
    ).all()
    return {
        "members": [
            {
                "user_id": str(user.id),
                "email": user.email,
                "role": membership.role,
            }
            for membership, user in rows
        ],
        "invites": [
            {
                "id": str(inv.id),
                "email": inv.email,
                "role": inv.role,
                "expires_at": inv.expires_at,
            }
            for inv in invites
        ],
    }


@router.post("/invites", status_code=201)
def create_invite(
    payload: WorkspaceInviteCreate,
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    _require_admin(identity)
    email = payload.email.strip().lower()
    existing_user = db.scalar(select(User).where(User.email == email))
    if existing_user is not None:
        existing_member = db.scalar(
            select(Membership).where(
                Membership.user_id == existing_user.id,
                Membership.tenant_id == identity.tenant_id,
            )
        )
        if existing_member is not None:
            raise HTTPException(status_code=409, detail="This user is already a workspace member.")

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    invite = WorkspaceInvite(
        tenant_id=identity.tenant_id,
        email=email,
        role=payload.role,
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(invite)
    db.commit()
    return {
        "id": str(invite.id),
        "email": invite.email,
        "role": invite.role,
        "invite_token": raw_token,
        "expires_at": invite.expires_at,
    }


@router.delete("/members/{user_id}", status_code=204)
def remove_member(
    user_id: UUID,
    identity: AuthIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> None:
    _require_admin(identity)
    if user_id == identity.user_id:
        raise HTTPException(
            status_code=409, detail="You cannot remove yourself from the workspace."
        )
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.tenant_id == identity.tenant_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Member not found.")
    if membership.role == "owner":
        raise HTTPException(status_code=409, detail="Workspace owners cannot be removed.")
    db.delete(membership)
    db.commit()


@router.post("/accept-invite", response_model=AuthResponse)
def accept_invite(
    payload: AcceptInviteRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    token_hash = hashlib.sha256(payload.invite_token.encode()).hexdigest()
    invite = db.scalar(
        select(WorkspaceInvite).where(WorkspaceInvite.token_hash == token_hash).with_for_update()
    )
    if (
        invite is None
        or invite.accepted_at is not None
        or invite.expires_at <= datetime.now(timezone.utc)
    ):
        raise HTTPException(status_code=404, detail="Invite is invalid or has expired.")
    tenant = db.get(Tenant, invite.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Workspace no longer exists.")

    user = db.scalar(select(User).where(User.email == invite.email))
    if user is None:
        try:
            password_hash = hash_password(payload.password)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        user = User(email=invite.email, password_hash=password_hash)
        db.add(user)
        db.flush()
    elif not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=403, detail="Enter your existing account password to join.")

    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user.id,
            Membership.tenant_id == tenant.id,
        )
    )
    if membership is None:
        membership = Membership(user_id=user.id, tenant_id=tenant.id, role=invite.role)
        db.add(membership)
    invite.accepted_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)
    return auth_response(user, tenant, membership.role, response=response)

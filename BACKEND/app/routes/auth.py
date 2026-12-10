import hmac
import os
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthIdentity, create_access_token, get_identity, hash_password, verify_password
from app.models import Membership, Tenant, User
from app.schemas import AuthResponse, LoginRequest, RegisterRequest, TenantSummary, UserSummary
from database.session import get_db


router = APIRouter(prefix="/api/auth", tags=["auth"])
SLUG_PATTERN = re.compile(r"[^a-z0-9]+")


@router.get("/config")
def auth_config() -> dict[str, bool]:
    return {"invite_code_required": bool(os.getenv("REGISTRATION_INVITE_CODE"))}


def tenant_slug(name: str) -> str:
    slug = SLUG_PATTERN.sub("-", name.lower()).strip("-")
    return slug or f"tenant-{uuid4().hex[:8]}"


def auth_response(user: User, tenant: Tenant, role: str) -> AuthResponse:
    identity = AuthIdentity(user_id=user.id, tenant_id=tenant.id, role=role)
    return AuthResponse(
        access_token=create_access_token(identity),
        user=UserSummary(id=user.id, email=user.email),
        tenant=TenantSummary(id=tenant.id, name=tenant.name, slug=tenant.slug, role=role),
    )


@router.post("/register", response_model=AuthResponse, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    invite_code = os.getenv("REGISTRATION_INVITE_CODE")
    if invite_code and not hmac.compare_digest(payload.invite_code or "", invite_code):
        raise HTTPException(status_code=403, detail="A valid pilot invite code is required.")
    email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(status_code=409, detail="A user with this email already exists.")
    try:
        password_hash = hash_password(payload.password)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    tenant_name = payload.tenant_name.strip()
    tenant = Tenant(name=tenant_name, slug=tenant_slug(tenant_name))
    while db.scalar(select(Tenant).where(Tenant.slug == tenant.slug)) is not None:
        tenant.slug = f"{tenant_slug(tenant_name)}-{uuid4().hex[:6]}"
    user = User(email=email, password_hash=password_hash)
    db.add_all([tenant, user])
    db.flush()
    membership = Membership(user_id=user.id, tenant_id=tenant.id, role="owner")
    db.add(membership)
    db.commit()
    db.refresh(user)
    db.refresh(tenant)

    return auth_response(user, tenant, "owner")


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
        )
    membership = db.scalar(
        select(Membership).where(Membership.user_id == user.id).order_by(Membership.created_at)
    )
    if membership is None:
        raise HTTPException(status_code=403, detail="User has no tenant membership.")
    tenant = db.get(Tenant, membership.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=403, detail="Tenant no longer exists.")
    return auth_response(user, tenant, membership.role)


@router.get("/me", response_model=AuthResponse)
def me(identity: AuthIdentity = Depends(get_identity), db: Session = Depends(get_db)) -> AuthResponse:
    user = db.get(User, identity.user_id)
    tenant = db.get(Tenant, identity.tenant_id)
    if user is None or tenant is None:
        raise HTTPException(status_code=404, detail="Authenticated account not found.")
    return auth_response(user, tenant, identity.role)

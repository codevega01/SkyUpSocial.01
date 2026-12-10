from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Post, Publication
from app.schemas import PostRecord, PostStatusUpdate, PostSubmission, PublicationSummary
from database.session import get_db
from app.auth import AuthIdentity, get_identity


router = APIRouter(prefix="/api/posts", tags=["posts"])


def _tenant_post(db: Session, identity: AuthIdentity, post_id: UUID) -> Post:
    post = db.get(Post, post_id)
    if post is None or post.tenant_id != identity.tenant_id:
        raise HTTPException(status_code=404, detail="Post not found.")
    return post


@router.post("", response_model=PostRecord, status_code=201)
def create_post(
    submission: PostSubmission,
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> Post:
    post = Post(
        **submission.model_dump(),
        tenant_id=identity.tenant_id,
        created_by=identity.user_id,
        status="pending_approval",
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    return post


@router.get("", response_model=list[PostRecord])
def list_posts(
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> list[PostRecord]:
    statement = (
        select(Post)
        .where(Post.tenant_id == identity.tenant_id)
        .order_by(Post.created_at.desc())
    )
    posts = list(db.scalars(statement).all())
    if not posts:
        return []
    records = db.scalars(
        select(Publication).where(Publication.post_id.in_([post.id for post in posts]))
    ).all()
    by_post: dict[UUID, list[Publication]] = {}
    for record in records:
        by_post.setdefault(record.post_id, []).append(record)
    return [
        PostRecord.model_validate(post).model_copy(update={
            "publications": [PublicationSummary.model_validate(item) for item in by_post.get(post.id, [])]
        })
        for post in posts
    ]


@router.get("/{post_id}", response_model=PostRecord)
def get_post(
    post_id: UUID,
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> PostRecord:
    post = _tenant_post(db, identity, post_id)
    records = db.scalars(select(Publication).where(Publication.post_id == post_id)).all()
    return PostRecord.model_validate(post).model_copy(update={
        "publications": [PublicationSummary.model_validate(item) for item in records]
    })


@router.patch("/{post_id}/status", response_model=PostRecord)
def update_post_status(
    post_id: UUID,
    update: PostStatusUpdate,
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> Post:
    if identity.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only owners and admins can change post status.")

    post = _tenant_post(db, identity, post_id)
    if post.status != "pending_approval":
        raise HTTPException(status_code=409, detail="Only pending posts can be approved or rejected.")
    post.status = update.status
    db.commit()
    db.refresh(post)
    return post


@router.get("/{post_id}/publications")
def list_publications(
    post_id: UUID,
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> list[dict[str, object]]:
    _tenant_post(db, identity, post_id)
    records = db.scalars(
        select(Publication).where(Publication.post_id == post_id).order_by(Publication.platform)
    ).all()
    return [
        {
            "platform": item.platform,
            "status": item.status,
            "attempts": item.attempts,
            "external_id": item.external_id,
            "error": item.error,
            "published_at": item.published_at,
        }
        for item in records
    ]


@router.post("/{post_id}/publications/retry", status_code=202)
def retry_publications(
    post_id: UUID,
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> dict[str, int]:
    if identity.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only owners and admins can retry publishing.")
    post = _tenant_post(db, identity, post_id)
    if post.status != "approved":
        raise HTTPException(status_code=409, detail="Only approved posts can be published.")
    if post.scheduled_at and post.scheduled_at > datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="This post is scheduled for a future time.")
    result = db.execute(
        update(Publication)
        .where(Publication.post_id == post_id, Publication.status == "failed")
        .values(status="queued", error=None)
    )
    db.commit()
    return {"queued": result.rowcount or 0}

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth import AuthIdentity, get_identity
from app.config import publishing_enabled
from app.models import Post, Publication
from app.schemas import PostRecord, PostStatus, PostStatusUpdate, PostSubmission, PublicationSummary
from app.storage import MEDIA_TYPES, resolve_attachment
from database.session import get_db

router = APIRouter(prefix="/api/posts", tags=["posts"])


def _validate_attachment(submission: PostSubmission, tenant_id: UUID) -> None:
    if not submission.media_url:
        return
    try:
        path = resolve_attachment(str(tenant_id), submission.media_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    kind = "photo" if MEDIA_TYPES[path.suffix].startswith("image/") else "video"
    if kind != submission.media_kind:
        raise HTTPException(status_code=422, detail="Attachment type does not match the upload.")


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
    _validate_attachment(submission, identity.tenant_id)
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
    status: PostStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> list[PostRecord]:
    statement = select(Post).where(Post.tenant_id == identity.tenant_id)
    if status is not None:
        statement = statement.where(Post.status == status)
    statement = statement.order_by(Post.created_at.desc()).limit(limit).offset(offset)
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
        PostRecord.model_validate(post).model_copy(
            update={
                "publications": [
                    PublicationSummary.model_validate(item) for item in by_post.get(post.id, [])
                ]
            }
        )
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
    return PostRecord.model_validate(post).model_copy(
        update={"publications": [PublicationSummary.model_validate(item) for item in records]}
    )


@router.patch("/{post_id}/status", response_model=PostRecord)
def update_post_status(
    post_id: UUID,
    update: PostStatusUpdate,
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> Post:
    if identity.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403, detail="Only owners and admins can change post status."
        )

    post = _tenant_post(db, identity, post_id)
    if post.status != "pending_approval":
        raise HTTPException(
            status_code=409, detail="Only pending posts can be approved or rejected."
        )
    if update.status == "approved" and not publishing_enabled():
        raise HTTPException(409, "Publishing is disabled for this pilot.")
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


@router.post("/{post_id}/publications/{publication_id}/confirm", status_code=204)
def confirm_manual_publication(
    post_id: UUID,
    publication_id: UUID,
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
):
    if identity.role not in {"owner", "admin"}:
        raise HTTPException(403, "Only owners and admins can confirm publishing.")
    post = _tenant_post(db, identity, post_id)
    if post.status not in {"approved", "posted"}:
        raise HTTPException(409, "This post has not been approved.")
    result = db.execute(
        update(Publication)
        .where(
            Publication.id == publication_id,
            Publication.post_id == post.id,
            Publication.status.in_(["manual_required", "draft_sent"]),
        )
        .values(status="published", published_at=datetime.now(timezone.utc), error=None)
    )
    if not result.rowcount:
        raise HTTPException(409, "This delivery is not waiting for confirmation.")
    db.commit()
    remaining = db.scalar(
        select(Publication.id).where(
            Publication.post_id == post.id, Publication.status != "published"
        )
    )
    if remaining is None:
        post.status = "posted"
        db.commit()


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
    if not publishing_enabled():
        raise HTTPException(409, "Publishing is disabled for this pilot.")
    result = db.execute(
        update(Publication)
        .where(Publication.post_id == post_id, Publication.status == "failed")
        .values(status="queued", error=None)
    )
    db.commit()
    return {"queued": result.rowcount or 0}


@router.patch("/{post_id}", response_model=PostRecord)
def edit_post(
    post_id: UUID,
    submission: PostSubmission,
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> Post:
    post = _tenant_post(db, identity, post_id)
    if post.status not in {"pending_approval", "rejected"}:
        raise HTTPException(
            status_code=409,
            detail="Only pending or rejected posts can be edited.",
        )
    if post.created_by != identity.user_id and identity.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403, detail="Only the author or an admin can edit this post."
        )
    _validate_attachment(submission, identity.tenant_id)
    for field, value in submission.model_dump().items():
        setattr(post, field, value)
    post.status = "pending_approval"
    db.commit()
    db.refresh(post)
    return post


@router.delete("/{post_id}", status_code=204)
def delete_post(
    post_id: UUID,
    db: Session = Depends(get_db),
    identity: AuthIdentity = Depends(get_identity),
) -> None:
    post = _tenant_post(db, identity, post_id)
    if post.created_by != identity.user_id and identity.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403, detail="Only the author or an admin can delete this post."
        )
    active = db.scalar(
        select(Publication)
        .where(Publication.post_id == post_id, Publication.status == "publishing")
        .limit(1)
    )
    if active is not None:
        raise HTTPException(status_code=409, detail="Cannot delete a post while it is publishing.")
    media_url = post.media_url
    db.delete(post)
    db.commit()
    if media_url and media_url.startswith(f"/api/media/{identity.tenant_id}/"):
        still_used = db.scalar(select(Post).where(Post.media_url == media_url).limit(1))
        if still_used is None:
            try:
                path = resolve_attachment(str(identity.tenant_id), media_url)
            except ValueError:
                return  # Missing or malformed legacy attachments need no cleanup.
            path.unlink(missing_ok=True)

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Post
from app.schemas import PostRecord, PostStatusUpdate, PostSubmission
from database.session import get_db


router = APIRouter(prefix="/api/posts", tags=["posts"])


@router.post("", response_model=PostRecord, status_code=201)
def create_post(
    submission: PostSubmission,
    db: Session = Depends(get_db),
) -> Post:
    post = Post(
        **submission.model_dump(),
        status="pending_approval",
        created_at=datetime.now(timezone.utc),
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    return post


@router.get("", response_model=list[PostRecord])
def list_posts(db: Session = Depends(get_db)) -> list[Post]:
    statement = select(Post).order_by(Post.created_at.desc())
    return list(db.scalars(statement).all())


@router.get("/{post_id}", response_model=PostRecord)
def get_post(post_id: UUID, db: Session = Depends(get_db)) -> Post:
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")
    return post


@router.patch("/{post_id}/status", response_model=PostRecord)
def update_post_status(
    post_id: UUID,
    update: PostStatusUpdate,
    db: Session = Depends(get_db),
) -> Post:
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")

    post.status = update.status
    db.commit()
    db.refresh(post)
    return post

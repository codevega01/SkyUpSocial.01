from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException

from app.schemas import PostRecord, PostStatusUpdate, PostSubmission


router = APIRouter(prefix="/api/posts", tags=["posts"])
posts: dict[UUID, PostRecord] = {}


@router.post("", response_model=PostRecord, status_code=201)
def create_post(submission: PostSubmission) -> PostRecord:
    post = PostRecord(
        **submission.model_dump(),
        id=uuid4(),
        status="pending_approval",
        created_at=datetime.now(timezone.utc),
    )
    posts[post.id] = post
    return post


@router.get("", response_model=list[PostRecord])
def list_posts() -> list[PostRecord]:
    return sorted(posts.values(), key=lambda post: post.created_at, reverse=True)


@router.get("/{post_id}", response_model=PostRecord)
def get_post(post_id: UUID) -> PostRecord:
    post = posts.get(post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")
    return post


@router.patch("/{post_id}/status", response_model=PostRecord)
def update_post_status(post_id: UUID, update: PostStatusUpdate) -> PostRecord:
    post = posts.get(post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")

    updated_post = post.model_copy(update={"status": update.status})
    posts[post_id] = updated_post
    return updated_post

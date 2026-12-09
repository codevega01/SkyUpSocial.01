from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


Platform = Literal[
    "TikTok",
    "Facebook",
    "Instagram",
    "X",
    "LinkedIn",
    "WhatsApp Business",
]
PostKind = Literal["post", "article"]
PostStatus = Literal["pending_approval", "approved", "rejected", "posted"]


class PostSubmission(BaseModel):
    caption: str = Field(max_length=5000)
    kind: PostKind = "post"
    platforms: list[Platform] = Field(min_length=1)
    media_name: str | None = Field(default=None, max_length=255)
    media_kind: Literal["photo", "video"] | None = None

    @model_validator(mode="after")
    def require_content(self) -> "PostSubmission":
        if not self.caption.strip() and not self.media_name:
            raise ValueError("A caption or media attachment is required.")
        if self.media_kind and not self.media_name:
            raise ValueError("media_name is required when media_kind is provided.")
        return self


class PostStatusUpdate(BaseModel):
    status: Literal["approved", "rejected", "posted"]


class PostRecord(PostSubmission):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: PostStatus
    created_at: datetime


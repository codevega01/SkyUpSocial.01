from datetime import datetime, timezone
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


class PostFields(BaseModel):
    caption: str = Field(max_length=5000)
    kind: PostKind = "post"
    article_title: str | None = Field(default=None, max_length=255)
    article_body: str | None = Field(default=None, max_length=20000)
    platforms: list[Platform] = Field(min_length=1)
    media_name: str | None = Field(default=None, max_length=255)
    media_kind: Literal["photo", "video"] | None = None
    media_url: str | None = Field(default=None, max_length=500)
    scheduled_at: datetime | None = None
    platform_options: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_content(self) -> "PostFields":
        if not self.caption.strip() and not self.media_name:
            raise ValueError("A caption or media attachment is required.")
        if self.kind == "article":
            if not (self.article_title or "").strip() or not (self.article_body or "").strip():
                raise ValueError("Article title and body are required for articles.")
        else:
            self.article_title = None
            self.article_body = None
        if self.media_kind and not self.media_name:
            raise ValueError("media_name is required when media_kind is provided.")
        if bool(self.media_name) != bool(self.media_url):
            raise ValueError("media_name and media_url must be provided together.")
        if self.media_name and not self.media_kind:
            raise ValueError("media_kind is required when media is attached.")
        if self.media_url and not self.media_url.startswith("/api/media/"):
            raise ValueError("media_url must reference an uploaded workspace media file.")
        if "Instagram" in self.platforms and not self.media_name:
            raise ValueError("Instagram posts require a photo or video.")
        if "WhatsApp Business" in self.platforms and not self.media_name:
            raise ValueError("WhatsApp Status posts require a photo or video.")
        if "TikTok" in self.platforms and (
            self.media_kind != "video" or not (self.media_name or "").lower().endswith(".mp4")
        ):
            raise ValueError("TikTok requires an MP4 video.")
        if self.media_name and {"X", "LinkedIn"}.intersection(self.platforms):
            raise ValueError("X and LinkedIn currently accept text-only posts.")
        if self.scheduled_at is not None and self.scheduled_at.tzinfo is None:
            raise ValueError("scheduled_at must include a timezone.")
        return self


class PostSubmission(PostFields):
    @model_validator(mode="after")
    def require_future_schedule(self) -> "PostSubmission":
        if self.scheduled_at is not None and self.scheduled_at <= datetime.now(timezone.utc):
            raise ValueError("scheduled_at must be in the future.")
        return self


class PostStatusUpdate(BaseModel):
    status: Literal["approved", "rejected"]


class PublicationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    platform: str
    status: Literal["queued", "publishing", "published", "draft_sent", "manual_required", "failed"]
    error: str | None = None
    published_at: datetime | None = None


class PostRecord(PostFields):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: PostStatus
    created_at: datetime
    publications: list[PublicationSummary] = Field(default_factory=list)


class RegisterRequest(BaseModel):
    tenant_name: str = Field(min_length=2, max_length=255, pattern=r"^\S(?:.*\S)$")
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+[.][^@\s]+$")
    password: str = Field(min_length=12, max_length=128)
    invite_code: str | None = Field(default=None, min_length=1, max_length=255)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+[.][^@\s]+$")
    password: str = Field(min_length=1, max_length=128)


class UserSummary(BaseModel):
    id: UUID
    email: str


class TenantSummary(BaseModel):
    id: UUID
    name: str
    slug: str
    role: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary
    tenant: TenantSummary


class WorkspaceSettingsUpdate(BaseModel):
    website_url: str | None = Field(default=None, max_length=255)
    utm_enabled: bool = True


class WorkspaceInviteCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+[.][^@\s]+$")
    role: Literal["admin", "member"] = "member"


class AcceptInviteRequest(BaseModel):
    invite_token: str = Field(min_length=16, max_length=255)
    password: str = Field(min_length=12, max_length=128)

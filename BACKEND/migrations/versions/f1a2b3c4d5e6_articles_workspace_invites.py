"""add article fields, tenant settings, and workspace invites

Revision ID: f1a2b3c4d5e6
Revises: b8d4e1f7c203
Create Date: 2026-12-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "b8d4e1f7c203"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("website_url", sa.String(length=255), nullable=True))
    op.add_column("tenants", sa.Column("utm_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.add_column("posts", sa.Column("article_title", sa.String(length=255), nullable=True))
    op.add_column("posts", sa.Column("article_body", sa.Text(), nullable=True))
    op.create_table(
        "workspace_invites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("role in ('admin', 'member')", name="ck_invite_role"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )


def downgrade() -> None:
    op.drop_table("workspace_invites")
    op.drop_column("posts", "article_body")
    op.drop_column("posts", "article_title")
    op.drop_column("tenants", "utm_enabled")
    op.drop_column("tenants", "website_url")

"""add per-platform publication tracking

Revision ID: a7f2c9e14b36
Revises: e5c3a71b902d
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7f2c9e14b36"
down_revision: Union[str, Sequence[str], None] = "e5c3a71b902d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "publications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status in ('queued', 'publishing', 'published', 'failed')", name="ck_publication_status"),
        sa.ForeignKeyConstraint(["post_id"], ["posts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("post_id", "platform", name="uq_post_publication"),
    )
    op.create_index("ix_publications_status_created", "publications", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_publications_status_created", table_name="publications")
    op.drop_table("publications")

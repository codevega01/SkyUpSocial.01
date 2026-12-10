"""add scheduled publish time

Revision ID: d2a4f8e91c30
Revises: c1d9f6a2b3e4
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d2a4f8e91c30"
down_revision: Union[str, Sequence[str], None] = "c1d9f6a2b3e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("posts", sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("posts", "scheduled_at")

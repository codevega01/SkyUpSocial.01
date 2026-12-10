"""add media url

Revision ID: c1d9f6a2b3e4
Revises: 98e7c6b7388e
Create Date: 2026-12-10 13:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c1d9f6a2b3e4"
down_revision: Union[str, Sequence[str], None] = "98e7c6b7388e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "posts",
        sa.Column("media_url", sa.String(length=500), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("posts", "media_url")

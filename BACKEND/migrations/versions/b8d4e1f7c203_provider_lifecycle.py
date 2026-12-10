"""add provider token lifecycle and non-publish outcomes

Revision ID: b8d4e1f7c203
Revises: a7f2c9e14b36
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b8d4e1f7c203"
down_revision: Union[str, Sequence[str], None] = "a7f2c9e14b36"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("posts", sa.Column("platform_options", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("platform_accounts", sa.Column("refresh_token_encrypted", sa.Text(), nullable=True))
    op.add_column("oauth_attempts", sa.Column("platform", sa.String(length=40), nullable=False, server_default="Meta"))
    op.add_column("oauth_attempts", sa.Column("code_verifier", sa.String(length=128), nullable=True))
    op.drop_constraint("ck_publication_status", "publications", type_="check")
    op.create_check_constraint(
        "ck_publication_status", "publications",
        "status in ('queued', 'publishing', 'published', 'draft_sent', 'manual_required', 'failed')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_publication_status", "publications", type_="check")
    op.create_check_constraint(
        "ck_publication_status", "publications",
        "status in ('queued', 'publishing', 'published', 'failed')",
    )
    op.drop_column("oauth_attempts", "code_verifier")
    op.drop_column("oauth_attempts", "platform")
    op.drop_column("platform_accounts", "refresh_token_encrypted")
    op.drop_column("posts", "platform_options")

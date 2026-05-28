"""drop user commute columns

The commute feature (routing-based scoring + onboarding origin/minutes/mode)
was removed entirely; these five columns are now dead schema.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-05-29

"""
from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("users", "commute_mode")
    op.drop_column("users", "commute_max_minutes")
    op.drop_column("users", "commute_origin_lng")
    op.drop_column("users", "commute_origin_lat")
    op.drop_column("users", "commute_origin")


def downgrade() -> None:
    op.add_column("users", sa.Column("commute_origin", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("commute_origin_lat", sa.Float(), nullable=True))
    op.add_column("users", sa.Column("commute_origin_lng", sa.Float(), nullable=True))
    op.add_column("users", sa.Column("commute_max_minutes", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("commute_mode", sa.String(length=8), nullable=True))

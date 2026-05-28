"""add listings.contact_phones array

Revision ID: a1b2c3d4e5f6
Revises: 941100c9d6c7
Create Date: 2026-05-29

"""
from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "941100c9d6c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "listings",
        sa.Column(
            "contact_phones",
            sa.ARRAY(sa.String(length=16)),
            server_default="{}",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("listings", "contact_phones")

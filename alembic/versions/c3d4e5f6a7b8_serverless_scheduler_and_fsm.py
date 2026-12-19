"""serverless: job runs and FSM state in Postgres, drop unused caches

Celery beat and Redis are gone, so their state moves into tables. The OLX API
supplies coordinates and converted prices, so the geocode and currency caches
have no writer left.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: str | Sequence[str] | None = "b2c3d4e5f6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_runs",
        sa.Column("name", sa.String(64), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("ok", sa.Boolean()),
        sa.Column("detail", sa.Text()),
    )
    op.create_table(
        "fsm_states",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("state", sa.Text()),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.add_column(
        "listings", sa.Column("enrich_attempts", sa.Integer(), server_default="0", nullable=False)
    )
    op.drop_column("scrape_run_health", "used_playwright_fallback")
    op.drop_table("geocode_cache")
    op.drop_table("currency_rates")


def downgrade() -> None:
    op.create_table(
        "currency_rates",
        sa.Column("id", sa.BigInteger(), autoincrement=True, primary_key=True),
        sa.Column("code", sa.String(8), nullable=False, index=True),
        sa.Column("rate_uzs", sa.Float(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("code", "fetched_at", name="uq_rate_code_at"),
    )
    op.create_table(
        "geocode_cache",
        sa.Column("id", sa.BigInteger(), autoincrement=True, primary_key=True),
        sa.Column("query_norm", sa.Text(), nullable=False),
        sa.Column("lat", sa.Float()),
        sa.Column("lng", sa.Float()),
        sa.Column("matched_text", sa.Text()),
        sa.Column("raw_response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_geocode_cache_query_norm", "geocode_cache", ["query_norm"], unique=True)
    op.add_column(
        "scrape_run_health",
        sa.Column("used_playwright_fallback", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.drop_column("listings", "enrich_attempts")
    op.drop_table("fsm_states")
    op.drop_table("job_runs")

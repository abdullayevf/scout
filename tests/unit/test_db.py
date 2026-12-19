from sqlalchemy import text

from apps.shared.db import build_engine


def test_build_engine_connects(pg_dsn):
    eng = build_engine(pg_dsn)
    with eng.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar() == 1

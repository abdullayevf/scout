import os

# apps.shared.config builds Settings at import time, so dummy credentials must be
# in place before any app module is imported. Real values never reach the tests.
os.environ.update(
    TELEGRAM_BOT_TOKEN="123456:TEST",
    GOOGLE_API_KEY="test",
    ADMIN_TOKEN="test-admin",
    CRON_SECRET="test-cron",
    TELEGRAM_WEBHOOK_SECRET="test-webhook",
    DATABASE_URL="postgresql://unused/unused",
)

import pgserver
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from apps.shared import db
from apps.shared.models import Base


@pytest.fixture(scope="session")
def pg_dsn(tmp_path_factory):
    """An embedded Postgres with pgvector, so the suite needs no Docker."""
    server = pgserver.get_server(tmp_path_factory.mktemp("pg"), cleanup_mode="stop")
    yield server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    server.cleanup()


@pytest.fixture(scope="session")
def engine(pg_dsn):
    eng = create_engine(pg_dsn)
    with eng.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(eng)
    # session_scope() in app code reaches the same database as the fixtures.
    db._engine = eng
    db.SessionLocal = sessionmaker(bind=eng, expire_on_commit=False)
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def _isolate_db(request):
    """Leave every database test with empty tables and no open transactions.

    A test that fails or forgets to close its session would otherwise keep row
    locks that block the next test forever.
    """
    if "engine" not in request.fixturenames:
        yield
        return
    eng = request.getfixturevalue("engine")
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with eng.connect() as conn:
        conn.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid <> pg_backend_pid()"
        ))
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        conn.commit()
    eng.dispose()


@pytest.fixture
def db_session(engine) -> Session:
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield s
    finally:
        s.rollback()
        s.close()

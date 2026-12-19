from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from apps.shared.config import settings


def build_engine(dsn: str | None = None) -> Engine:
    return create_engine(
        dsn or settings.dsn,
        pool_pre_ping=True,
        # Many short-lived serverless instances share the database, so each one
        # keeps few connections.
        pool_size=2,
        max_overflow=3,
        # Hosted Postgres sits behind a transaction-mode pooler, where a
        # prepared statement can land on a connection that never saw it.
        connect_args={"prepare_threshold": None},
    )


_engine: Engine | None = None
SessionLocal: sessionmaker[Session] | None = None


def init_engine() -> None:
    global _engine, SessionLocal
    _engine = build_engine()
    SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    if SessionLocal is None:
        init_engine()
    assert SessionLocal is not None
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()

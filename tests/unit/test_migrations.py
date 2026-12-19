from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text

from alembic import command
from apps.shared.config import settings
from apps.shared.models import Base


def test_migrations_build_the_schema_the_models_expect(pg_dsn, monkeypatch):
    admin = create_engine(pg_dsn, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("CREATE DATABASE migrated"))
    url = admin.url.set(database="migrated")
    admin.dispose()
    monkeypatch.setattr(settings, "database_url", url.render_as_string(hide_password=False))

    command.upgrade(Config("alembic.ini"), "head")

    eng = create_engine(url)
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    eng.dispose()
    missing = [d for d in diff if isinstance(d, tuple) and d[0] in ("add_table", "add_column")]
    extra = [d for d in diff if isinstance(d, tuple) and d[0] in ("remove_table", "remove_column")]
    assert (missing, extra) == ([], [])

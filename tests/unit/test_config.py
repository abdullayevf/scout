import pytest

from apps.shared.config import Settings


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_dsn_uses_the_psycopg_driver_whatever_scheme_the_host_gives(scheme):
    s = Settings(database_url=f"{scheme}://u:p%40x@db.example:6543/x?sslmode=require")
    assert s.dsn == "postgresql+psycopg://u:p%40x@db.example:6543/x?sslmode=require"

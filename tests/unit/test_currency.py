from pathlib import Path
from unittest.mock import MagicMock, patch

import respx
from httpx import Response

from apps.shared.enrichment.currency import (
    convert_to_uzs,
    fetch_cbu_usd_to_uzs,
    parse_price_text,
    price_to_uzs,
)


def test_parse_price_uzs():
    p, c = parse_price_text("8 000 000 \u0441\u0443\u043c")  # sum (Cyrillic)
    assert p == 8_000_000 and c == "UZS"


def test_parse_price_usd():
    p, c = parse_price_text("$650")
    assert p == 650 and c == "USD"


def test_parse_price_with_thousand_separators():
    # u.e. written in Cyrillic as u+0443 . u+0435
    p, c = parse_price_text("1 200 \u0443.\u0435.")
    assert p == 1200 and c == "USD"


def test_parse_price_returns_none_on_garbage():
    assert parse_price_text("\u0434\u043e\u0433\u043e\u0432\u043e\u0440\u043d\u0430\u044f") == (
        None,
        None,
    )


@respx.mock
def test_fetch_cbu_returns_float(monkeypatch):
    fixture = Path("tests/fixtures/cbu_rate.json").read_text(encoding="utf-8")
    respx.get("https://cbu.uz/uz/arkhiv-kursov-valyut/json/USD/").mock(
        return_value=Response(200, text=fixture)
    )
    # Patch session_scope so no real DB is needed
    mock_session = MagicMock()
    mock_session.__enter__ = MagicMock(return_value=mock_session)
    mock_session.__exit__ = MagicMock(return_value=False)
    mock_session.execute.return_value.scalar_one_or_none.return_value = None

    with patch("apps.shared.enrichment.currency.session_scope", return_value=mock_session):
        rate = fetch_cbu_usd_to_uzs()
    assert rate > 1000


def test_convert_uzs_passthrough():
    assert convert_to_uzs(1_000_000, "UZS", usd_rate=12500) == 1_000_000


def test_convert_usd_to_uzs():
    assert convert_to_uzs(500, "USD", usd_rate=12500) == 6_250_000


def test_price_to_uzs_uses_currency_raw_when_text_bare():
    # Regression: detail parser stores price as bare digits ("800") and the
    # currency separately ("USD"). price_to_uzs must honor currency_raw.
    assert price_to_uzs("800", "USD", usd_rate=12500) == 10_000_000


def test_price_to_uzs_bare_uzs():
    assert price_to_uzs("3000000", "UZS", usd_rate=12500) == 3_000_000


def test_price_to_uzs_text_marker_beats_currency_raw():
    # A marker in the price text wins even when currency_raw is missing.
    assert price_to_uzs("$650", None, usd_rate=12500) == 8_125_000


def test_price_to_uzs_unknown_returns_none():
    assert price_to_uzs("800", None, usd_rate=12500) is None  # no currency anywhere
    assert price_to_uzs(None, "USD", usd_rate=12500) is None  # no amount
    # dogovornaya (Cyrillic) → no amount
    assert price_to_uzs("договорная", "USD", usd_rate=12500) is None

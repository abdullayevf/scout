import copy
import json
from datetime import datetime
from pathlib import Path

import httpx
import pytest
import respx
from httpx import Response

from apps.bot.keyboards import AREAS
from apps.shared.scraping import olx_api
from apps.shared.scraping.olx_api import (
    OlxUnavailable,
    fetch_newest_offers,
    is_offer_live,
    parse_offer,
    tuman_for_district,
)

RAW = json.loads(Path("tests/fixtures/olx_offer.json").read_text())
LIST_URL = "https://www.olx.uz/api/v1/offers/"


def _raw(**changes) -> dict:
    return {**copy.deepcopy(RAW), **changes}


def _with_param(key: str, value: dict) -> dict:
    raw = _raw()
    raw["params"] = [p for p in raw["params"] if p["key"] != key] + [{"key": key, "value": value}]
    return raw


def test_parse_offer_reads_every_structured_field():
    o = parse_offer(RAW)
    assert o.listing_id == "60000001"
    assert o.price_uzs == 7_933_510
    assert (o.rooms, o.floor, o.total_floors) == (2, 3, 9)
    assert (o.lat, o.lng) == (41.36, 69.28)
    assert o.area == "Yunusabad"
    assert o.location_text == "Юнусабадский район"
    assert o.is_furnished is True
    assert o.is_agent is False
    assert o.poster_id == "1001"
    assert o.posted_at == datetime.fromisoformat("2026-12-19T10:00:00+05:00")
    assert o.image_urls == [
        "https://frankfurt.apollo.olxcdn.com:443/v1/files/aaa-UZ/image;s=1000x1000"
    ]


def test_description_becomes_plain_text():
    assert parse_offer(RAW).description == (
        "Сдаётся квартира с мебелью.\nЦена: 650$ & депозит\nТел. +998 90 123-45-67"
    )


def test_sum_price_is_taken_as_is():
    raw = _with_param("price", {"value": 3_000_000, "currency": "UZS", "converted_value": None})
    assert parse_offer(raw).price_uzs == 3_000_000


def test_missing_price_and_district_stay_unknown():
    raw = _raw(location={"city": {"name": "Ташкент"}})
    raw["params"] = []
    o = parse_offer(raw)
    assert (o.price_uzs, o.area, o.rooms, o.is_furnished) == (None, None, None, None)


def test_agency_is_recognised_by_account_type_or_commission():
    assert parse_offer(_raw(business=True)).is_agent
    assert parse_offer(_with_param("comission", {"key": "yes", "label": "Да"})).is_agent


def test_every_onboarding_area_can_be_produced_from_a_district():
    assert set(olx_api._TUMAN_BY_STEM.values()) == set(AREAS)
    assert tuman_for_district("Мирзо-Улугбекский район") == "Mirzo Ulugbek"
    assert tuman_for_district("Неизвестный район") is None


@respx.mock
def test_fetch_skips_a_malformed_offer_but_keeps_the_rest():
    respx.get(LIST_URL).mock(return_value=Response(200, json={"data": [{"id": 1}, RAW]}))
    assert [o.listing_id for o in fetch_newest_offers()] == ["60000001"]


@respx.mock
@pytest.mark.parametrize(
    "response", [Response(403), Response(503), httpx.ConnectError("down")], ids=str
)
def test_blocked_or_down_olx_raises_instead_of_looking_empty(response):
    route = respx.get(LIST_URL)
    if isinstance(response, Exception):
        route.mock(side_effect=response)
    else:
        route.mock(return_value=response)
    with pytest.raises(OlxUnavailable):
        fetch_newest_offers()


@respx.mock
def test_is_offer_live_only_trusts_a_definite_answer():
    url = f"{LIST_URL}5/"
    respx.get(url).mock(return_value=Response(200, json={"data": {"status": "active"}}))
    assert is_offer_live("5") is True
    respx.get(url).mock(return_value=Response(200, json={"data": {"status": "removed_by_user"}}))
    assert is_offer_live("5") is False
    respx.get(url).mock(return_value=Response(404))
    assert is_offer_live("5") is False
    respx.get(url).mock(return_value=Response(403))
    with pytest.raises(OlxUnavailable):
        is_offer_live("5")

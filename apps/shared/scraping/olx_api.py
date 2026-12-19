"""OLX public JSON API: the single source of listing facts.

The API returns price, rooms, district, coordinates and photos as structured
fields, so nothing here parses HTML or needs a browser.
"""

import html
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx

log = logging.getLogger(__name__)

_OFFERS_URL = "https://www.olx.uz/api/v1/offers/"
_TASHKENT_LONG_TERM_RENT = {"category_id": 1147, "region_id": 5, "city_id": 4}

# OLX district name stem -> the tuman value users pick during onboarding.
_TUMAN_BY_STEM = {
    "алмазар": "Almazar",
    "бектемир": "Bektemir",
    "мирабад": "Mirobod",
    "мирзо-улугбек": "Mirzo Ulugbek",
    "сергел": "Sergeli",
    "учтеп": "Uchtepa",
    "чиланзар": "Chilanzar",
    "шайхантахур": "Shaykhantakhur",
    "юнусабад": "Yunusabad",
    "яккасара": "Yakkasaray",
    "янгиха": "Yangihayot",
    "яшнабад": "Yashnobod",
}


class OlxUnavailable(Exception):
    """OLX refused, rate-limited or failed a request. Says nothing about a listing."""


@dataclass(frozen=True)
class Offer:
    listing_id: str
    url: str
    title: str
    description: str
    posted_at: datetime
    poster_id: str | None = None
    is_agent: bool = False
    price_raw: str | None = None
    currency_raw: str | None = None
    price_uzs: int | None = None
    area: str | None = None
    location_text: str | None = None
    lat: float | None = None
    lng: float | None = None
    rooms: int | None = None
    floor: int | None = None
    total_floors: int | None = None
    is_furnished: bool | None = None
    image_urls: list[str] = field(default_factory=list)


def fetch_newest_offers(limit: int = 50) -> list[Offer]:
    """Newest long-term rentals in Tashkent. Promoted ads come on top of `limit`."""
    r = _get(
        _OFFERS_URL,
        {**_TASHKENT_LONG_TERM_RENT, "sort_by": "created_at:desc", "offset": 0, "limit": limit},
    )
    if r.status_code != 200:
        raise OlxUnavailable(f"offer list returned HTTP {r.status_code}")
    offers = []
    for raw in r.json()["data"]:
        try:
            offers.append(parse_offer(raw))
        except (KeyError, TypeError, ValueError):
            log.exception("skipping OLX offer %s: unexpected shape", raw.get("id"))
    return offers


def is_offer_live(listing_id: str) -> bool:
    """False only when OLX says the ad is gone. A refused request raises instead."""
    r = _get(f"{_OFFERS_URL}{listing_id}/")
    if r.status_code in (404, 410):
        return False
    if r.status_code != 200:
        raise OlxUnavailable(f"offer {listing_id} returned HTTP {r.status_code}")
    return r.json()["data"]["status"] == "active"


def parse_offer(raw: dict[str, Any]) -> Offer:
    params = {p["key"]: p["value"] for p in raw["params"]}
    price = params.get("price") or {}
    location = raw.get("location") or {}
    district = (location.get("district") or {}).get("name")
    point = raw.get("map") or {}
    poster_id = (raw.get("user") or {}).get("id")
    furnished = params.get("furnished")
    return Offer(
        listing_id=str(raw["id"]),
        url=raw["url"],
        title=raw["title"],
        description=_plain_text(raw.get("description") or ""),
        posted_at=datetime.fromisoformat(raw["created_time"]),
        poster_id=str(poster_id) if poster_id is not None else None,
        is_agent=bool(raw.get("business")) or _choice(params, "comission") == "yes",
        price_raw=str(price["value"]) if price.get("value") is not None else None,
        currency_raw=price.get("currency"),
        price_uzs=_price_uzs(price),
        area=tuman_for_district(district),
        location_text=district or (location.get("city") or {}).get("name"),
        lat=point.get("lat"),
        lng=point.get("lon"),
        rooms=_integer(params, "number_of_rooms"),
        floor=_integer(params, "floor"),
        total_floors=_integer(params, "total_floors"),
        is_furnished=furnished["key"] == "yes" if furnished else None,
        image_urls=[photo_url(p["link"], 1000) for p in raw.get("photos") or []],
    )


def tuman_for_district(district: str | None) -> str | None:
    name = (district or "").lower()
    return next((t for stem, t in _TUMAN_BY_STEM.items() if name.startswith(stem)), None)


def photo_url(url: str, size: int) -> str:
    """The same photo scaled to fit a `size` x `size` box."""
    return re.sub(r";s=.*$", f";s={size}x{size}", url)


def _get(url: str, params: dict[str, Any] | None = None) -> httpx.Response:
    try:
        return httpx.get(url, params=params, timeout=15.0, follow_redirects=True)
    except httpx.TransportError as e:
        raise OlxUnavailable(str(e)) from e


def _price_uzs(price: dict[str, Any]) -> int | None:
    """OLX quotes sum directly, and converts dollar prices at its own daily rate."""
    amount = price.get("value") if price.get("currency") == "UZS" else price.get("converted_value")
    return round(amount) if amount else None


def _choice(params: dict[str, Any], key: str) -> str | None:
    return (params.get(key) or {}).get("key")


def _integer(params: dict[str, Any], key: str) -> int | None:
    m = re.match(r"\s*(\d+)", str(_choice(params, key) or ""))
    return int(m.group(1)) if m else None


def _plain_text(description: str) -> str:
    text = re.sub(r"<br\s*/?>\s*|</p>\s*", "\n", description)
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()

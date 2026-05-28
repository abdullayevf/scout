import logging
import os
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from apps.shared.db import session_scope
from apps.shared.models import GeocodeCache

log = logging.getLogger(__name__)

# Tashkent bbox: SW corner ~ (lng 69.10, lat 41.16), NE ~ (lng 69.50, lat 41.40).
# Yandex bbox param order: lng,lat~lng,lat. `rspn=1` makes it a hard constraint.
TASHKENT_BBOX = "69.10,41.16~69.50,41.40"

# Uzbekistan rough envelope used to sanity-check coordinates before routing.
UZ_LAT_MIN, UZ_LAT_MAX = 37.0, 46.0
UZ_LNG_MIN, UZ_LNG_MAX = 55.0, 74.0


def _in_uzbekistan(lat: float, lng: float) -> bool:
    return UZ_LAT_MIN <= lat <= UZ_LAT_MAX and UZ_LNG_MIN <= lng <= UZ_LNG_MAX


@dataclass(frozen=True)
class GeocodeResult:
    lat: float | None
    lng: float | None
    matched_text: str | None


def _normalize_query(q: str) -> str:
    return " ".join(q.lower().split())


def geocode(query: str, bbox: str | None = TASHKENT_BBOX) -> GeocodeResult:
    cache_key = f"{_normalize_query(query)}|{bbox or ''}"
    with session_scope() as s:
        row = s.execute(
            select(GeocodeCache).where(GeocodeCache.query_norm == cache_key)
        ).scalar_one_or_none()
        if row is not None:
            return GeocodeResult(row.lat, row.lng, row.matched_text)

    api_key = os.environ.get("YANDEX_GEOCODE_API_KEY", "")
    params = {
        "apikey": api_key,
        "format": "json",
        "geocode": query,
        "lang": "ru_RU",
        "results": 1,
    }
    if bbox:
        params["bbox"] = bbox
        params["rspn"] = 1
    r = httpx.get(
        "https://geocode-maps.yandex.ru/1.x/",
        params=params,
        timeout=10.0,
    )
    r.raise_for_status()
    data = r.json()
    feats = (
        data.get("response", {})
        .get("GeoObjectCollection", {})
        .get("featureMember", [])
    )
    if not feats:
        result = GeocodeResult(None, None, None)
    else:
        obj = feats[0]["GeoObject"]
        lng_str, lat_str = obj["Point"]["pos"].split()
        result = GeocodeResult(
            lat=float(lat_str),
            lng=float(lng_str),
            matched_text=obj["metaDataProperty"]["GeocoderMetaData"]["text"],
        )
    with session_scope() as s:
        stmt = (
            pg_insert(GeocodeCache)
            .values(
                query_norm=cache_key,
                lat=result.lat,
                lng=result.lng,
                matched_text=result.matched_text,
                raw_response=data,
            )
            .on_conflict_do_nothing(index_elements=["query_norm"])
        )
        s.execute(stmt)
    return result


def _coerce_seconds(val) -> float:
    """Yandex durations come either as a bare number of seconds or as
    {"value": <seconds>, "text": ...}. Return seconds, 0.0 if unparseable."""
    if isinstance(val, dict):
        val = val.get("value", 0)
    try:
        return float(val or 0)
    except (TypeError, ValueError):
        return 0.0


def _total_duration_seconds(data: dict) -> float:
    """Total trip duration in seconds from a Yandex Router /v2/route response.

    The Router API exposes duration ONLY at route.legs[].steps[].duration
    (seconds) — there is no leg-level or route-level duration field. Summing
    every step across every leg is the documented way to get total travel time.
    Falls back to any leg-level / route-level duration if a future response
    shape provides one.
    """
    route = data.get("route") or {}
    legs = route.get("legs") or []
    total = 0.0
    for leg in legs:
        steps = leg.get("steps") or []
        leg_total = sum(_coerce_seconds(st.get("duration")) for st in steps)
        if leg_total == 0.0:
            leg_total = _coerce_seconds(leg.get("duration"))
        total += leg_total
    if total == 0.0:
        total = _coerce_seconds(route.get("duration"))
    return total


def route_minutes(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    mode: str = "car",
) -> int | None:
    """Real travel time in minutes from the Yandex Routing API, else None.

    Returns None — and the caller renders no commute line — whenever a *real*
    route cannot be obtained:
      - either endpoint sits outside Uzbekistan (garbage geocode),
      - no YANDEX_ROUTING_API_KEY is configured, or
      - the routing call fails / returns no duration.

    We deliberately do NOT fall back to a straight-line estimate. A commute
    figure shown to a user must be a genuine routed time, never a guess dressed
    up as one — that masquerade is exactly what produced the bogus ~41 500-min
    values seen in old matches.
    """
    if not (_in_uzbekistan(origin_lat, origin_lng) and _in_uzbekistan(dest_lat, dest_lng)):
        log.warning(
            "route_minutes: coords outside UZ envelope, refusing route "
            "origin=(%s,%s) dest=(%s,%s)",
            origin_lat, origin_lng, dest_lat, dest_lng,
        )
        return None

    api_key = os.environ.get("YANDEX_ROUTING_API_KEY", "")
    if not api_key:
        return None

    _MODE_MAP = {"car": "driving", "public": "transit", "walk": "walking"}
    yandex_mode = _MODE_MAP.get(mode, "driving")
    try:
        r = httpx.get(
            "https://api.routing.yandex.net/v2/route",
            params={
                "apikey": api_key,
                "waypoints": f"{origin_lat},{origin_lng}|{dest_lat},{dest_lng}",
                "mode": yandex_mode,
                "lang": "ru_RU",
            },
            timeout=10.0,
        )
        r.raise_for_status()
        duration_s = _total_duration_seconds(r.json())
    except Exception as exc:
        log.warning("yandex routing API failed (%s); no commute shown", exc)
        return None

    return max(1, round(duration_s / 60)) if duration_s > 0 else None

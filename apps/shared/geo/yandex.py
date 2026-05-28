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

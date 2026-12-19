import logging
from datetime import UTC, datetime

from sqlalchemy import select, update

from apps.shared.db import session_scope
from apps.shared.enums import ListingState, OlxCategory, PosterRole
from apps.shared.models import Listing, ScrapeRunHealth
from apps.shared.scraping.olx_api import Offer, OlxUnavailable, fetch_newest_offers

log = logging.getLogger(__name__)


def scrape_olx() -> dict:
    """Store OLX's newest Tashkent rentals as PENDING_ENRICH listings."""
    try:
        offers = fetch_newest_offers()
    except OlxUnavailable:
        _record_health(success=False)
        raise

    now = datetime.now(UTC)
    by_url = {o.url: o for o in offers}
    with session_scope() as s:
        known = set(
            s.execute(select(Listing.source_url).where(Listing.source_url.in_(by_url))).scalars()
        )
        s.execute(update(Listing).where(Listing.source_url.in_(known)).values(last_seen_at=now))
        new = [_listing_from_offer(o, now) for url, o in by_url.items() if url not in known]
        s.add_all(new)
    _record_health(success=True)
    return {"discovered": len(by_url), "inserted": len(new)}


def _listing_from_offer(o: Offer, now: datetime) -> Listing:
    return Listing(
        source="olx",
        source_url=o.url,
        source_listing_id=o.listing_id,
        source_category=OlxCategory.LONG_TERM,
        title=o.title,
        description_raw=o.description,
        price_raw=o.price_raw,
        currency_raw=o.currency_raw,
        price_uzs=o.price_uzs,
        rooms=o.rooms,
        floor=o.floor,
        total_floors=o.total_floors,
        is_first_floor=o.floor == 1 if o.floor is not None else None,
        is_furnished=o.is_furnished,
        # OLX marks agencies itself; for everyone else the LLM judges the text.
        poster_role=PosterRole.AGENT if o.is_agent else None,
        poster_id=o.poster_id,
        area=o.area,
        location_text=o.location_text,
        lat=o.lat,
        lng=o.lng,
        image_urls=o.image_urls,
        image_phashes=[],
        contact_phones=[],
        state=ListingState.PENDING_ENRICH,
        posted_at=o.posted_at,
        last_seen_at=now,
    )


def _record_health(*, success: bool) -> None:
    with session_scope() as s:
        s.add(
            ScrapeRunHealth(
                category=OlxCategory.LONG_TERM,
                success_count=int(success),
                failure_count=int(not success),
            )
        )

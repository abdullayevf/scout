import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from apps.shared.db import session_scope
from apps.shared.enums import ListingState
from apps.shared.models import Listing
from apps.shared.scraping.olx_api import is_offer_live

log = logging.getLogger(__name__)


def recheck_active(batch_size: int = 40) -> dict:
    """Ask OLX about the active listings not seen for a day, longest-unseen first.

    Only a definite "gone" kills a listing. If OLX is refusing requests,
    OlxUnavailable propagates and the rest of the batch waits for the next run.
    """
    cutoff = datetime.now(UTC) - timedelta(days=1)
    with session_scope() as s:
        stale = s.execute(
            select(Listing.id, Listing.source_listing_id)
            .where(Listing.state == ListingState.ACTIVE, Listing.last_seen_at < cutoff)
            .order_by(Listing.last_seen_at)
            .limit(batch_size)
        ).all()

    dead = 0
    for listing_id, olx_id in stale:
        live = is_offer_live(olx_id)
        now = datetime.now(UTC)
        with session_scope() as s:
            row = s.get(Listing, listing_id)
            if live:
                row.last_seen_at = now
            else:
                row.state = ListingState.DEAD
                row.dead_at = now
                dead += 1
    return {"checked": len(stale), "flipped_dead": dead}

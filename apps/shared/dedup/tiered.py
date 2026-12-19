from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.shared.models import Listing


def find_canonical_for(session: Session, candidate: Listing) -> Listing | None:
    """Return an existing Listing that should be the canonical for `candidate`, or None."""
    # Tier 1: phone match OR pHash exact match
    if candidate.phone_hash:
        row = session.execute(
            select(Listing)
            .where(
                Listing.phone_hash == candidate.phone_hash,
                Listing.id != candidate.id,
                Listing.state != "dead",
                Listing.canonical_listing_id.is_(None),
            )
            .order_by(Listing.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()
        if row:
            return row

    if candidate.image_phashes:
        row = session.execute(
            select(Listing)
            .where(
                Listing.image_phashes.overlap(candidate.image_phashes),
                Listing.id != candidate.id,
                Listing.state != "dead",
                Listing.canonical_listing_id.is_(None),
            )
            .order_by(Listing.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()
        if row:
            return row

    # Tier 2: the same flat reposted. OLX gives only the district, so the floor and
    # building height must match too: district, rooms and price alone are shared by
    # most of the market.
    facts = (candidate.area, candidate.rooms, candidate.floor, candidate.total_floors)
    if candidate.price_uzs and all(f is not None for f in facts):
        row = session.execute(
            select(Listing)
            .where(
                Listing.id != candidate.id,
                Listing.state != "dead",
                Listing.canonical_listing_id.is_(None),
                Listing.area == candidate.area,
                Listing.rooms == candidate.rooms,
                Listing.floor == candidate.floor,
                Listing.total_floors == candidate.total_floors,
                Listing.price_uzs.between(
                    int(candidate.price_uzs * 0.95), int(candidate.price_uzs * 1.05)
                ),
            )
            .order_by(Listing.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()
        if row:
            return row

    # Tier 3 (cosine) is intentionally deferred — pgvector kNN is added once we have inventory volume.
    return None


def dedup_decide(session: Session, candidate: Listing) -> Listing | None:
    """Sets candidate.canonical_listing_id if a canonical is found. Returns the canonical (or None)."""
    canonical = find_canonical_for(session, candidate)
    if canonical:
        candidate.canonical_listing_id = canonical.id
    return canonical

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.shared.config import settings
from apps.shared.db import session_scope
from apps.shared.dedup.tiered import dedup_decide
from apps.shared.enrichment import embed, language, risk
from apps.shared.enrichment.classify import classify_listing
from apps.shared.enrichment.images import phash_photos
from apps.shared.enums import ListingState, PosterRole
from apps.shared.llm.gemini import GeminiClient, LLMUnavailable
from apps.shared.models import Listing
from apps.shared.phone import extract_phones, hash_phone
from apps.workers.tasks.match import match_fanout_listing

log = logging.getLogger(__name__)

AGENT_KEYWORDS = ("посредник", "комисси", "агент", "vositachi", "agent", "broker")
MAX_ATTEMPTS = 3
PARALLEL = 5


@dataclass(frozen=True)
class Enrichment:
    """What the network calls learned about one listing."""

    language: str
    description_ru: str
    facts: dict
    image_phashes: list[str]
    embedding: list[float]


def is_deliverable(listing) -> bool:
    """Listing-completeness invariant.

    True iff the listing carries a price and an area. A phone is NOT required:
    OLX only reveals it to a person on the site, so the bot deep-links to
    `source_url` (always present) when the text contains no number. This is the
    SOLE gate for PENDING_ENRICH→ACTIVE, kept in one pure, testable function
    instead of scattered downstream null-checks.
    """
    return listing.price_uzs is not None and listing.area is not None


def enrich_pending_listings(deadline: float | None = None) -> dict:
    """Enrich the newest pending listings and match each one that becomes active.

    Newest first: a fresh ad is worth an instant alert, an old backlog is not.
    `deadline` is a time.monotonic() value after which no new batch starts.
    """
    _retire_incomplete()
    with session_scope() as s:
        pending = list(
            s.execute(
                select(Listing)
                .where(Listing.state == ListingState.PENDING_ENRICH)
                .order_by(Listing.posted_at.desc())
                .limit(settings.enrich_per_tick)
            ).scalars()
        )

    llm = GeminiClient()
    result = {"activated": 0, "failed": 0, "matches": 0}
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        for i in range(0, len(pending), PARALLEL):
            if deadline is not None and time.monotonic() > deadline:
                break
            batch = pending[i : i + PARALLEL]
            futures = [pool.submit(_fetch, row, llm) for row in batch]
            # Saved one at a time, so duplicates within a batch see each other.
            for row, future in zip(batch, futures, strict=True):
                try:
                    enrichment = future.result()
                except LLMUnavailable:
                    raise
                except Exception:
                    log.exception("enrichment failed for listing %s", row.id)
                    _record_failure(row.id)
                    result["failed"] += 1
                    continue
                _save(row.id, enrichment)
                result["activated"] += 1
                result["matches"] += match_fanout_listing(row.id).get("inserted", 0)
    return result


def _retire_incomplete() -> None:
    """Every fact is_deliverable needs is known at scrape time, so a listing
    without them can never become active: retire it before paying for an LLM call."""
    with session_scope() as s:
        for row in s.execute(
            select(Listing).where(
                Listing.state == ListingState.PENDING_ENRICH,
                Listing.price_uzs.is_(None) | Listing.area.is_(None),
            )
        ).scalars():
            _mark_dead(row)


def _fetch(row: Listing, llm) -> Enrichment:
    """All slow network work for one listing. Touches no database."""
    lang = language.detect_language(f"{row.title}\n{row.description_raw}")
    facts = classify_listing(
        title=row.title,
        description=row.description_raw,
        translate=language.needs_translation(row.description_raw, lang),
        llm=llm,
    )
    description_ru = facts.get("description_ru") or row.description_raw
    text = embed.build_listing_embedding_text(
        title=row.title,
        description_ru=description_ru,
        summary_one_line=facts.get("summary_one_line"),
        rooms=row.rooms,
        area=row.area,
        price_uzs=row.price_uzs,
        is_furnished=row.is_furnished,
        has_parking=facts.get("has_parking"),
        bathroom_type=facts.get("bathroom_type"),
    )
    return Enrichment(
        language=lang,
        description_ru=description_ru,
        facts=facts,
        image_phashes=phash_photos(row.image_urls),
        embedding=embed.embed_listing(text, llm=llm),
    )


def _save(listing_id: int, e: Enrichment) -> None:
    with session_scope() as s:
        row = s.get(Listing, listing_id)
        row.language_detected = e.language
        row.description_ru = e.description_ru
        row.search_type_listing = e.facts["search_type"]
        row.gender_constraint_listing = e.facts["gender_constraint"]
        row.has_parking = e.facts.get("has_parking")
        row.bathroom_type = e.facts["bathroom_type"]
        row.poster_role = row.poster_role or e.facts["poster_role"]
        row.agent_fee_text = e.facts.get("agent_fee_text")
        row.summary_one_line = e.facts["summary_one_line"]
        row.image_phashes = e.image_phashes
        row.embedding = e.embedding

        row.contact_phones = extract_phones(row.description_raw, row.description_ru, row.title)
        if row.contact_phones:
            row.contact_phone_raw = row.contact_phones[0]
            row.phone_hash = hash_phone(row.contact_phones[0])

        row.risk_score, row.risk_flags = _risk(s, row)
        row.suppressed = row.risk_score >= 3  # HARD threshold; soft warnings come from flags
        dedup_decide(s, row)

        row.enriched_at = datetime.now(UTC)
        if is_deliverable(row):
            row.state = ListingState.ACTIVE
        else:
            _mark_dead(row)


def _risk(s: Session, row: Listing) -> tuple[int, dict]:
    phone_seen_unrelated = 0
    cross_collision = False
    if row.phone_hash:
        phone_seen_unrelated = s.execute(
            select(func.count(Listing.id)).where(
                Listing.phone_hash == row.phone_hash, Listing.id != row.id
            )
        ).scalar_one()
        # The same photo posted under a different phone number.
        if row.image_phashes:
            cross_collision = (
                s.execute(
                    select(Listing.id)
                    .where(
                        Listing.image_phashes.overlap(row.image_phashes),
                        Listing.phone_hash != row.phone_hash,
                        Listing.id != row.id,
                    )
                    .limit(1)
                ).first()
                is not None
            )
    return risk.compute_risk(
        price_uzs=row.price_uzs,
        # Price outliers stay off until there is enough data per area.
        area_median=None,
        area_stdev=None,
        phone_seen_unrelated=phone_seen_unrelated,
        cross_phash_collision=cross_collision,
        agent_keywords_present=any(kw in row.description_ru.lower() for kw in AGENT_KEYWORDS),
        poster_role=row.poster_role or PosterRole.UNKNOWN,
    )


def _record_failure(listing_id: int) -> None:
    with session_scope() as s:
        row = s.get(Listing, listing_id)
        row.enrich_attempts += 1
        if row.enrich_attempts >= MAX_ATTEMPTS:
            _mark_dead(row)


def _mark_dead(row: Listing) -> None:
    row.state = ListingState.DEAD
    row.dead_at = datetime.now(UTC)

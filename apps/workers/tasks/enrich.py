import logging
from datetime import UTC, datetime

from sqlalchemy import select

from apps.shared.config import settings
from apps.shared.db import session_scope
from apps.shared.dedup.tiered import dedup_decide
from apps.shared.enrichment import currency, embed, images, language, risk, translate
from apps.shared.enrichment.classify import classify_listing
from apps.shared.enums import ListingState, PosterRole
from apps.shared.geo.yandex import geocode
from apps.shared.llm.gemini import GeminiClient
from apps.shared.models import Listing
from apps.shared.phone import extract_phones, hash_phone, normalize_phone
from apps.shared.scraping.olx_parser import parse_detail_page
from apps.shared.scraping.playwright_detail import DetailFetcher
from apps.workers.celery_app import app

log = logging.getLogger(__name__)

AGENT_KEYWORDS = ("посредник", "комисси", "агент", "vositachi", "agent", "broker")


def is_deliverable(listing) -> bool:
    """Listing-completeness invariant.

    True iff the listing carries a price and an area. A phone is NOT required:
    OLX's anti-bot blocks server-side reveal, so most listings have no
    extractable number — the bot deep-links to `source_url` (always present)
    when no phone is known. This is the SOLE gate for the PENDING_ENRICH→ACTIVE
    flip, keeping the invariant in one pure, testable function instead of
    scattered downstream null-checks.
    """
    return listing.price_uzs is not None and listing.area is not None


def _enrich_one(listing_id: int) -> dict:
    llm = GeminiClient()
    with session_scope() as s:
        row = s.get(Listing, listing_id)
        if row is None or row.state != ListingState.PENDING_ENRICH:
            return {"ok": False, "reason": "not pending"}

        # 0. detail page — the list scrape only stores a skeleton (title +
        # price), so this is where the listing gets its description, images,
        # parameters and revealed phone. One Playwright load owns all of it;
        # parse_detail_page is the single parser for the returned HTML.
        revealed = None
        try:
            import asyncio

            detail = asyncio.run(DetailFetcher().fetch(row.source_url))
        except Exception as e:
            log.warning("detail fetch failed for %s: %s", row.source_url, e)
            detail = None
        if not detail or not detail.html:
            # Invariant: a listing only becomes ACTIVE once it has real detail
            # data. A blocked/failed fetch leaves it PENDING_ENRICH so the next
            # enrich cycle retries it — never enrich an empty skeleton.
            return {"ok": False, "reason": "detail fetch failed", "listing_id": listing_id}
        d = parse_detail_page(detail.html)
        row.title = d.title or row.title
        row.description_raw = d.description_raw or row.description_raw
        row.price_raw = d.price_raw or row.price_raw
        row.currency_raw = d.currency_raw or row.currency_raw
        row.location_text = d.location_text or row.location_text
        row.rooms = d.rooms or row.rooms
        row.floor = d.floor or row.floor
        row.total_floors = d.total_floors or row.total_floors
        if d.images:
            row.image_urls = d.images
        revealed = detail.revealed_phone

        # 1. language
        lang = language.detect_language(f"{row.title}\n{row.description_raw}")
        # 2. translate to ru
        row.description_ru = translate.ensure_ru(row.description_raw, language=lang, llm=llm)
        row.language_detected = lang

        # 3. currency normalization — currency comes from a marker in the price
        # text when present, else from row.currency_raw (the detail parser sets
        # it when the price text is bare digits). One resolver owns this logic.
        if row.price_raw and row.price_uzs is None:
            row.price_uzs = currency.price_to_uzs(
                row.price_raw, row.currency_raw, usd_rate=currency.fetch_cbu_usd_to_uzs()
            )

        # 4. LLM classify
        classification = classify_listing(
            title=row.title, description_ru=row.description_ru or "", llm=llm
        )
        row.search_type_listing = classification["search_type"]
        row.gender_constraint_listing = classification["gender_constraint"]
        row.is_furnished = classification.get("is_furnished")
        row.has_parking = classification.get("has_parking")
        row.is_first_floor = classification.get("is_first_floor")
        row.bathroom_type = classification.get("bathroom_type")
        row.poster_role = classification.get("poster_role", PosterRole.UNKNOWN)
        row.agent_fee_text = classification.get("agent_fee_text")
        row.summary_one_line = classification.get("summary_one_line")

        # 5. images + pHash
        phashes: list[str] = []
        for url in row.image_urls or []:
            try:
                _, h = images.download_and_phash(url, storage_dir=settings.image_storage_dir)
                phashes.append(h)
            except Exception as e:
                log.warning("image download failed for %s: %s", url, e)
        row.image_phashes = phashes

        # 6. geocode
        if row.location_text:
            g = geocode(row.location_text + ", Ташкент")
            row.lat, row.lng = g.lat, g.lng

        # 7. phones — the reveal button (captured in step 0) is the preferred
        # source, but it fails sometimes (CloudFront). Always also scrape
        # numbers out of the now-populated description/title so Contact still
        # works when the reveal fails.
        phones: list[str] = []
        revealed_norm = normalize_phone(revealed) if revealed else None
        if revealed_norm:
            phones.append(revealed_norm)
        for p in extract_phones(row.description_raw, row.description_ru, row.title):
            if p not in phones:
                phones.append(p)

        row.contact_phones = phones
        if phones:
            # primary = revealed number if we got one, else first from text
            primary = revealed_norm or phones[0]
            row.contact_phone_raw = revealed or row.contact_phone_raw or primary
            row.phone_hash = hash_phone(primary)

        # 8. risk score
        agent_kw = any(kw in (row.description_ru or "").lower() for kw in AGENT_KEYWORDS)
        from sqlalchemy import func

        phone_seen_unrelated = 0
        if row.phone_hash:
            phone_seen_unrelated = s.execute(
                select(func.count(Listing.id)).where(
                    Listing.phone_hash == row.phone_hash,
                    Listing.id != row.id,
                )
            ).scalar_one()
        # cross-phash collision: any other listing shares any of our phashes
        # with a different phone_hash
        cross_collision = False
        if phashes and row.phone_hash:
            cross_collision = bool(
                s.execute(
                    select(Listing.id)
                    .where(
                        Listing.image_phashes.overlap(phashes),
                        Listing.phone_hash != row.phone_hash,
                        Listing.id != row.id,
                    )
                    .limit(1)
                ).first()
            )

        # area median + stdev placeholders — Plan 1 leaves these None until
        # we have enough data
        area_median = None
        area_stdev = None
        score, flags = risk.compute_risk(
            price_uzs=row.price_uzs,
            area_median=area_median,
            area_stdev=area_stdev,
            phone_seen_unrelated=phone_seen_unrelated,
            cross_phash_collision=cross_collision,
            agent_keywords_present=agent_kw,
            poster_role=row.poster_role or PosterRole.UNKNOWN,
        )
        row.risk_score = score
        row.risk_flags = flags
        row.suppressed = score >= 3  # HARD threshold; soft warnings come from flags

        # 9a. dedup — set canonical_listing_id if a match is found
        dedup_decide(s, row)

        # 9. embed
        emb_text = embed.build_listing_embedding_text(
            title=row.title,
            description_ru=row.description_ru or "",
            summary_one_line=row.summary_one_line,
            rooms=row.rooms,
            area=row.area,
            price_uzs=row.price_uzs,
            is_furnished=row.is_furnished,
            has_parking=row.has_parking,
            bathroom_type=row.bathroom_type,
        )
        row.embedding = embed.embed_listing(emb_text, llm=llm)

        # 10. flip state — is_deliverable is the sole owner of this transition.
        # The page already loaded (a blocked fetch returned at the top), so a
        # listing still missing phone/price/area after a full enrich pass won't
        # gain them by retrying the same page: mark it DEAD rather than clog the
        # PENDING queue or surface a dead-end match.
        row.enriched_at = datetime.now(UTC)
        if not is_deliverable(row):
            row.state = ListingState.DEAD
            row.dead_at = datetime.now(UTC)
            return {"ok": False, "reason": "incomplete", "listing_id": listing_id}
        row.state = ListingState.ACTIVE

    return {"ok": True, "listing_id": listing_id}


@app.task(name="enrich.listing", bind=True, max_retries=3, default_retry_delay=120)
def enrich_listing(self, listing_id: int) -> dict:
    result = _enrich_one(listing_id)
    if result.get("ok"):
        from apps.workers.tasks.match import match_fanout_listing

        match_fanout_listing.delay(listing_id)
    return result


@app.task(name="enrich.listings.pending")
def enrich_pending_listings(batch_size: int = 50) -> dict:
    """Find pending listings and dispatch one enrich task per row."""
    with session_scope() as s:
        ids = (
            s.execute(
                select(Listing.id)
                .where(Listing.state == ListingState.PENDING_ENRICH)
                .order_by(Listing.created_at.asc())
                .limit(batch_size)
            )
            .scalars()
            .all()
        )
    for lid in ids:
        enrich_listing.delay(lid)
    return {"dispatched": len(ids)}

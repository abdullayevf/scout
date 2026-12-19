"""Scrape -> enrich -> match against a real database, with only HTTP faked."""

import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import select

from apps.shared.db import session_scope
from apps.shared.enums import ListingState, MatchState, PosterRole, UserState
from apps.shared.llm.gemini import LLMUnavailable
from apps.shared.models import Listing, Match, ScrapeRunHealth, User
from apps.shared.scraping.olx_api import OlxUnavailable, parse_offer
from apps.workers.tasks.enrich import MAX_ATTEMPTS, enrich_pending_listings
from apps.workers.tasks.recheck import recheck_active
from apps.workers.tasks.scrape import scrape_olx

RAW = json.loads(Path("tests/fixtures/olx_offer.json").read_text())
FACTS = json.loads(Path("tests/fixtures/gemini_classify_owner.json").read_text())

pytestmark = pytest.mark.usefixtures("engine")


class FakeLLM:
    def generate_json(self, prompt, schema):
        if "description_ru" in schema["properties"]:
            return {**FACTS, "description_ru": "Перевод"}
        return dict(FACTS)

    def embed(self, text):
        return [0.1] * 3072


def _offer(n: int = 1, **changes):
    raw = copy.deepcopy(RAW)
    raw.update(id=n, url=f"https://www.olx.uz/{n}", created_time=f"2026-12-19T10:{n:02}:00+05:00")
    raw.update(changes)
    return parse_offer(raw)


def _scrape(*offers):
    with patch("apps.workers.tasks.scrape.fetch_newest_offers", return_value=list(offers)):
        return scrape_olx()


def _enrich(llm=None, **kw):
    with (
        patch("apps.workers.tasks.enrich.GeminiClient", return_value=llm or FakeLLM()),
        patch("apps.workers.tasks.enrich.phash_photos", return_value=[]),
    ):
        return enrich_pending_listings(**kw)


def _listings() -> list[Listing]:
    with session_scope() as s:
        return list(s.execute(select(Listing).order_by(Listing.id)).scalars())


def test_scraped_listing_becomes_active_and_matches_a_user():
    with session_scope() as s:
        s.add(
            User(
                tg_user_id=1,
                state=UserState.ACTIVE,
                search_type="whole_apt_solo",
                budget_max=9_000_000,
                areas=["Yunusabad"],
                axis_priority={"area": "MUST"},
                agent_filter="owner_only",
                preference_embedding=[0.1] * 3072,
            )
        )
    assert _scrape(_offer()) == {"discovered": 1, "inserted": 1}
    assert _enrich() == {"activated": 1, "failed": 0, "matches": 1}

    (row,) = _listings()
    assert row.state == ListingState.ACTIVE
    assert (row.area, row.price_uzs, row.is_first_floor) == ("Yunusabad", 7_933_510, False)
    assert row.contact_phones == ["998901234567"]
    with session_scope() as s:
        assert s.execute(select(Match.state)).scalars().all() == [MatchState.PENDING]


def test_rescrape_only_refreshes_last_seen():
    _scrape(_offer())
    before = _listings()[0].last_seen_at
    assert _scrape(_offer())["inserted"] == 0
    assert _listings()[0].last_seen_at > before


def test_failed_scrape_is_recorded_for_the_admin_page():
    with (
        patch("apps.workers.tasks.scrape.fetch_newest_offers", side_effect=OlxUnavailable("403")),
        pytest.raises(OlxUnavailable),
    ):
        scrape_olx()
    with session_scope() as s:
        assert s.execute(select(ScrapeRunHealth.failure_count)).scalar_one() == 1


def test_uzbek_description_is_translated():
    _scrape(_offer(description="Ikki xonali kvartira ijaraga beriladi"))
    _enrich()
    assert _listings()[0].description_ru == "Перевод"


def test_olx_agency_flag_outranks_the_llm():
    _scrape(_offer(business=True))
    _enrich()
    assert _listings()[0].poster_role == PosterRole.AGENT


def test_incomplete_listing_dies_without_an_llm_call():
    _scrape(_offer(location={}))
    with patch.object(FakeLLM, "generate_json") as llm_call:
        _enrich()
    llm_call.assert_not_called()
    assert _listings()[0].state == ListingState.DEAD


def test_duplicates_enriched_in_one_batch_are_collapsed():
    _scrape(_offer(1), _offer(2))
    _enrich()
    assert sum(r.canonical_listing_id is not None for r in _listings()) == 1


def test_outage_leaves_listings_pending_and_blameless():
    _scrape(_offer())
    with (
        patch.object(FakeLLM, "generate_json", side_effect=LLMUnavailable("429")),
        pytest.raises(LLMUnavailable),
    ):
        _enrich()
    (row,) = _listings()
    assert (row.state, row.enrich_attempts) == (ListingState.PENDING_ENRICH, 0)


def test_listing_that_keeps_failing_is_retired():
    _scrape(_offer())
    with patch.object(FakeLLM, "generate_json", side_effect=ValueError("bad json")):
        for _ in range(MAX_ATTEMPTS):
            assert _enrich()["failed"] == 1
    assert _listings()[0].state == ListingState.DEAD


def test_no_new_batch_starts_after_the_deadline():
    _scrape(_offer())
    assert _enrich(deadline=0.0)["activated"] == 0
    assert _listings()[0].state == ListingState.PENDING_ENRICH


def _make_stale():
    _scrape(_offer(1), _offer(2))
    with session_scope() as s:
        for row in s.execute(select(Listing)).scalars():
            row.state = ListingState.ACTIVE
            row.last_seen_at = datetime.now(UTC) - timedelta(days=2)


def test_recheck_kills_only_removed_ads():
    _make_stale()
    with patch("apps.workers.tasks.recheck.is_offer_live", side_effect=lambda i: i == "1"):
        assert recheck_active() == {"checked": 2, "flipped_dead": 1}
    assert [r.state for r in _listings()] == [ListingState.ACTIVE, ListingState.DEAD]


def test_recheck_keeps_inventory_when_olx_blocks_us():
    _make_stale()
    with (
        patch("apps.workers.tasks.recheck.is_offer_live", side_effect=OlxUnavailable("403")),
        pytest.raises(OlxUnavailable),
    ):
        recheck_active()
    assert {r.state for r in _listings()} == {ListingState.ACTIVE}

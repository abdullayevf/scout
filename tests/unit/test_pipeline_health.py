from datetime import UTC, datetime, timedelta

import pytest

from apps.shared.enums import (
    GenderConstraint,
    ListingState,
    PosterRole,
    SearchType,
)
from apps.shared.models import Base, Listing


@pytest.fixture(autouse=True)
def clean_tables(engine, db_session):
    """Drop and recreate all tables before each test to ensure isolation."""
    db_session.close()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


def _listing(db_session, **kw):
    defaults = dict(
        source="olx",
        source_listing_id=str(kw.get("id_suffix", "x")),
        source_category="long_term_apt",
        source_url=f"https://www.olx.uz/{kw.get('id_suffix', 'x')}",
        title="t",
        description_raw="",
        description_ru="квартира",
        state=ListingState.ACTIVE,
        price_uzs=1_500_000,
        rooms=2,
        area="Yunusabad",
        search_type_listing=SearchType.WHOLE_APT_SOLO,
        gender_constraint_listing=GenderConstraint.ANY,
        poster_role=PosterRole.OWNER,
        phone_hash="ph",
        posted_at=datetime.now(UTC) - timedelta(minutes=15),
        embedding=[0.1] * 3072,
        risk_score=0,
        suppressed=False,
        image_urls=[],
        image_phashes=[],
        contact_phones=[],
    )
    kw.pop("id_suffix", None)
    defaults.update(kw)
    listing = Listing(**defaults)
    db_session.add(listing)
    db_session.flush()
    return listing


def test_funnel_counts_by_state(engine, db_session):
    from apps.shared.kpi import pipeline_health

    _listing(db_session, id_suffix="a", state=ListingState.PENDING_ENRICH)
    _listing(db_session, id_suffix="b", state=ListingState.ACTIVE)
    _listing(db_session, id_suffix="c", state=ListingState.ACTIVE)
    _listing(db_session, id_suffix="d", state=ListingState.DEAD)
    db_session.commit()
    out = pipeline_health(db_session)
    assert out["funnel"] == {"pending_enrich": 1, "active": 2, "dead": 1}


def test_funnel_missing_state_is_zero(engine, db_session):
    from apps.shared.kpi import pipeline_health

    _listing(db_session, id_suffix="a", state=ListingState.ACTIVE)
    db_session.commit()
    out = pipeline_health(db_session)
    assert out["funnel"]["dead"] == 0
    assert out["funnel"]["pending_enrich"] == 0


def test_phone_fill_pct(engine, db_session):
    from apps.shared.kpi import pipeline_health

    _listing(db_session, id_suffix="a", state=ListingState.ACTIVE, contact_phones=["998901112233"])
    _listing(db_session, id_suffix="b", state=ListingState.ACTIVE, contact_phones=[])
    _listing(db_session, id_suffix="c", state=ListingState.ACTIVE, contact_phones=[])
    db_session.commit()
    out = pipeline_health(db_session)
    assert out["phone_fill"]["with_phone"] == 1
    assert out["phone_fill"]["active_total"] == 3
    assert abs(out["phone_fill"]["pct"] - 33.3) < 0.1


def test_phone_fill_zero_active_guards_division(engine, db_session):
    from apps.shared.kpi import pipeline_health

    out = pipeline_health(db_session)
    assert out["phone_fill"] == {"with_phone": 0, "active_total": 0, "pct": 0.0}


def test_throughput_respects_time_windows(engine, db_session):
    from apps.shared.kpi import pipeline_health

    now = datetime.now(UTC)
    _listing(db_session, id_suffix="a", enriched_at=now - timedelta(minutes=30))
    _listing(db_session, id_suffix="b", enriched_at=now - timedelta(hours=5))
    _listing(db_session, id_suffix="c", enriched_at=now - timedelta(hours=48))
    db_session.commit()
    out = pipeline_health(db_session)
    assert out["throughput"]["enriched_1h"] == 1
    assert out["throughput"]["enriched_24h"] == 2


def test_freshness_ages_and_none_on_empty(engine, db_session):
    from apps.shared.kpi import pipeline_health

    out_empty = pipeline_health(db_session)
    assert out_empty["freshness"]["newest_listing_age_min"] is None
    assert out_empty["freshness"]["last_enrich_age_min"] is None
    _listing(db_session, id_suffix="a", enriched_at=datetime.now(UTC) - timedelta(minutes=10))
    db_session.commit()
    out = pipeline_health(db_session)
    assert out["freshness"]["newest_listing_age_min"] is not None
    assert 0 <= out["freshness"]["newest_listing_age_min"] < 5
    assert 8 < out["freshness"]["last_enrich_age_min"] < 12

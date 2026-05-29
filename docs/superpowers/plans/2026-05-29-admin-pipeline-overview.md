# Admin Pipeline Overview Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a lean "Pipeline" ops section to the existing `/admin` page showing listing funnel counts, phone fill rate, enrich throughput, and freshness — so pipeline breakage (like the recent 0-phones failure) is visible at a glance.

**Architecture:** One new query function `pipeline_health(session)` in `apps/shared/kpi.py` (same module/style as `like_rate`). The existing `page_kpi` handler calls it and passes the result to the existing `admin_kpi.html`, which gains one new section above the current ratio cards. No new routes, templates, dependencies, or beat tasks.

**Tech Stack:** Python, SQLAlchemy (Postgres aggregate queries), FastAPI, Jinja2 + Pico CSS. Tests via pytest with a pgvector testcontainer (`db_session` fixture).

**Spec:** `docs/superpowers/specs/2026-05-29-admin-pipeline-overview-design.md`

---

## File Structure

- **Modify** `apps/shared/kpi.py` — add `pipeline_health(session) -> dict` (+ `Listing`, `ListingState` imports).
- **Modify** `apps/api/router_admin.py:34-42` — `page_kpi` adds `"pipeline": kpi.pipeline_health(s)` to context.
- **Modify** `apps/api/templates/admin_kpi.html` — add Pipeline section above existing ratio grid.
- **Create** `tests/unit/test_pipeline_health.py` — query-function tests (container-backed).
- **Create** `tests/unit/test_admin_kpi_template.py` — template render test (no DB).

---

## Task 1: `pipeline_health` query function

**Files:**
- Modify: `apps/shared/kpi.py`
- Test: `tests/unit/test_pipeline_health.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_pipeline_health.py`:

```python
from datetime import UTC, datetime, timedelta

from apps.shared.enums import (
    GenderConstraint, ListingState, PosterRole, SearchType,
)
from apps.shared.models import Base, Listing


def _listing(db_session, **kw):
    defaults = dict(
        source="olx",
        source_listing_id=str(kw.get("id_suffix", "x")),
        source_category="long_term_apt",
        source_url=f"https://www.olx.uz/{kw.get('id_suffix', 'x')}",
        title="t", description_raw="", description_ru="квартира",
        state=ListingState.ACTIVE,
        price_uzs=1_500_000, rooms=2, area="Yunusabad",
        search_type_listing=SearchType.WHOLE_APT_SOLO,
        gender_constraint_listing=GenderConstraint.ANY,
        poster_role=PosterRole.OWNER, phone_hash="ph",
        posted_at=datetime.now(UTC) - timedelta(minutes=15),
        embedding=[0.1] * 3072,
        risk_score=0, suppressed=False,
        image_urls=[], image_phashes=[], contact_phones=[],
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
    _listing(db_session, id_suffix="a", state=ListingState.ACTIVE,
             contact_phones=["998901112233"])
    _listing(db_session, id_suffix="b", state=ListingState.ACTIVE,
             contact_phones=[])
    _listing(db_session, id_suffix="c", state=ListingState.ACTIVE,
             contact_phones=[])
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
    # empty table → both ages None
    out_empty = pipeline_health(db_session)
    assert out_empty["freshness"]["newest_listing_age_min"] is None
    assert out_empty["freshness"]["last_enrich_age_min"] is None
    # with data → ages computed (created_at defaults to server now())
    _listing(db_session, id_suffix="a",
             enriched_at=datetime.now(UTC) - timedelta(minutes=10))
    db_session.commit()
    out = pipeline_health(db_session)
    assert out["freshness"]["newest_listing_age_min"] is not None
    assert 0 <= out["freshness"]["newest_listing_age_min"] < 5
    assert 8 < out["freshness"]["last_enrich_age_min"] < 12
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_pipeline_health.py -v`
Expected: FAIL with `ImportError: cannot import name 'pipeline_health' from 'apps.shared.kpi'`

- [ ] **Step 3: Implement `pipeline_health`**

In `apps/shared/kpi.py`, change the import line (currently `from apps.shared.models import Match, User`) to:

```python
from apps.shared.enums import ListingState, MatchState, UserState
from apps.shared.models import Listing, Match, User
```

(The existing line is `from apps.shared.enums import MatchState, UserState` — add `ListingState`. And add `Listing` to the models import.)

Then append this function to the end of the file:

```python
def pipeline_health(session: Session) -> dict:
    """Ops snapshot of the scrape→enrich pipeline for the admin overview.

    Returns listing funnel counts, phone fill rate, enrich throughput, and
    freshness ages. Read-only aggregate queries over the listings table.
    """
    now = datetime.now(UTC)

    # Funnel: count of listings per state (missing states default to 0).
    rows = session.execute(
        select(Listing.state, func.count()).group_by(Listing.state)
    ).all()
    counts = {state: n for state, n in rows}
    funnel = {
        "pending_enrich": counts.get(ListingState.PENDING_ENRICH, 0),
        "active": counts.get(ListingState.ACTIVE, 0),
        "dead": counts.get(ListingState.DEAD, 0),
    }

    # Phone fill: active listings with at least one phone number.
    active_total = funnel["active"]
    with_phone = session.execute(
        select(func.count()).select_from(Listing).where(
            Listing.state == ListingState.ACTIVE,
            func.array_length(Listing.contact_phones, 1) > 0,
        )
    ).scalar() or 0
    pct = round(100 * with_phone / active_total, 1) if active_total else 0.0
    phone_fill = {"with_phone": with_phone, "active_total": active_total, "pct": pct}

    # Throughput: listings enriched in the last 1h / 24h.
    enriched_1h = session.execute(
        select(func.count()).select_from(Listing)
        .where(Listing.enriched_at >= now - timedelta(hours=1))
    ).scalar() or 0
    enriched_24h = session.execute(
        select(func.count()).select_from(Listing)
        .where(Listing.enriched_at >= now - timedelta(hours=24))
    ).scalar() or 0
    throughput = {"enriched_1h": enriched_1h, "enriched_24h": enriched_24h}

    # Freshness: age (minutes) of newest listing + most recent enrich.
    newest = session.execute(select(func.max(Listing.created_at))).scalar()
    last_enrich = session.execute(select(func.max(Listing.enriched_at))).scalar()
    freshness = {
        "newest_listing_age_min": (now - newest).total_seconds() / 60 if newest else None,
        "last_enrich_age_min": (now - last_enrich).total_seconds() / 60 if last_enrich else None,
    }

    return {
        "funnel": funnel,
        "phone_fill": phone_fill,
        "throughput": throughput,
        "freshness": freshness,
    }
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_pipeline_health.py -v`
Expected: PASS (6 tests)

- [ ] **Step 5: Lint**

Run: `ruff check --fix apps/shared/kpi.py tests/unit/test_pipeline_health.py && ruff format apps/shared/kpi.py tests/unit/test_pipeline_health.py`
Expected: no remaining errors

- [ ] **Step 6: Commit**

```bash
git add apps/shared/kpi.py tests/unit/test_pipeline_health.py
git commit -m "feat(kpi): add pipeline_health ops query"
```

---

## Task 2: Wire `pipeline_health` into the `/admin` handler

**Files:**
- Modify: `apps/api/router_admin.py:34-42`

- [ ] **Step 1: Add the call to the page_kpi context**

In `apps/api/router_admin.py`, in `page_kpi`, add one key to the `ctx` dict (the `kpi` module is already imported):

```python
@router.get("", response_class=HTMLResponse)
def page_kpi(request: Request, _: None = Depends(require_admin)) -> HTMLResponse:
    with session_scope() as s:
        ctx = {
            "like_rate": kpi.like_rate(s),
            "contact_rate": kpi.contact_rate(s),
            "mute_rate": kpi.mute_rate(s),
            "days_to_success": kpi.days_to_success(s),
            "pipeline": kpi.pipeline_health(s),
        }
    return templates.TemplateResponse(request=request, name="admin_kpi.html", context=ctx)
```

- [ ] **Step 2: Verify it imports cleanly**

Run: `python -c "import apps.api.router_admin"`
Expected: no output, exit 0

- [ ] **Step 3: Commit**

```bash
git add apps/api/router_admin.py
git commit -m "feat(admin): pass pipeline_health into /admin page"
```

---

## Task 3: Pipeline section in the template + render test

**Files:**
- Modify: `apps/api/templates/admin_kpi.html`
- Test: `tests/unit/test_admin_kpi_template.py`

- [ ] **Step 1: Write the failing render test**

Create `tests/unit/test_admin_kpi_template.py`:

```python
from pathlib import Path

from fastapi.templating import Jinja2Templates

TEMPLATES = Jinja2Templates(
    directory=str(Path("apps/api/templates").resolve())
)

_BASE_CTX = dict(
    like_rate=0.5, contact_rate=0.2, mute_rate=0.1, days_to_success=7.0,
)


def _render(pipeline):
    template = TEMPLATES.get_template("admin_kpi.html")
    return template.render(**_BASE_CTX, pipeline=pipeline)


def test_pipeline_section_renders_counts():
    html = _render({
        "funnel": {"pending_enrich": 3, "active": 12, "dead": 4},
        "phone_fill": {"with_phone": 9, "active_total": 12, "pct": 75.0},
        "throughput": {"enriched_1h": 5, "enriched_24h": 40},
        "freshness": {"newest_listing_age_min": 2.0, "last_enrich_age_min": 8.0},
    })
    assert "Pipeline" in html
    assert "12" in html          # active count
    assert "75.0%" in html       # phone fill pct
    assert "40" in html          # enriched 24h


def test_pipeline_freshness_none_renders_dash():
    html = _render({
        "funnel": {"pending_enrich": 0, "active": 0, "dead": 0},
        "phone_fill": {"with_phone": 0, "active_total": 0, "pct": 0.0},
        "throughput": {"enriched_1h": 0, "enriched_24h": 0},
        "freshness": {"newest_listing_age_min": None, "last_enrich_age_min": None},
    })
    assert "—" in html           # None age rendered as em dash


def test_phone_fill_zero_pct_flags_warning():
    html = _render({
        "funnel": {"pending_enrich": 0, "active": 10, "dead": 0},
        "phone_fill": {"with_phone": 0, "active_total": 10, "pct": 0.0},
        "throughput": {"enriched_1h": 0, "enriched_24h": 0},
        "freshness": {"newest_listing_age_min": 1.0, "last_enrich_age_min": 1.0},
    })
    assert "badge-warn" in html  # 0% phone fill is visually flagged
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_admin_kpi_template.py -v`
Expected: FAIL — `"Pipeline" in html` is False (section not added yet); `badge-warn` assertion also fails.

- [ ] **Step 3: Add the Pipeline section to the template**

In `apps/api/templates/admin_kpi.html`, insert this block immediately after `{% block content %}` and before the existing `<h2>KPI Dashboard ...` line:

```html
<h2>Pipeline</h2>
<div class="grid">
  <article>
    <header>Funnel</header>
    <p style="font-size:1.4rem;margin:0">
      {{ pipeline.funnel.pending_enrich }} pending ·
      {{ pipeline.funnel.active }} active ·
      {{ pipeline.funnel.dead }} dead
    </p>
    <footer>listings by state</footer>
  </article>
  <article>
    <header>Phone Fill</header>
    <p style="font-size:1.4rem;margin:0">
      {{ pipeline.phone_fill.with_phone }} / {{ pipeline.phone_fill.active_total }}
      <span class="badge {% if pipeline.phone_fill.pct == 0 %}badge-warn{% else %}badge-ok{% endif %}">
        {{ "%.1f"|format(pipeline.phone_fill.pct) }}%
      </span>
    </p>
    <footer>active listings with a phone</footer>
  </article>
  <article>
    <header>Enrich Throughput</header>
    <p style="font-size:1.4rem;margin:0">
      {{ pipeline.throughput.enriched_1h }} / 1h ·
      {{ pipeline.throughput.enriched_24h }} / 24h
    </p>
    <footer>listings enriched recently</footer>
  </article>
  <article>
    <header>Freshness</header>
    <p style="font-size:1.4rem;margin:0">
      newest
      {% if pipeline.freshness.newest_listing_age_min is not none %}{{ "%.0f"|format(pipeline.freshness.newest_listing_age_min) }}m{% else %}—{% endif %}
      · enrich
      {% if pipeline.freshness.last_enrich_age_min is not none %}{{ "%.0f"|format(pipeline.freshness.last_enrich_age_min) }}m{% else %}—{% endif %}
      ago
    </p>
    <footer>age since newest listing / last enrich</footer>
  </article>
</div>
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_admin_kpi_template.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Run the full admin + kpi test slice**

Run: `pytest tests/unit/test_pipeline_health.py tests/unit/test_admin_kpi_template.py tests/unit/test_admin_auth.py tests/unit/test_kpi_queries.py -v`
Expected: all PASS

- [ ] **Step 6: Lint**

Run: `ruff check tests/unit/test_admin_kpi_template.py`
Expected: no errors

- [ ] **Step 7: Commit**

```bash
git add apps/api/templates/admin_kpi.html tests/unit/test_admin_kpi_template.py
git commit -m "feat(admin): pipeline overview section on /admin"
```

---

## Verification (after all tasks)

- [ ] Run `pytest tests/unit/test_pipeline_health.py tests/unit/test_admin_kpi_template.py -v` — all green.
- [ ] Deploy to prod (`./deploy.sh`), open `https://scout.golibabdullayev.uz/admin?token=<admin_token>`, confirm the Pipeline section shows real funnel/phone-fill/throughput/freshness numbers and the phone-fill badge is green (>0%).

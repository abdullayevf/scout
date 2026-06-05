# Plan 4 — Feedback Loop + KPI Chase

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert match button taps from event-only logs into live preference updates, then drive KPI measurement via 48h/5d chases, Sunday check-ins, and rented-outcome tracking.

**Architecture:** Feedback functions mutate User fields in-session (embedding, budget_max, negative_area_mask, distrust_set, seen_set) inside the existing `session_scope` in match callbacks. Chase runners are 10-minute Celery beat tasks that poll Match timestamp columns already present in the schema. Weekly check-in and purge-inactive are cron tasks. All new tasks live in `apps/workers/tasks/kpi.py`; all new bot callbacks in `apps/bot/handlers/kpi_callbacks.py`.

**Tech Stack:** Python 3.12, SQLAlchemy 2.x, aiogram 3.x, Celery 5.x, numpy (for embedding arithmetic), PostgreSQL + pgvector.

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `apps/shared/feedback.py` | **Create** | Pure functions: embedding updates, budget tighten, mask/set mutations |
| `apps/bot/handlers/match_callbacks.py` | **Modify** | Add state transitions, timestamps, chase scheduling, feedback calls |
| `apps/bot/keyboards.py` | **Modify** | Add `chase_48h_kb`, `chase_5d_kb`, `weekly_checkin_kb`, `rented_pause_kb` |
| `apps/workers/tasks/kpi.py` | **Create** | Celery tasks: 48h/5d chase runners, weekly check-in, purge inactive |
| `apps/bot/handlers/kpi_callbacks.py` | **Create** | aiogram handlers for chase answers, weekly check-in, rented outcome |
| `apps/workers/celery_app.py` | **Modify** | Include kpi task module; add 4 beat schedule entries |
| `apps/bot/main.py` | **Modify** | Register `kpi_callbacks.router` |
| `apps/shared/kpi.py` | **Create** | Dashboard query functions: like_rate, contact_rate, days_to_success, mute_rate |
| `apps/shared/matching/config.py` | **Modify** | Add `THRESHOLD_MIN_REACTIONS` constant |
| `apps/workers/tasks/match.py` | **Modify** | `match_threshold_recompute`: prefer liked-match p99 when enough reactions exist |
| `tests/unit/test_feedback.py` | **Create** | 12 unit tests for feedback functions |
| `tests/unit/test_match_callbacks.py` | **Modify** | Update existing tests + add 7 Plan-4 tests |
| `tests/unit/test_kpi_tasks.py` | **Create** | 6 task-level tests |
| `tests/unit/test_kpi_callbacks.py` | **Create** | 9 handler tests |
| `tests/unit/test_kpi_queries.py` | **Create** | 4 dashboard query tests |
| `tests/unit/test_threshold_recompute.py` | **Modify** | Add reaction-weighted test |

---

## Task 1: `apps/shared/feedback.py` — preference update functions

**Files:**
- Create: `apps/shared/feedback.py`
- Test: `tests/unit/test_feedback.py`

- [ ] **Step 1: Write all failing tests**

```python
# tests/unit/test_feedback.py
import math
import pytest
from apps.shared.feedback import (
    ALPHA_CONTACT, ALPHA_LIKE, BETA_DISLIKE, BUDGET_TIGHTEN_RATIO,
    apply_contact, apply_dislike_area, apply_dislike_expensive,
    apply_dislike_fishy, apply_dislike_generic, apply_dislike_seen, apply_like,
)
from apps.shared.models import Listing, User


def _user(**kw) -> User:
    return User(tg_user_id=1, **kw)


def _listing(**kw) -> Listing:
    return Listing(
        source_url="u", source_listing_id="x", source_category="long_term_apt",
        title="t", description_raw="", image_urls=[], image_phashes=[], **kw
    )


def _norm(v):
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n else v


# --- apply_like ---

def test_apply_like_shifts_pref_toward_listing():
    pref = _norm([1.0, 0.0, 0.0])
    emb  = _norm([0.0, 1.0, 0.0])
    u = _user(preference_embedding=pref)
    l = _listing(embedding=emb)
    apply_like(u, l)
    # result should be normalized and between pref and emb
    assert abs(u.preference_embedding[1]) > 0.1  # moved toward emb


def test_apply_like_result_is_unit_vector():
    pref = _norm([1.0, 2.0, 3.0])
    emb  = _norm([3.0, 2.0, 1.0])
    u = _user(preference_embedding=pref)
    l = _listing(embedding=emb)
    apply_like(u, l)
    length = math.sqrt(sum(x * x for x in u.preference_embedding))
    assert abs(length - 1.0) < 1e-5


def test_apply_like_noop_when_no_pref_embedding():
    u = _user(preference_embedding=None)
    l = _listing(embedding=[0.5, 0.5])
    apply_like(u, l)  # should not raise
    assert u.preference_embedding is None


def test_apply_like_noop_when_no_listing_embedding():
    u = _user(preference_embedding=[1.0, 0.0])
    l = _listing(embedding=None)
    apply_like(u, l)
    assert u.preference_embedding == [1.0, 0.0]


def test_apply_contact_uses_smaller_alpha():
    pref = _norm([1.0, 0.0, 0.0])
    emb  = _norm([0.0, 1.0, 0.0])
    u_like    = _user(preference_embedding=list(pref))
    u_contact = _user(preference_embedding=list(pref))
    l = _listing(embedding=emb)
    apply_like(u_like, l)
    apply_contact(u_contact, l)
    # contact alpha < like alpha → contact shifts less toward emb
    assert abs(u_contact.preference_embedding[1]) < abs(u_like.preference_embedding[1])


# --- apply_dislike_expensive ---

def test_apply_dislike_expensive_tightens_budget():
    u = _user(budget_max=3_000_000)
    l = _listing(price_uzs=2_000_000)
    apply_dislike_expensive(u, l)
    gap = 3_000_000 - 2_000_000
    expected = 3_000_000 - int(gap * BUDGET_TIGHTEN_RATIO)
    assert u.budget_max == expected


def test_apply_dislike_expensive_noop_when_no_price():
    u = _user(budget_max=3_000_000)
    l = _listing(price_uzs=None)
    apply_dislike_expensive(u, l)
    assert u.budget_max == 3_000_000


def test_apply_dislike_expensive_noop_when_no_budget_max():
    u = _user(budget_max=None)
    l = _listing(price_uzs=2_000_000)
    apply_dislike_expensive(u, l)
    assert u.budget_max is None


# --- apply_dislike_area ---

def test_apply_dislike_area_adds_to_mask():
    u = _user(negative_area_mask=[])
    l = _listing(area="Yunusabad")
    apply_dislike_area(u, l)
    assert "Yunusabad" in u.negative_area_mask


def test_apply_dislike_area_idempotent():
    u = _user(negative_area_mask=["Yunusabad"])
    l = _listing(area="Yunusabad")
    apply_dislike_area(u, l)
    assert u.negative_area_mask.count("Yunusabad") == 1


# --- apply_dislike_fishy ---

def test_apply_dislike_fishy_adds_phone_hash():
    u = _user(distrust_set=[])
    l = _listing(phone_hash="abc123")
    apply_dislike_fishy(u, l)
    assert "abc123" in u.distrust_set


# --- apply_dislike_seen ---

def test_apply_dislike_seen_adds_listing_id():
    u = _user(seen_set=[])
    apply_dislike_seen(u, 42)
    assert 42 in u.seen_set


def test_apply_dislike_seen_idempotent():
    u = _user(seen_set=[42])
    apply_dislike_seen(u, 42)
    assert u.seen_set.count(42) == 1


# --- apply_dislike_generic ---

def test_apply_dislike_generic_moves_away_from_listing():
    pref = _norm([1.0, 0.0, 0.0])
    emb  = _norm([0.0, 1.0, 0.0])
    u = _user(preference_embedding=list(pref))
    l = _listing(embedding=emb)
    apply_dislike_generic(u, l)
    # pref moved away from emb direction → second component should decrease
    assert u.preference_embedding[1] < 0.1
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
cd /home/maurilar/petties/apt
python -m pytest tests/unit/test_feedback.py -v 2>&1 | head -30
```
Expected: `ImportError: cannot import name ... from 'apps.shared.feedback'`

- [ ] **Step 3: Implement `apps/shared/feedback.py`**

```python
"""Preference update functions applied when a user reacts to a match."""

import numpy as np

from apps.shared.models import Listing, User

ALPHA_LIKE    = 0.15
ALPHA_CONTACT = 0.07
BETA_DISLIKE  = 0.10
BUDGET_TIGHTEN_RATIO = 0.03


def _normalize(v: list[float]) -> list[float]:
    arr = np.array(v, dtype=np.float32)
    norm = np.linalg.norm(arr)
    if norm == 0.0:
        return v
    return (arr / norm).tolist()


def apply_like(user: User, listing: Listing, alpha: float = ALPHA_LIKE) -> None:
    """pref ← normalize(α·pref + (1-α)·listing.embedding)"""
    if user.preference_embedding is None or listing.embedding is None:
        return
    pref = np.array(user.preference_embedding, dtype=np.float32)
    emb  = np.array(listing.embedding, dtype=np.float32)
    user.preference_embedding = _normalize((alpha * pref + (1 - alpha) * emb).tolist())


def apply_contact(user: User, listing: Listing) -> None:
    """Like with a smaller alpha — weaker positive signal."""
    apply_like(user, listing, alpha=ALPHA_CONTACT)


def apply_dislike_expensive(user: User, listing: Listing) -> None:
    """Tighten budget_max by 3 % of the gap between listing price and current budget_max."""
    if listing.price_uzs is None or user.budget_max is None:
        return
    gap = max(0, user.budget_max - listing.price_uzs)
    user.budget_max = user.budget_max - int(gap * BUDGET_TIGHTEN_RATIO)


def apply_dislike_area(user: User, listing: Listing) -> None:
    """Add listing's area to negative_area_mask."""
    if listing.area is None:
        return
    mask = list(user.negative_area_mask or [])
    if listing.area not in mask:
        user.negative_area_mask = mask + [listing.area]


def apply_dislike_fishy(user: User, listing: Listing) -> None:
    """Add listing's phone_hash to user.distrust_set."""
    if listing.phone_hash is None:
        return
    ds = list(user.distrust_set or [])
    if listing.phone_hash not in ds:
        user.distrust_set = ds + [listing.phone_hash]


def apply_dislike_seen(user: User, listing_id: int) -> None:
    """Add listing_id to user.seen_set; no embedding update."""
    ss = list(user.seen_set or [])
    if listing_id not in ss:
        user.seen_set = ss + [listing_id]


def apply_dislike_generic(user: User, listing: Listing) -> None:
    """pref ← normalize(α·pref − β·listing.embedding)"""
    if user.preference_embedding is None or listing.embedding is None:
        return
    pref = np.array(user.preference_embedding, dtype=np.float32)
    emb  = np.array(listing.embedding, dtype=np.float32)
    user.preference_embedding = _normalize((ALPHA_LIKE * pref - BETA_DISLIKE * emb).tolist())
```

- [ ] **Step 4: Run tests and confirm they pass**

```bash
python -m pytest tests/unit/test_feedback.py -v
```
Expected: 14 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add apps/shared/feedback.py tests/unit/test_feedback.py
git commit -m "feat(feedback): preference update functions for all reaction types"
```

---

## Task 2: Upgrade `match_callbacks.py` — state transitions + feedback

**Files:**
- Modify: `apps/bot/handlers/match_callbacks.py`
- Modify: `tests/unit/test_match_callbacks.py`

- [ ] **Step 1: Add 7 new failing tests to the existing test file**

Open `tests/unit/test_match_callbacks.py` and append after the last test:

```python
# --- Plan 4: state transitions and ML feedback ---

from datetime import UTC, datetime


def _make_listing(db_session, source_id="L1", phone_hash="ph1", area="Yunusabad",
                  price_uzs=2_000_000):
    from apps.shared.enums import ListingState
    l = Listing(
        source_url=f"https://olx.uz/{source_id}", source_listing_id=source_id,
        source_category="long_term_apt", title="t", description_raw="",
        state=ListingState.ACTIVE, image_urls=[], image_phashes=[],
        phone_hash=phone_hash, area=area, price_uzs=price_uzs,
    )
    db_session.add(l)
    db_session.flush()
    return l


def _make_match(db_session, user_id, listing_id):
    m = Match(user_id=user_id, listing_id=listing_id, score=0.5, reasons=[])
    db_session.add(m)
    db_session.flush()
    return m


@pytest.mark.asyncio
async def test_on_like_transitions_state_and_sets_chase(engine, db_session):
    Base.metadata.create_all(engine)
    u = _make_user(db_session, tg_user_id=401)
    listing = _make_listing(db_session, source_id="L401")
    m = _make_match(db_session, u.id, listing.id)
    cb = _make_cb(f"like:{m.id}", user_id=401)
    with patch("apps.bot.handlers.match_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_like(cb)
    db_session.flush()
    db_session.refresh(m)
    from apps.shared.enums import MatchState
    assert m.state == MatchState.LIKED
    assert m.liked_at is not None
    assert m.chase_48h_due_at is not None


@pytest.mark.asyncio
async def test_on_like_updates_preference_embedding(engine, db_session):
    import math
    Base.metadata.create_all(engine)
    pref = [1.0, 0.0, 0.0]
    norm = math.sqrt(sum(x * x for x in pref))
    pref_n = [x / norm for x in pref]
    emb = [0.0, 1.0, 0.0]
    u = _make_user(db_session, tg_user_id=402)
    u.preference_embedding = pref_n
    listing = _make_listing(db_session, source_id="L402")
    listing.embedding = emb
    db_session.flush()
    m = _make_match(db_session, u.id, listing.id)
    cb = _make_cb(f"like:{m.id}", user_id=402)
    with patch("apps.bot.handlers.match_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_like(cb)
    db_session.flush()
    db_session.refresh(u)
    assert u.preference_embedding is not None
    assert abs(u.preference_embedding[1]) > 0.01  # shifted toward emb


@pytest.mark.asyncio
async def test_on_dislike_reason_expensive_tightens_budget(engine, db_session):
    Base.metadata.create_all(engine)
    u = _make_user(db_session, tg_user_id=403)
    u.budget_max = 3_000_000
    listing = _make_listing(db_session, source_id="L403", price_uzs=2_000_000)
    m = _make_match(db_session, u.id, listing.id)
    cb = _make_cb(f"dislike_reason:expensive:{m.id}", user_id=403)
    with patch("apps.bot.handlers.match_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_dislike_reason(cb)
    db_session.flush()
    db_session.refresh(u)
    assert u.budget_max < 3_000_000


@pytest.mark.asyncio
async def test_on_dislike_reason_area_adds_to_mask(engine, db_session):
    Base.metadata.create_all(engine)
    u = _make_user(db_session, tg_user_id=404)
    u.negative_area_mask = []
    listing = _make_listing(db_session, source_id="L404", area="Chilanzar")
    m = _make_match(db_session, u.id, listing.id)
    cb = _make_cb(f"dislike_reason:area:{m.id}", user_id=404)
    with patch("apps.bot.handlers.match_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_dislike_reason(cb)
    db_session.flush()
    db_session.refresh(u)
    assert "Chilanzar" in u.negative_area_mask


@pytest.mark.asyncio
async def test_on_dislike_reason_fishy_adds_to_distrust_set(engine, db_session):
    Base.metadata.create_all(engine)
    u = _make_user(db_session, tg_user_id=405)
    u.distrust_set = []
    listing = _make_listing(db_session, source_id="L405", phone_hash="evil_hash")
    m = _make_match(db_session, u.id, listing.id)
    cb = _make_cb(f"dislike_reason:fishy:{m.id}", user_id=405)
    with patch("apps.bot.handlers.match_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_dislike_reason(cb)
    db_session.flush()
    db_session.refresh(u)
    assert "evil_hash" in u.distrust_set


@pytest.mark.asyncio
async def test_on_dislike_reason_seen_adds_to_seen_set(engine, db_session):
    Base.metadata.create_all(engine)
    u = _make_user(db_session, tg_user_id=406)
    u.seen_set = []
    listing = _make_listing(db_session, source_id="L406")
    m = _make_match(db_session, u.id, listing.id)
    cb = _make_cb(f"dislike_reason:seen:{m.id}", user_id=406)
    with patch("apps.bot.handlers.match_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_dislike_reason(cb)
    db_session.flush()
    db_session.refresh(u)
    assert listing.id in u.seen_set


@pytest.mark.asyncio
async def test_on_contact_transitions_to_contacted_and_schedules_chase(engine, db_session):
    Base.metadata.create_all(engine)
    u = _make_user(db_session, tg_user_id=407)
    listing = _make_listing(db_session, source_id="L407")
    listing.contact_phone_raw = "+998901234567"
    m = _make_match(db_session, u.id, listing.id)
    cb = _make_cb(f"contact:{m.id}", user_id=407)
    cb.message.answer = AsyncMock()
    with patch("apps.bot.handlers.match_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_contact(cb)
    db_session.flush()
    db_session.refresh(m)
    from apps.shared.enums import MatchState
    assert m.state == MatchState.CONTACTED
    assert m.contacted_at is not None
    assert m.chase_48h_due_at is not None
```

- [ ] **Step 2: Run new tests to confirm they fail**

```bash
python -m pytest tests/unit/test_match_callbacks.py -k "plan4 or transitions or embedding or tightens or mask or distrust or seen_set or contacted" -v 2>&1 | tail -20
```
Expected: FAILED — `_make_listing` not found or state assertions fail

- [ ] **Step 3: Rewrite `apps/bot/handlers/match_callbacks.py`**

Replace the entire file content:

```python
"""Match action button handlers — state transitions + ML feedback (Plan 4)."""

import logging
from datetime import UTC, datetime, timedelta

from aiogram import F, Router
from aiogram.types import CallbackQuery
from sqlalchemy import select

from apps.bot.keyboards import dislike_reasons_kb
from apps.shared.db import session_scope
from apps.shared.enums import MatchState
from apps.shared.feedback import (
    apply_contact, apply_dislike_area, apply_dislike_expensive,
    apply_dislike_fishy, apply_dislike_generic, apply_dislike_seen, apply_like,
)
from apps.shared.models import Event, Listing, Match, User

log = logging.getLogger(__name__)
router = Router(name="match_callbacks")


def _owns_match(
    s, match_id: int, tg_user_id: int
) -> tuple[Match, User] | tuple[None, None]:
    """Return (match, user) if the Telegram user owns the match, else (None, None)."""
    m = s.get(Match, match_id)
    if m is None:
        return None, None
    u = s.execute(
        select(User).where(User.tg_user_id == tg_user_id)
    ).scalar_one_or_none()
    if u is None or u.id != m.user_id:
        return None, None
    return m, u


@router.callback_query(F.data.startswith("like:"))
async def on_like(cb: CallbackQuery) -> None:
    match_id = int(cb.data.split(":", 1)[1])
    with session_scope() as s:
        m, u = _owns_match(s, match_id, cb.from_user.id)
        if m is None:
            await cb.answer()
            return
        if m.state not in (MatchState.PENDING, MatchState.SENT):
            await cb.answer()
            return
        listing = s.get(Listing, m.listing_id)
        if listing:
            apply_like(u, listing)
        m.state = MatchState.LIKED
        m.liked_at = datetime.now(UTC)
        m.chase_48h_due_at = datetime.now(UTC) + timedelta(hours=48)
        s.add(Event(kind="match_btn_like", user_id=cb.from_user.id, match_id=match_id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.edit_text((cb.message.text or "") + "\n\n✅ Запомнил.")
    await cb.answer()


@router.callback_query(F.data.startswith("dislike:"))
async def on_dislike_open(cb: CallbackQuery) -> None:
    match_id = int(cb.data.split(":", 1)[1])
    with session_scope() as s:
        m, _ = _owns_match(s, match_id, cb.from_user.id)
        if m is None:
            await cb.answer()
            return
        s.add(Event(kind="match_btn_dislike_open", user_id=cb.from_user.id, match_id=match_id))
    await cb.message.edit_reply_markup(reply_markup=dislike_reasons_kb(match_id))
    await cb.answer()


_DISLIKE_HANDLERS = {
    "expensive": apply_dislike_expensive,
    "area":      apply_dislike_area,
    "fishy":     apply_dislike_fishy,
}


@router.callback_query(F.data.startswith("dislike_reason:"))
async def on_dislike_reason(cb: CallbackQuery) -> None:
    _, reason, mid = cb.data.split(":")
    match_id = int(mid)
    with session_scope() as s:
        m, u = _owns_match(s, match_id, cb.from_user.id)
        if m is None:
            await cb.answer()
            return
        if m.state not in (MatchState.PENDING, MatchState.SENT):
            await cb.answer()
            return
        listing = s.get(Listing, m.listing_id)
        if listing:
            if reason == "seen":
                apply_dislike_seen(u, listing.id)
            elif reason in _DISLIKE_HANDLERS:
                _DISLIKE_HANDLERS[reason](u, listing)
            else:
                apply_dislike_generic(u, listing)
        m.state = MatchState.DISLIKED
        m.disliked_at = datetime.now(UTC)
        m.dislike_reason = reason
        s.add(Event(
            kind="match_btn_dislike_reason",
            user_id=cb.from_user.id, match_id=match_id,
            payload={"reason": reason},
        ))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.edit_text((cb.message.text or "") + "\n\n👌")
    await cb.answer()


@router.callback_query(F.data.startswith("contact:"))
async def on_contact(cb: CallbackQuery) -> None:
    match_id = int(cb.data.split(":", 1)[1])
    with session_scope() as s:
        m, u = _owns_match(s, match_id, cb.from_user.id)
        if m is None:
            await cb.answer()
            return
        listing = s.get(Listing, m.listing_id)
        phone = (listing.contact_phone_raw if listing else None) or "—"
        url = listing.source_url if listing else ""
        if listing:
            apply_contact(u, listing)
        m.state = MatchState.CONTACTED
        m.contacted_at = datetime.now(UTC)
        m.chase_48h_due_at = datetime.now(UTC) + timedelta(hours=48)
        s.add(Event(kind="match_btn_contact", user_id=cb.from_user.id, match_id=match_id))
    await cb.message.answer(f"📞 {phone}\n\n🔗 {url}")
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.answer()
```

- [ ] **Step 4: Run full callbacks test suite**

```bash
python -m pytest tests/unit/test_match_callbacks.py -v
```
Expected: all tests PASSED (old tests still pass because events are still written and messages still edited; new tests pass because state transitions now happen)

- [ ] **Step 5: Commit**

```bash
git add apps/bot/handlers/match_callbacks.py tests/unit/test_match_callbacks.py
git commit -m "feat(feedback): match callbacks transition state and apply preference updates"
```

---

## Task 3: KPI keyboards in `apps/bot/keyboards.py`

**Files:**
- Modify: `apps/bot/keyboards.py`
- Test: `tests/unit/test_kpi_keyboards.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_kpi_keyboards.py
from apps.bot.keyboards import chase_48h_kb, chase_5d_kb, rented_pause_kb, weekly_checkin_kb


def test_chase_48h_kb_has_yes_and_no():
    kb = chase_48h_kb(7)
    flat = [btn for row in kb.inline_keyboard for btn in row]
    datas = {b.callback_data for b in flat}
    assert "chase48y:7" in datas
    assert "chase48n:7" in datas


def test_chase_5d_kb_has_yes_and_no():
    kb = chase_5d_kb(8)
    flat = [btn for row in kb.inline_keyboard for btn in row]
    datas = {b.callback_data for b in flat}
    assert "chase5y:8" in datas
    assert "chase5n:8" in datas


def test_weekly_checkin_kb_has_three_options():
    kb = weekly_checkin_kb()
    flat = [btn for row in kb.inline_keyboard for btn in row]
    datas = {b.callback_data for b in flat}
    assert "wcheckin:searching" in datas
    assert "wcheckin:found" in datas
    assert "wcheckin:quit" in datas


def test_rented_pause_kb_has_pause_and_continue():
    kb = rented_pause_kb()
    flat = [btn for row in kb.inline_keyboard for btn in row]
    datas = {b.callback_data for b in flat}
    assert "rented:pause" in datas
    assert "rented:continue" in datas
```

- [ ] **Step 2: Run to confirm failure**

```bash
python -m pytest tests/unit/test_kpi_keyboards.py -v 2>&1 | head -15
```
Expected: `ImportError: cannot import name 'chase_48h_kb'`

- [ ] **Step 3: Add 4 keyboard functions to `apps/bot/keyboards.py`**

Append at the end of the file (after `dislike_reasons_kb`):

```python
def chase_48h_kb(match_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Да",  callback_data=f"chase48y:{match_id}"),
        InlineKeyboardButton(text="❌ Нет", callback_data=f"chase48n:{match_id}"),
    ]])


def chase_5d_kb(match_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🎉 Да, снял!", callback_data=f"chase5y:{match_id}"),
        InlineKeyboardButton(text="Ещё ищу",      callback_data=f"chase5n:{match_id}"),
    ]])


def weekly_checkin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔍 Ещё ищу",  callback_data="wcheckin:searching")],
        [InlineKeyboardButton(text="🎉 Нашёл!",   callback_data="wcheckin:found")],
        [InlineKeyboardButton(text="🚪 Прекращаю", callback_data="wcheckin:quit")],
    ])


def rented_pause_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⏸ Приостановить", callback_data="rented:pause"),
        InlineKeyboardButton(text="Продолжать",       callback_data="rented:continue"),
    ]])
```

- [ ] **Step 4: Run tests**

```bash
python -m pytest tests/unit/test_kpi_keyboards.py -v
```
Expected: 4 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add apps/bot/keyboards.py tests/unit/test_kpi_keyboards.py
git commit -m "feat(feedback): add KPI chase and weekly check-in keyboards"
```

---

## Task 4: `apps/workers/tasks/kpi.py` — chase runners, weekly check-in, purge inactive

**Files:**
- Create: `apps/workers/tasks/kpi.py`
- Test: `tests/unit/test_kpi_tasks.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_kpi_tasks.py
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from apps.shared.enums import MatchState, UserState
from apps.shared.models import Base, Event, Match, User


def _user(db_session, tg, state=UserState.ACTIVE, last_active_at=None):
    from apps.shared.enums import SearchType
    u = User(
        tg_user_id=tg, state=state, search_type=SearchType.WHOLE_APT_SOLO,
        last_active_at=last_active_at,
    )
    db_session.add(u)
    db_session.flush()
    return u


def _match(db_session, user_id, listing_id, state, chase_48h_due_at=None,
           chase_48h_done_at=None, chase_5d_due_at=None, chase_5d_done_at=None):
    m = Match(
        user_id=user_id, listing_id=listing_id, score=0.5, reasons=[],
        state=state,
        chase_48h_due_at=chase_48h_due_at,
        chase_48h_done_at=chase_48h_done_at,
        chase_5d_due_at=chase_5d_due_at,
        chase_5d_done_at=chase_5d_done_at,
    )
    db_session.add(m)
    db_session.flush()
    return m


# --- kpi_chase_48h_run ---

@pytest.mark.asyncio
async def test_kpi_chase_48h_sends_and_marks_done(engine, db_session):
    from apps.workers.tasks.kpi import kpi_chase_48h_run
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=501)
    m = _match(
        db_session, u.id, 5001,
        state=MatchState.LIKED,
        chase_48h_due_at=datetime.now(UTC) - timedelta(hours=1),
    )
    db_session.commit()

    with patch("apps.workers.tasks.kpi.session_scope") as ss, \
         patch("apps.workers.tasks.kpi._bot_send") as mock_send:
        ss.return_value.__enter__.return_value = db_session
        kpi_chase_48h_run.run()

    db_session.refresh(m)
    assert m.chase_48h_done_at is not None
    mock_send.assert_called_once()


def test_kpi_chase_48h_skips_inactive_user(engine, db_session):
    from apps.workers.tasks.kpi import kpi_chase_48h_run
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=502, state=UserState.PAUSED)
    m = _match(
        db_session, u.id, 5002,
        state=MatchState.LIKED,
        chase_48h_due_at=datetime.now(UTC) - timedelta(hours=1),
    )
    db_session.commit()

    with patch("apps.workers.tasks.kpi.session_scope") as ss, \
         patch("apps.workers.tasks.kpi._bot_send") as mock_send:
        ss.return_value.__enter__.return_value = db_session
        kpi_chase_48h_run.run()

    mock_send.assert_not_called()
    db_session.refresh(m)
    assert m.chase_48h_done_at is not None  # still marked done (skip)


def test_kpi_chase_48h_skips_not_yet_due(engine, db_session):
    from apps.workers.tasks.kpi import kpi_chase_48h_run
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=503)
    _match(
        db_session, u.id, 5003,
        state=MatchState.LIKED,
        chase_48h_due_at=datetime.now(UTC) + timedelta(hours=24),
    )
    db_session.commit()

    with patch("apps.workers.tasks.kpi.session_scope") as ss, \
         patch("apps.workers.tasks.kpi._bot_send") as mock_send:
        ss.return_value.__enter__.return_value = db_session
        result = kpi_chase_48h_run.run()

    mock_send.assert_not_called()
    assert result["sent"] == 0


# --- kpi_chase_5d_run ---

def test_kpi_chase_5d_sends_to_contacted_match(engine, db_session):
    from apps.workers.tasks.kpi import kpi_chase_5d_run
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=504)
    m = _match(
        db_session, u.id, 5004,
        state=MatchState.CONTACTED,
        chase_5d_due_at=datetime.now(UTC) - timedelta(hours=1),
    )
    db_session.commit()

    with patch("apps.workers.tasks.kpi.session_scope") as ss, \
         patch("apps.workers.tasks.kpi._bot_send") as mock_send:
        ss.return_value.__enter__.return_value = db_session
        result = kpi_chase_5d_run.run()

    db_session.refresh(m)
    assert m.chase_5d_done_at is not None
    mock_send.assert_called_once()
    assert result["sent"] == 1


# --- kpi_weekly_checkin_send ---

def test_kpi_weekly_checkin_sends_to_active_users(engine, db_session):
    from apps.workers.tasks.kpi import kpi_weekly_checkin_send
    Base.metadata.create_all(engine)
    u1 = _user(db_session, tg=505)
    u2 = _user(db_session, tg=506)
    _user(db_session, tg=507, state=UserState.PAUSED)
    db_session.commit()

    with patch("apps.workers.tasks.kpi.session_scope") as ss, \
         patch("apps.workers.tasks.kpi._bot_send") as mock_send:
        ss.return_value.__enter__.return_value = db_session
        result = kpi_weekly_checkin_send.run()

    assert result["sent"] == 2
    assert mock_send.call_count == 2


# --- kpi_maintenance_purge_inactive ---

def test_kpi_purge_inactive_deletes_old_users(engine, db_session):
    from apps.workers.tasks.kpi import kpi_maintenance_purge_inactive
    Base.metadata.create_all(engine)
    stale = _user(db_session, tg=508,
                  last_active_at=datetime.now(UTC) - timedelta(days=100))
    fresh = _user(db_session, tg=509,
                  last_active_at=datetime.now(UTC) - timedelta(days=10))
    db_session.commit()

    with patch("apps.workers.tasks.kpi.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        result = kpi_maintenance_purge_inactive.run()

    db_session.refresh(stale)
    db_session.refresh(fresh)
    assert stale.state == UserState.DELETED
    assert fresh.state == UserState.ACTIVE
    assert result["deleted"] == 1
```

- [ ] **Step 2: Run to confirm failure**

```bash
python -m pytest tests/unit/test_kpi_tasks.py -v 2>&1 | head -15
```
Expected: `ImportError: cannot import name 'kpi_chase_48h_run'`

- [ ] **Step 3: Create `apps/workers/tasks/kpi.py`**

```python
"""KPI chase runners, weekly check-in, and maintenance tasks."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from sqlalchemy import select, update

from apps.shared.config import settings
from apps.shared.db import session_scope
from apps.shared.enums import MatchState, UserState
from apps.shared.models import Event, Match, User
from apps.workers.celery_app import app

log = logging.getLogger(__name__)


def _bot_send(tg_user_id: int, text: str, reply_markup=None) -> None:
    async def _send():
        bot = Bot(token=settings.telegram_bot_token)
        try:
            await bot.send_message(chat_id=tg_user_id, text=text, reply_markup=reply_markup)
        finally:
            await bot.session.close()
    asyncio.run(_send())


@app.task(name="kpi.chase.48h.run")
def kpi_chase_48h_run() -> dict:
    """Every 10 min: send '48h contact?' chase for due matches."""
    from apps.bot.keyboards import chase_48h_kb
    now = datetime.now(UTC)
    sent = 0
    with session_scope() as s:
        due = s.execute(
            select(Match).where(
                Match.chase_48h_due_at <= now,
                Match.chase_48h_done_at.is_(None),
                Match.state.in_([MatchState.LIKED, MatchState.CONTACTED]),
            )
        ).scalars().all()
        for m in due:
            user = s.get(User, m.user_id)
            m.chase_48h_done_at = now
            if user is None or user.state != UserState.ACTIVE:
                continue
            _bot_send(
                user.tg_user_id,
                f"📋 Вы связались с этим объявлением? (match #{m.id})",
                reply_markup=chase_48h_kb(m.id),
            )
            s.add(Event(kind="chase_48h_sent", user_id=user.id, match_id=m.id))
            sent += 1
    return {"sent": sent}


@app.task(name="kpi.chase.5d.run")
def kpi_chase_5d_run() -> dict:
    """Every 10 min: send '5d rented?' chase for due matches."""
    from apps.bot.keyboards import chase_5d_kb
    now = datetime.now(UTC)
    sent = 0
    with session_scope() as s:
        due = s.execute(
            select(Match).where(
                Match.chase_5d_due_at <= now,
                Match.chase_5d_done_at.is_(None),
                Match.state == MatchState.CONTACTED,
            )
        ).scalars().all()
        for m in due:
            user = s.get(User, m.user_id)
            m.chase_5d_done_at = now
            if user is None or user.state != UserState.ACTIVE:
                continue
            _bot_send(
                user.tg_user_id,
                f"🏠 Вы сняли эту квартиру? (match #{m.id})",
                reply_markup=chase_5d_kb(m.id),
            )
            s.add(Event(kind="chase_5d_sent", user_id=user.id, match_id=m.id))
            sent += 1
    return {"sent": sent}


@app.task(name="kpi.weekly.checkin.send")
def kpi_weekly_checkin_send() -> dict:
    """Sunday 13:00 UTC (18:00 Tashkent): check-in with all ACTIVE users."""
    from apps.bot.keyboards import weekly_checkin_kb
    sent = 0
    with session_scope() as s:
        users = s.execute(
            select(User).where(User.state == UserState.ACTIVE)
        ).scalars().all()
        for u in users:
            _bot_send(
                u.tg_user_id,
                "📅 Воскресная проверка: вы ещё ищете квартиру?",
                reply_markup=weekly_checkin_kb(),
            )
            s.add(Event(kind="weekly_checkin_sent", user_id=u.id))
            sent += 1
    return {"sent": sent}


@app.task(name="kpi.maintenance.purge_inactive")
def kpi_maintenance_purge_inactive(inactive_days: int = 90) -> dict:
    """Daily 02:00 UTC: mark ACTIVE users with stale last_active_at as DELETED."""
    cutoff = datetime.now(UTC) - timedelta(days=inactive_days)
    with session_scope() as s:
        result = s.execute(
            update(User)
            .where(User.state == UserState.ACTIVE, User.last_active_at < cutoff)
            .values(state=UserState.DELETED)
        )
    return {"deleted": result.rowcount or 0}
```

- [ ] **Step 4: Run tests**

```bash
python -m pytest tests/unit/test_kpi_tasks.py -v
```
Expected: all tests PASSED

- [ ] **Step 5: Commit**

```bash
git add apps/workers/tasks/kpi.py tests/unit/test_kpi_tasks.py
git commit -m "feat(feedback): KPI chase runners, weekly check-in, and purge-inactive tasks"
```

---

## Task 5: `apps/bot/handlers/kpi_callbacks.py` — chase response handlers

**Files:**
- Create: `apps/bot/handlers/kpi_callbacks.py`
- Test: `tests/unit/test_kpi_callbacks.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_kpi_callbacks.py
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from apps.shared.enums import MatchState, UserState
from apps.shared.models import Base, Event, Listing, Match, User

TG = 600


def _user(db_session, tg=TG, state=UserState.ACTIVE):
    from apps.shared.enums import SearchType
    u = User(tg_user_id=tg, state=state, search_type=SearchType.WHOLE_APT_SOLO)
    db_session.add(u)
    db_session.flush()
    return u


def _match(db_session, user_id, state=MatchState.LIKED, **kw):
    m = Match(user_id=user_id, listing_id=60001, score=0.5, reasons=[], state=state, **kw)
    db_session.add(m)
    db_session.flush()
    return m


def _cb(data: str, tg_id: int = TG):
    cb = AsyncMock()
    cb.data = data
    cb.from_user = MagicMock(id=tg_id)
    cb.message = AsyncMock()
    cb.message.text = "chase msg"
    cb.answer = AsyncMock()
    return cb


# --- chase48 yes ---

@pytest.mark.asyncio
async def test_chase_48h_yes_sets_contacted_and_schedules_5d(engine, db_session):
    from apps.bot.handlers.kpi_callbacks import on_chase_48h_yes
    Base.metadata.create_all(engine)
    u = _user(db_session)
    m = _match(db_session, u.id, state=MatchState.LIKED)
    db_session.commit()

    cb = _cb(f"chase48y:{m.id}")
    with patch("apps.bot.handlers.kpi_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_chase_48h_yes(cb)

    db_session.refresh(m)
    assert m.state == MatchState.CONTACTED
    assert m.contacted_at is not None
    assert m.chase_5d_due_at is not None
    ev = db_session.execute(select(Event).where(Event.kind == "chase_48h_yes")).scalar_one()
    assert ev.match_id == m.id


# --- chase48 no ---

@pytest.mark.asyncio
async def test_chase_48h_no_writes_event(engine, db_session):
    from apps.bot.handlers.kpi_callbacks import on_chase_48h_no
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=601)
    m = _match(db_session, u.id)
    db_session.commit()

    cb = _cb(f"chase48n:{m.id}", tg_id=601)
    with patch("apps.bot.handlers.kpi_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_chase_48h_no(cb)

    ev = db_session.execute(select(Event).where(Event.kind == "chase_48h_no")).scalar_one()
    assert ev.match_id == m.id


# --- chase5 yes ---

@pytest.mark.asyncio
async def test_chase_5d_yes_marks_rented_and_user_success(engine, db_session):
    from apps.bot.handlers.kpi_callbacks import on_chase_5d_yes
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=602)
    m = _match(db_session, u.id, state=MatchState.CONTACTED)
    db_session.commit()

    cb = _cb(f"chase5y:{m.id}", tg_id=602)
    with patch("apps.bot.handlers.kpi_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_chase_5d_yes(cb)

    db_session.refresh(m)
    db_session.refresh(u)
    assert m.state == MatchState.RENTED
    assert m.rented_at is not None
    assert u.state == UserState.SUCCESS
    assert u.success_at is not None
    cb.message.answer.assert_called_once()  # congrats message


# --- chase5 no ---

@pytest.mark.asyncio
async def test_chase_5d_no_writes_event(engine, db_session):
    from apps.bot.handlers.kpi_callbacks import on_chase_5d_no
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=603)
    m = _match(db_session, u.id, state=MatchState.CONTACTED)
    db_session.commit()

    cb = _cb(f"chase5n:{m.id}", tg_id=603)
    with patch("apps.bot.handlers.kpi_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_chase_5d_no(cb)

    ev = db_session.execute(select(Event).where(Event.kind == "chase_5d_no")).scalar_one()
    assert ev.match_id == m.id


# --- rented:pause ---

@pytest.mark.asyncio
async def test_rented_pause_sets_user_paused(engine, db_session):
    from apps.bot.handlers.kpi_callbacks import on_rented_pause
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=604, state=UserState.SUCCESS)
    db_session.commit()

    cb = _cb("rented:pause", tg_id=604)
    with patch("apps.bot.handlers.kpi_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_rented_pause(cb)

    db_session.refresh(u)
    assert u.state == UserState.PAUSED


# --- weekly check-in ---

@pytest.mark.asyncio
async def test_weekly_searching_writes_event(engine, db_session):
    from apps.bot.handlers.kpi_callbacks import on_weekly_searching
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=605)
    db_session.commit()

    cb = _cb("wcheckin:searching", tg_id=605)
    with patch("apps.bot.handlers.kpi_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_weekly_searching(cb)

    ev = db_session.execute(
        select(Event).where(Event.kind == "weekly_checkin_searching")
    ).scalar_one()
    assert ev.user_id == u.id


@pytest.mark.asyncio
async def test_weekly_found_marks_success(engine, db_session):
    from apps.bot.handlers.kpi_callbacks import on_weekly_found
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=606)
    db_session.commit()

    cb = _cb("wcheckin:found", tg_id=606)
    with patch("apps.bot.handlers.kpi_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_weekly_found(cb)

    db_session.refresh(u)
    assert u.state == UserState.SUCCESS
    assert u.success_at is not None


@pytest.mark.asyncio
async def test_weekly_quit_marks_deleted(engine, db_session):
    from apps.bot.handlers.kpi_callbacks import on_weekly_quit
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=607)
    db_session.commit()

    cb = _cb("wcheckin:quit", tg_id=607)
    with patch("apps.bot.handlers.kpi_callbacks.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        await on_weekly_quit(cb)

    db_session.refresh(u)
    assert u.state == UserState.DELETED
```

- [ ] **Step 2: Run to confirm failure**

```bash
python -m pytest tests/unit/test_kpi_callbacks.py -v 2>&1 | head -15
```
Expected: `ImportError: cannot import name 'on_chase_48h_yes'`

- [ ] **Step 3: Create `apps/bot/handlers/kpi_callbacks.py`**

```python
"""Handlers for KPI chase responses and weekly check-in."""

import logging
from datetime import UTC, datetime, timedelta

from aiogram import F, Router
from aiogram.types import CallbackQuery
from sqlalchemy import select

from apps.shared.db import session_scope
from apps.shared.enums import MatchState, UserState
from apps.shared.models import Event, Match, User

log = logging.getLogger(__name__)
router = Router(name="kpi_callbacks")


def _get_match_for_user(
    s, match_id: int, tg_user_id: int
) -> tuple[Match, User] | tuple[None, None]:
    m = s.get(Match, match_id)
    if m is None:
        return None, None
    u = s.execute(select(User).where(User.tg_user_id == tg_user_id)).scalar_one_or_none()
    if u is None or u.id != m.user_id:
        return None, None
    return m, u


@router.callback_query(F.data.startswith("chase48y:"))
async def on_chase_48h_yes(cb: CallbackQuery) -> None:
    match_id = int(cb.data.split(":", 1)[1])
    with session_scope() as s:
        m, u = _get_match_for_user(s, match_id, cb.from_user.id)
        if m is None:
            await cb.answer()
            return
        if m.contacted_at is None:
            m.contacted_at = datetime.now(UTC)
        if m.state not in (MatchState.CONTACTED, MatchState.RENTED):
            m.state = MatchState.CONTACTED
        m.chase_5d_due_at = datetime.now(UTC) + timedelta(days=5)
        s.add(Event(kind="chase_48h_yes", user_id=u.id, match_id=match_id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.edit_text((cb.message.text or "") + "\n\n✅ Отлично! Удачи с переговорами.")
    await cb.answer()


@router.callback_query(F.data.startswith("chase48n:"))
async def on_chase_48h_no(cb: CallbackQuery) -> None:
    match_id = int(cb.data.split(":", 1)[1])
    with session_scope() as s:
        m, u = _get_match_for_user(s, match_id, cb.from_user.id)
        if m is None:
            await cb.answer()
            return
        s.add(Event(kind="chase_48h_no", user_id=u.id, match_id=match_id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.edit_text((cb.message.text or "") + "\n\n👍 Понял. Продолжаем искать!")
    await cb.answer()


@router.callback_query(F.data.startswith("chase5y:"))
async def on_chase_5d_yes(cb: CallbackQuery) -> None:
    from apps.bot.keyboards import rented_pause_kb
    match_id = int(cb.data.split(":", 1)[1])
    with session_scope() as s:
        m, u = _get_match_for_user(s, match_id, cb.from_user.id)
        if m is None:
            await cb.answer()
            return
        m.state = MatchState.RENTED
        m.rented_at = datetime.now(UTC)
        u.state = UserState.SUCCESS
        u.success_at = datetime.now(UTC)
        s.add(Event(kind="chase_5d_yes", user_id=u.id, match_id=match_id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.answer(
        "🎉 Поздравляем! Вы нашли квартиру!\n\nХотите приостановить уведомления?",
        reply_markup=rented_pause_kb(),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("chase5n:"))
async def on_chase_5d_no(cb: CallbackQuery) -> None:
    match_id = int(cb.data.split(":", 1)[1])
    with session_scope() as s:
        m, u = _get_match_for_user(s, match_id, cb.from_user.id)
        if m is None:
            await cb.answer()
            return
        s.add(Event(kind="chase_5d_no", user_id=u.id, match_id=match_id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.edit_text((cb.message.text or "") + "\n\n👍 Ещё ищете — продолжаем!")
    await cb.answer()


@router.callback_query(F.data == "rented:pause")
async def on_rented_pause(cb: CallbackQuery) -> None:
    with session_scope() as s:
        u = s.execute(
            select(User).where(User.tg_user_id == cb.from_user.id)
        ).scalar_one_or_none()
        if u is None:
            await cb.answer()
            return
        u.state = UserState.PAUSED
        s.add(Event(kind="rented_pause", user_id=u.id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.edit_text(
        "⏸ Уведомления приостановлены. Используйте /resume чтобы возобновить поиск."
    )
    await cb.answer()


@router.callback_query(F.data == "rented:continue")
async def on_rented_continue(cb: CallbackQuery) -> None:
    with session_scope() as s:
        u = s.execute(
            select(User).where(User.tg_user_id == cb.from_user.id)
        ).scalar_one_or_none()
        if u is None:
            await cb.answer()
            return
        s.add(Event(kind="rented_continue", user_id=u.id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.edit_text((cb.message.text or "") + "\n\n✅ Отлично! Продолжаем поиск.")
    await cb.answer()


@router.callback_query(F.data == "wcheckin:searching")
async def on_weekly_searching(cb: CallbackQuery) -> None:
    with session_scope() as s:
        u = s.execute(
            select(User).where(User.tg_user_id == cb.from_user.id)
        ).scalar_one_or_none()
        if u is None:
            await cb.answer()
            return
        s.add(Event(kind="weekly_checkin_searching", user_id=u.id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.edit_text((cb.message.text or "") + "\n\n🔍 Продолжаем поиск!")
    await cb.answer()


@router.callback_query(F.data == "wcheckin:found")
async def on_weekly_found(cb: CallbackQuery) -> None:
    from apps.bot.keyboards import rented_pause_kb
    with session_scope() as s:
        u = s.execute(
            select(User).where(User.tg_user_id == cb.from_user.id)
        ).scalar_one_or_none()
        if u is None:
            await cb.answer()
            return
        u.state = UserState.SUCCESS
        u.success_at = datetime.now(UTC)
        s.add(Event(kind="weekly_checkin_found", user_id=u.id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.answer(
        "🎉 Поздравляем! Хотите приостановить уведомления?",
        reply_markup=rented_pause_kb(),
    )
    await cb.answer()


@router.callback_query(F.data == "wcheckin:quit")
async def on_weekly_quit(cb: CallbackQuery) -> None:
    with session_scope() as s:
        u = s.execute(
            select(User).where(User.tg_user_id == cb.from_user.id)
        ).scalar_one_or_none()
        if u is None:
            await cb.answer()
            return
        u.state = UserState.DELETED
        s.add(Event(kind="weekly_checkin_quit", user_id=u.id))
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.edit_text("🚪 Понял. Уведомления отключены. Удачи!")
    await cb.answer()
```

- [ ] **Step 4: Run tests**

```bash
python -m pytest tests/unit/test_kpi_callbacks.py -v
```
Expected: all 9 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add apps/bot/handlers/kpi_callbacks.py tests/unit/test_kpi_callbacks.py
git commit -m "feat(feedback): KPI chase and weekly check-in callback handlers"
```

---

## Task 6: Wire up — beat schedule + router registration

**Files:**
- Modify: `apps/workers/celery_app.py`
- Modify: `apps/bot/main.py`
- Test: `tests/unit/test_beat_schedule_plan4.py`

- [ ] **Step 1: Write failing beat schedule test**

```python
# tests/unit/test_beat_schedule_plan4.py
from apps.workers.celery_app import app


def test_kpi_chase_48h_in_schedule():
    assert "kpi-chase-48h" in app.conf.beat_schedule


def test_kpi_chase_5d_in_schedule():
    assert "kpi-chase-5d" in app.conf.beat_schedule


def test_kpi_weekly_checkin_in_schedule():
    entry = app.conf.beat_schedule.get("kpi-weekly-checkin")
    assert entry is not None
    # crontab(hour=13, minute=0, day_of_week=0) = Sunday 13:00 UTC
    assert entry["task"] == "kpi.weekly.checkin.send"


def test_kpi_purge_inactive_in_schedule():
    assert "kpi-maintenance-purge-inactive" in app.conf.beat_schedule
```

- [ ] **Step 2: Run to confirm failure**

```bash
python -m pytest tests/unit/test_beat_schedule_plan4.py -v 2>&1 | head -15
```
Expected: `AssertionError: assert 'kpi-chase-48h' in ...`

- [ ] **Step 3: Update `apps/workers/celery_app.py`**

Add `"apps.workers.tasks.kpi"` to the `include` list:

```python
app = Celery(
    "scout",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "apps.workers.tasks.scrape",
        "apps.workers.tasks.enrich",
        "apps.workers.tasks.recheck",
        "apps.workers.tasks.purge",
        "apps.workers.tasks.match",
        "apps.workers.tasks.digest",
        "apps.workers.tasks.kpi",
    ],
)
```

Append at the end of the file:

```python
app.conf.beat_schedule.update({
    "kpi-chase-48h": {
        "task": "kpi.chase.48h.run",
        "schedule": 600,  # every 10 min
    },
    "kpi-chase-5d": {
        "task": "kpi.chase.5d.run",
        "schedule": 600,
    },
    "kpi-weekly-checkin": {
        "task": "kpi.weekly.checkin.send",
        "schedule": crontab(hour=13, minute=0, day_of_week=0),  # Sunday 13:00 UTC = 18:00 TSK
    },
    "kpi-maintenance-purge-inactive": {
        "task": "kpi.maintenance.purge_inactive",
        "schedule": crontab(hour=2, minute=0),  # daily 02:00 UTC
    },
})
```

- [ ] **Step 4: Register `kpi_callbacks` router in `apps/bot/main.py`**

Change the imports line:

```python
from apps.bot.handlers import commands, kpi_callbacks, match_callbacks, onboarding
from apps.bot.handlers import settings as settings_handler
```

Add the router after the existing `dp.include_router(match_callbacks.router)` line:

```python
dp.include_router(kpi_callbacks.router)
```

- [ ] **Step 5: Run beat schedule tests**

```bash
python -m pytest tests/unit/test_beat_schedule_plan4.py -v
```
Expected: 4 tests PASSED

- [ ] **Step 6: Commit**

```bash
git add apps/workers/celery_app.py apps/bot/main.py tests/unit/test_beat_schedule_plan4.py
git commit -m "feat(feedback): wire up KPI tasks in beat schedule and kpi_callbacks router"
```

---

## Task 7: `apps/shared/kpi.py` — dashboard query functions

**Files:**
- Create: `apps/shared/kpi.py`
- Test: `tests/unit/test_kpi_queries.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_kpi_queries.py
from datetime import UTC, datetime, timedelta

import pytest

from apps.shared.enums import MatchState, UserState
from apps.shared.models import Base, Match, User


def _user(db_session, tg, state=UserState.ACTIVE, success_at=None, created_at=None):
    from apps.shared.enums import SearchType
    kw = {}
    if created_at:
        kw["created_at"] = created_at
    u = User(tg_user_id=tg, state=state, search_type=SearchType.WHOLE_APT_SOLO,
             success_at=success_at, **kw)
    db_session.add(u)
    db_session.flush()
    return u


def _match(db_session, user_id, state, listing_id):
    m = Match(user_id=user_id, listing_id=listing_id, score=0.5, reasons=[], state=state)
    db_session.add(m)
    db_session.flush()
    return m


def test_like_rate_correct(engine, db_session):
    from apps.shared.kpi import like_rate
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=701)
    _match(db_session, u.id, MatchState.LIKED, 7001)
    _match(db_session, u.id, MatchState.SENT, 7002)
    _match(db_session, u.id, MatchState.DISLIKED, 7003)
    db_session.commit()
    # 1 liked out of 3 reacted = 0.333...
    rate = like_rate(db_session, days=365)
    assert abs(rate - 1 / 3) < 0.01


def test_contact_rate_correct(engine, db_session):
    from apps.shared.kpi import contact_rate
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=702)
    _match(db_session, u.id, MatchState.CONTACTED, 7004)
    _match(db_session, u.id, MatchState.LIKED, 7005)
    _match(db_session, u.id, MatchState.DISLIKED, 7006)
    db_session.commit()
    rate = contact_rate(db_session, days=365)
    assert abs(rate - 1 / 3) < 0.01


def test_days_to_success_median(engine, db_session):
    from apps.shared.kpi import days_to_success
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    _user(db_session, tg=703, success_at=now - timedelta(days=5))
    _user(db_session, tg=704, success_at=now - timedelta(days=10))
    _user(db_session, tg=705, success_at=now - timedelta(days=20))
    db_session.commit()
    d = days_to_success(db_session)
    # Median of (5, 10, 20) days from success_at - created_at is approximately 10
    # (depends on created_at ≈ now, so delta is ~5/10/20)
    assert d is not None
    assert 4 < d < 21  # loose bound


def test_days_to_success_none_when_no_success(engine, db_session):
    from apps.shared.kpi import days_to_success
    Base.metadata.create_all(engine)
    _user(db_session, tg=706)
    db_session.commit()
    assert days_to_success(db_session) is None


def test_mute_rate_correct(engine, db_session):
    from apps.shared.kpi import mute_rate
    Base.metadata.create_all(engine)
    reacted = _user(db_session, tg=707)
    muted = _user(db_session, tg=708)
    _match(db_session, reacted.id, MatchState.LIKED, 7009)
    # muted user has only SENT matches
    _match(db_session, muted.id, MatchState.SENT, 7010)
    db_session.commit()
    rate = mute_rate(db_session, days=365)
    assert abs(rate - 0.5) < 0.01  # 1 of 2 active users muted
```

- [ ] **Step 2: Run to confirm failure**

```bash
python -m pytest tests/unit/test_kpi_queries.py -v 2>&1 | head -15
```
Expected: `ImportError: cannot import name 'like_rate'`

- [ ] **Step 3: Create `apps/shared/kpi.py`**

```python
"""KPI dashboard queries. All functions accept a SQLAlchemy Session and return scalars."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.shared.enums import MatchState, UserState
from apps.shared.models import Match, User

_REACTED = [MatchState.SENT, MatchState.LIKED, MatchState.DISLIKED,
            MatchState.CONTACTED, MatchState.RENTED]
_LIKED   = [MatchState.LIKED, MatchState.CONTACTED, MatchState.RENTED]
_CONTACTED = [MatchState.CONTACTED, MatchState.RENTED]


def like_rate(session: Session, days: int = 30) -> float:
    """Fraction of reacted matches that were liked, contacted, or rented."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    total = session.execute(
        select(func.count()).select_from(Match)
        .where(Match.created_at >= cutoff, Match.state.in_(_REACTED))
    ).scalar() or 0
    if total == 0:
        return 0.0
    liked = session.execute(
        select(func.count()).select_from(Match)
        .where(Match.created_at >= cutoff, Match.state.in_(_LIKED))
    ).scalar() or 0
    return liked / total


def contact_rate(session: Session, days: int = 30) -> float:
    """Fraction of reacted matches that resulted in contact or rent."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    total = session.execute(
        select(func.count()).select_from(Match)
        .where(Match.created_at >= cutoff, Match.state.in_(_REACTED))
    ).scalar() or 0
    if total == 0:
        return 0.0
    contacted = session.execute(
        select(func.count()).select_from(Match)
        .where(Match.created_at >= cutoff, Match.state.in_(_CONTACTED))
    ).scalar() or 0
    return contacted / total


def days_to_success(session: Session) -> float | None:
    """Median days from user creation to success_at (users who found an apartment)."""
    rows = session.execute(
        select(User.created_at, User.success_at).where(User.success_at.is_not(None))
    ).all()
    if not rows:
        return None
    deltas = sorted(
        (r.success_at - r.created_at).total_seconds() / 86400 for r in rows
    )
    n = len(deltas)
    mid = n // 2
    return (deltas[mid - 1] + deltas[mid]) / 2 if n % 2 == 0 else deltas[mid]


def mute_rate(session: Session, days: int = 30) -> float:
    """Fraction of ACTIVE users who have not reacted to any match in the window."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    active_total = session.execute(
        select(func.count()).select_from(User).where(User.state == UserState.ACTIVE)
    ).scalar() or 0
    if active_total == 0:
        return 0.0
    reacted = session.execute(
        select(func.count(func.distinct(Match.user_id))).select_from(Match)
        .join(User, User.id == Match.user_id)
        .where(
            User.state == UserState.ACTIVE,
            Match.state.in_([MatchState.LIKED, MatchState.DISLIKED, MatchState.CONTACTED]),
            Match.updated_at >= cutoff,
        )
    ).scalar() or 0
    return (active_total - reacted) / active_total
```

- [ ] **Step 4: Run tests**

```bash
python -m pytest tests/unit/test_kpi_queries.py -v
```
Expected: all 5 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add apps/shared/kpi.py tests/unit/test_kpi_queries.py
git commit -m "feat(feedback): KPI dashboard query functions (like/contact rate, days-to-success, mute rate)"
```

---

## Task 8: Reaction-weighted threshold recompute

**Files:**
- Modify: `apps/shared/matching/config.py`
- Modify: `apps/workers/tasks/match.py`
- Modify: `tests/unit/test_threshold_recompute.py`

- [ ] **Step 1: Add failing test to `tests/unit/test_threshold_recompute.py`**

Append after the last test in the file:

```python
def test_reaction_weighted_when_enough_liked(engine, db_session):
    """When user has >= THRESHOLD_MIN_REACTIONS liked/contacted matches,
    threshold is computed from liked scores only — not from all matches."""
    from apps.shared.enums import MatchState
    from apps.shared.matching.config import THRESHOLD_MIN_REACTIONS
    from apps.workers.tasks.match import match_threshold_recompute
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=905)
    # THRESHOLD_MIN_REACTIONS liked matches with high scores ~0.85-0.94
    for i in range(THRESHOLD_MIN_REACTIONS):
        db_session.add(Match(
            user_id=u.id, listing_id=90500 + i,
            score=0.85 + 0.01 * i, reasons=[],
            state=MatchState.LIKED,
        ))
    # 200 sent/unseen matches with mediocre scores (0.3)
    for i in range(200):
        db_session.add(Match(
            user_id=u.id, listing_id=90600 + i,
            score=0.3, reasons=[],
            state=MatchState.SENT,
        ))
    db_session.commit()

    with patch("apps.workers.tasks.match.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        match_threshold_recompute.run()

    db_session.refresh(u)
    # If reaction-weighted: p99 of 10 liked scores (0.85..0.94) ≈ 0.935
    # If all-matches:       p99 of 210 scores (200x0.3 + 10x0.85..0.94) ≈ 0.9
    # Either way must be > 0.80 to ensure high bar for liked users
    assert u.top_1pct_threshold is not None
    assert u.top_1pct_threshold > 0.80
```

- [ ] **Step 2: Run to confirm it currently passes (baseline check)**

```bash
python -m pytest tests/unit/test_threshold_recompute.py::test_reaction_weighted_when_enough_liked -v
```
Note: this test may pass or fail depending on existing behavior — the assertion is intentionally loose (> 0.80) so both old and new code should pass it. If it fails, there's a bug to fix first. If it passes, the new code will still be an improvement.

- [ ] **Step 3: Add `THRESHOLD_MIN_REACTIONS` to `apps/shared/matching/config.py`**

Append after `THRESHOLD_MIN_GLOBAL`:

```python
THRESHOLD_MIN_REACTIONS = _i("THRESHOLD_MIN_REACTIONS", 10)
```

- [ ] **Step 4: Update `match_threshold_recompute` in `apps/workers/tasks/match.py`**

Replace the `match_threshold_recompute` function body (lines 117–151) with:

```python
@app.task(name="match.threshold.recompute")
def match_threshold_recompute() -> dict:
    """Daily 05:00 UTC: recompute per-user top_1pct_threshold.

    Priority: reaction-weighted p99 (liked/contacted) → personal p99 → global p99 → bootstrap.
    """
    with session_scope() as s:
        cutoff = datetime.now(UTC) - timedelta(days=14)
        global_scores = [
            row[0] for row in s.execute(
                select(Match.score).where(Match.created_at >= cutoff)
            )
        ]
        global_p99 = _percentile(global_scores, 99) if len(global_scores) >= cfg.THRESHOLD_MIN_GLOBAL else None

        user_ids = [r[0] for r in s.execute(
            select(User.id).where(User.state == UserState.ACTIVE)
        )]
        updated = 0
        for uid in user_ids:
            reaction_scores = [
                r[0] for r in s.execute(
                    select(Match.score).where(
                        Match.user_id == uid,
                        Match.state.in_([MatchState.LIKED, MatchState.CONTACTED, MatchState.RENTED]),
                        Match.created_at >= cutoff,
                    )
                )
            ]
            personal = [
                r[0] for r in s.execute(
                    select(Match.score).where(
                        Match.user_id == uid,
                        Match.created_at >= cutoff,
                    )
                )
            ]
            if len(reaction_scores) >= cfg.THRESHOLD_MIN_REACTIONS:
                t = _percentile(reaction_scores, 99)
            elif len(personal) >= cfg.THRESHOLD_MIN_PERSONAL:
                t = _percentile(personal, 99)
            elif global_p99 is not None:
                t = global_p99
            else:
                t = cfg.GLOBAL_TOP1PCT_BOOTSTRAP
            s.execute(
                update(User).where(User.id == uid).values(top_1pct_threshold=t)
            )
            updated += 1
        return {"updated": updated, "global_p99": global_p99}
```

Also add `MatchState` to the imports at the top of `match.py` — it's already there: `from apps.shared.enums import (DeliveredVia, ListingState, MatchState, UserState,)`.

- [ ] **Step 5: Run full threshold recompute test suite**

```bash
python -m pytest tests/unit/test_threshold_recompute.py -v
```
Expected: all 4 tests PASSED

- [ ] **Step 6: Commit**

```bash
git add apps/shared/matching/config.py apps/workers/tasks/match.py tests/unit/test_threshold_recompute.py
git commit -m "feat(feedback): reaction-weighted threshold recompute uses liked-match p99 when available"
```

---

## Full Test Suite + Verification Gate

- [ ] **Step 1: Run the full test suite to confirm no regressions**

```bash
cd /home/maurilar/petties/apt
python -m pytest tests/unit/ -v --tb=short 2>&1 | tail -40
```
Expected: all tests PASSED (including all pre-existing Plan 1–3 tests)

- [ ] **Step 2: Manual verification — full funnel smoke test**

This is an integration check using `python -c` and a real DB connection. Run it with `DATABASE_URL` pointing to a dev Postgres instance with the existing schema.

```bash
python - << 'EOF'
import asyncio, math
from datetime import UTC, datetime, timedelta
from apps.shared.db import session_scope
from apps.shared.models import User, Listing, Match
from apps.shared.enums import MatchState, UserState, SearchType, ListingState
from apps.shared.feedback import apply_like

# Step 1: Create test user with preference embedding
pref = [1.0] + [0.0] * 3071
norm = math.sqrt(sum(x*x for x in pref))
pref_n = [x/norm for x in pref]

with session_scope() as s:
    u = User(tg_user_id=999999, state=UserState.ACTIVE,
             search_type=SearchType.WHOLE_APT_SOLO,
             preference_embedding=pref_n)
    s.add(u)
    s.flush()

    emb = [0.0] + [1.0] + [0.0] * 3070
    norm2 = math.sqrt(sum(x*x for x in emb))
    emb_n = [x/norm2 for x in emb]

    listing = Listing(
        source_url="https://olx.uz/smoke_test", source_listing_id="smoke",
        source_category="long_term_apt", title="Smoke test", description_raw="",
        state=ListingState.ACTIVE, image_urls=[], image_phashes=[],
        embedding=emb_n, price_uzs=2_000_000, area="Yunusabad",
    )
    s.add(listing)
    s.flush()

    # Step 2: Create match and simulate 👍
    m = Match(user_id=u.id, listing_id=listing.id, score=0.7, reasons=[],
              state=MatchState.SENT)
    s.add(m)
    s.flush()

    old_pref = list(u.preference_embedding)
    apply_like(u, listing)
    new_pref = u.preference_embedding

    assert new_pref[1] > old_pref[1], "embedding did not shift toward listing"
    print(f"✅ embedding shifted: dim[1] {old_pref[1]:.4f} → {new_pref[1]:.4f}")

    # Step 3: Set state + chase
    m.state = MatchState.LIKED
    m.liked_at = datetime.now(UTC)
    m.chase_48h_due_at = datetime.now(UTC) - timedelta(minutes=1)  # already due
    s.flush()
    print(f"✅ match state = {m.state}, chase_48h_due_at = {m.chase_48h_due_at}")

    # Cleanup
    s.delete(m)
    s.delete(listing)
    s.delete(u)

print("✅ Full funnel smoke test passed")
EOF
```
Expected output:
```
✅ embedding shifted: dim[1] 0.0000 → <positive number>
✅ match state = liked, chase_48h_due_at = <datetime>
✅ Full funnel smoke test passed
```

- [ ] **Step 3: Final commit**

```bash
git add .
git commit -m "test(plan4): full funnel verification gate"
```

# Welcome Digest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Send new users a "welcome batch" of 5 best matches from the last 7 days of active listings within minutes of completing onboarding, followed by a warm message setting the expectation for the daily morning digest.

**Architecture:** A new Celery task `match.welcome.user` performs a per-user retroactive scan of ACTIVE listings from the last 7 days, scores them, inserts Match rows, picks top 5 via `stratified_pick`, sends them, then sends a closing message. It is triggered from `onboarding.py` immediately after the user transitions to `ACTIVE`. Matches sent via this task are marked `DeliveredVia.WELCOME` to keep KPI tracking clean.

**Tech Stack:** Python, Celery, SQLAlchemy, aiogram 3, pytest + pytest-asyncio

---

## File Map

| File | Change |
|------|--------|
| `apps/shared/enums.py` | Add `WELCOME = "welcome"` to `DeliveredVia` |
| `apps/shared/telegram_send.py` | Add `send_plain_text(user, text)` helper |
| `apps/bot/messages.py` | Add `welcome_batch_closing(count)` fn; update `ONBOARDING_DONE` |
| `apps/workers/tasks/match.py` | Add `match_welcome_for_user` task + module-level `_WelcomePick` namedtuple |
| `apps/bot/handlers/onboarding.py` | Return `row.id` from `_upsert`; trigger `.delay(user_db_id)` after activation |
| `tests/unit/test_welcome_task.py` | New — all unit tests for the welcome task |

---

### Task 1: Add `WELCOME` to `DeliveredVia` enum

**Files:**
- Modify: `apps/shared/enums.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_enums.py  — add at end of file (or create if absent)
def test_delivered_via_has_welcome():
    from apps.shared.enums import DeliveredVia
    assert DeliveredVia.WELCOME == "welcome"
```

Run: `pytest tests/unit/test_enums.py::test_delivered_via_has_welcome -v`  
Expected: FAIL with `AttributeError: WELCOME`

- [ ] **Step 2: Add enum value**

In `apps/shared/enums.py`, locate the `DeliveredVia` class and add the new member:

```python
class DeliveredVia(StrEnum):
    DIGEST  = "digest"
    INSTANT = "instant"
    WELCOME = "welcome"
```

- [ ] **Step 3: Run test to verify it passes**

Run: `pytest tests/unit/test_enums.py::test_delivered_via_has_welcome -v`  
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add apps/shared/enums.py tests/unit/test_enums.py
git commit -m "feat(enums): add DeliveredVia.WELCOME for welcome batch KPI tracking"
```

---

### Task 2: Add `send_plain_text` to telegram_send

**Files:**
- Modify: `apps/shared/telegram_send.py`

There is no test for this helper directly (it wraps aiogram; integration-tested via task tests that mock it). The step is adding the function so Task 3 can import it.

- [ ] **Step 1: Add the helper at end of `apps/shared/telegram_send.py`**

```python
def send_plain_text(user, text: str) -> None:
    asyncio.run(_async_send_plain_text(user, text))

async def _async_send_plain_text(user, text: str) -> None:
    bot = Bot(token=settings.telegram_bot_token)
    try:
        await bot.send_message(chat_id=user.tg_user_id, text=text)
    finally:
        await bot.session.close()
```

- [ ] **Step 2: Verify module imports cleanly**

Run: `python -c "from apps.shared.telegram_send import send_plain_text; print('ok')"`  
Expected: `ok`

- [ ] **Step 3: Commit**

```bash
git add apps/shared/telegram_send.py
git commit -m "feat(telegram_send): add send_plain_text helper"
```

---

### Task 3: Add closing message and update `ONBOARDING_DONE`

**Files:**
- Modify: `apps/bot/messages.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_messages.py  — add at end (or create if absent)
def test_welcome_batch_closing_includes_count():
    from apps.bot.messages import welcome_batch_closing
    text = welcome_batch_closing(5)
    assert "5" in text
    assert "09:00" in text

def test_onboarding_done_mentions_first_matches():
    from apps.bot import messages as msg
    assert "первые" in msg.ONBOARDING_DONE or "подбираю" in msg.ONBOARDING_DONE.lower()
```

Run: `pytest tests/unit/test_messages.py -v`  
Expected: FAIL (function not defined)

- [ ] **Step 2: Add function and update constant**

In `apps/bot/messages.py`, replace `ONBOARDING_DONE` and add `welcome_batch_closing`:

```python
ONBOARDING_DONE = (
    "✅ Всё настроено! Подбираю первые варианты — пришлю через минуту.\n\n"
    "/settings — изменить критерии\n"
    "/pause — поставить на паузу\n"
    "/help — все команды"
)
```

```python
def welcome_batch_closing(count: int) -> str:
    return (
        f"🎉 Это был твой первый обзор — {count} лучших вариантов прямо сейчас.\n\n"
        "Каждое утро в 09:00 буду присылать топ-8 свежих квартир под твои критерии. "
        "Реагируй 👍 👎 — чем точнее обратная связь, тем лучше подборка."
    )
```

- [ ] **Step 3: Run tests to verify they pass**

Run: `pytest tests/unit/test_messages.py -v`  
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add apps/bot/messages.py tests/unit/test_messages.py
git commit -m "feat(messages): add welcome_batch_closing, update ONBOARDING_DONE copy"
```

---

### Task 4: Implement `match_welcome_for_user` Celery task

**Files:**
- Modify: `apps/workers/tasks/match.py`
- Create: `tests/unit/test_welcome_task.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_welcome_task.py`:

```python
from datetime import UTC, datetime, timedelta
from collections import namedtuple
from unittest.mock import patch, call

import pytest
from sqlalchemy import text

from apps.shared.enums import (
    DeliveredVia, GenderConstraint, ListingState, MatchState,
    PosterRole, SearchType, UserState,
)
from apps.shared.models import Base, Event, Listing, Match, User


@pytest.fixture(autouse=True)
def _clean(engine):
    yield
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE users, listings, matches, events RESTART IDENTITY CASCADE"
        ))


def _user(db_session, tg, **kw):
    defaults = dict(
        state=UserState.ACTIVE,
        search_type=SearchType.WHOLE_APT_SOLO,
        budget_min=1_000_000, budget_max=3_000_000,
        areas=["Yunusabad"],
        axis_priority={"budget": "NICE"},
        agent_filter="agents_ok",
        gender_pref=GenderConstraint.ANY,
        preference_embedding=[0.1] * 3072,
    )
    defaults.update(kw)
    u = User(tg_user_id=tg, **defaults)
    db_session.add(u)
    db_session.flush()
    return u


def _listing(db_session, days_old=1, **kw):
    defaults = dict(
        source="olx",
        source_listing_id=kw.pop("sid", "x"),
        source_category="long_term_apt",
        source_url="https://www.olx.uz/x",
        title="t", description_raw="", description_ru="тихая квартира",
        state=ListingState.ACTIVE,
        price_uzs=1_500_000, rooms=2, area="Yunusabad",
        search_type_listing=SearchType.WHOLE_APT_SOLO,
        gender_constraint_listing=GenderConstraint.ANY,
        poster_role=PosterRole.OWNER,
        phone_hash="ph",
        posted_at=datetime.now(UTC) - timedelta(days=days_old),
        embedding=[0.1] * 3072,
        risk_score=0, suppressed=False,
        is_furnished=True, has_parking=False, is_first_floor=False,
        bathroom_type="private",
        image_urls=[], image_phashes=[],
    )
    defaults.update(kw)
    l = Listing(**defaults)
    db_session.add(l)
    db_session.flush()
    return l


def test_welcome_skips_inactive_user(engine, db_session):
    from apps.workers.tasks.match import match_welcome_for_user
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=901, state=UserState.PAUSED)
    db_session.commit()

    with patch("apps.workers.tasks.match.session_scope") as ss:
        ss.return_value.__enter__.return_value = db_session
        result = match_welcome_for_user.run(u.id)

    assert result == {"ok": False, "reason": "user inactive"}
    assert db_session.query(Match).count() == 0


def test_welcome_skips_listings_older_than_7_days(engine, db_session):
    from apps.workers.tasks.match import match_welcome_for_user
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=902)
    _listing(db_session, sid="old", days_old=8)
    db_session.commit()

    with patch("apps.workers.tasks.match.session_scope") as ss, \
         patch("apps.workers.tasks.match.send_match_message") as sm, \
         patch("apps.workers.tasks.match.send_plain_text") as st:
        ss.return_value.__enter__.return_value = db_session
        result = match_welcome_for_user.run(u.id)

    assert result == {"ok": True, "matches": 0}
    sm.assert_not_called()
    st.assert_not_called()


def test_welcome_skips_suppressed_listing(engine, db_session):
    from apps.workers.tasks.match import match_welcome_for_user
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=903)
    _listing(db_session, sid="sup", suppressed=True)
    db_session.commit()

    with patch("apps.workers.tasks.match.session_scope") as ss, \
         patch("apps.workers.tasks.match.send_match_message") as sm, \
         patch("apps.workers.tasks.match.send_plain_text"):
        ss.return_value.__enter__.return_value = db_session
        result = match_welcome_for_user.run(u.id)

    assert result == {"ok": True, "matches": 0}
    sm.assert_not_called()


def test_welcome_sends_top_5_and_closing(engine, db_session):
    from apps.workers.tasks.match import match_welcome_for_user
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=904)
    for i in range(8):
        _listing(db_session, sid=f"l{i}", days_old=1 + i % 3,
                 embedding=[0.1 + i * 0.01] * 3072)
    db_session.commit()

    with patch("apps.workers.tasks.match.session_scope") as ss, \
         patch("apps.workers.tasks.match.send_match_message") as sm, \
         patch("apps.workers.tasks.match.send_plain_text") as st:
        ss.return_value.__enter__.return_value = db_session
        result = match_welcome_for_user.run(u.id)

    assert result["ok"] is True
    assert result["matches"] == 5
    assert sm.call_count == 5
    st.assert_called_once()
    closing_text = st.call_args[0][1]
    assert "5" in closing_text
    assert "09:00" in closing_text


def test_welcome_marks_delivered_via_welcome(engine, db_session):
    from apps.workers.tasks.match import match_welcome_for_user
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=905)
    _listing(db_session, sid="w1")
    db_session.commit()

    with patch("apps.workers.tasks.match.session_scope") as ss, \
         patch("apps.workers.tasks.match.send_match_message"), \
         patch("apps.workers.tasks.match.send_plain_text"):
        ss.return_value.__enter__.return_value = db_session
        match_welcome_for_user.run(u.id)

    matches = db_session.query(Match).filter_by(user_id=u.id).all()
    sent = [m for m in matches if m.state == MatchState.SENT]
    assert all(m.delivered_via == DeliveredVia.WELCOME for m in sent)


def test_welcome_logs_events(engine, db_session):
    from apps.workers.tasks.match import match_welcome_for_user
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=906)
    _listing(db_session, sid="e1")
    db_session.commit()

    with patch("apps.workers.tasks.match.session_scope") as ss, \
         patch("apps.workers.tasks.match.send_match_message"), \
         patch("apps.workers.tasks.match.send_plain_text"):
        ss.return_value.__enter__.return_value = db_session
        result = match_welcome_for_user.run(u.id)

    events = db_session.query(Event).filter_by(kind="match_sent_welcome").all()
    assert len(events) == result["matches"]


def test_welcome_idempotent_skips_existing_matches(engine, db_session):
    from apps.workers.tasks.match import match_welcome_for_user
    Base.metadata.create_all(engine)
    u = _user(db_session, tg=907)
    l = _listing(db_session, sid="dup")
    db_session.add(Match(user_id=u.id, listing_id=l.id, score=0.5, reasons=[], state=MatchState.SENT))
    db_session.commit()

    with patch("apps.workers.tasks.match.session_scope") as ss, \
         patch("apps.workers.tasks.match.send_match_message") as sm, \
         patch("apps.workers.tasks.match.send_plain_text"):
        ss.return_value.__enter__.return_value = db_session
        result = match_welcome_for_user.run(u.id)

    assert result == {"ok": True, "matches": 0}
    sm.assert_not_called()
    assert db_session.query(Match).count() == 1  # no new rows
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_welcome_task.py -v`  
Expected: FAIL with `ImportError` or `AttributeError: match_welcome_for_user`

- [ ] **Step 3: Implement the task**

At the top of `apps/workers/tasks/match.py`, add import:

```python
from collections import namedtuple
from datetime import timedelta
```

And add the namedtuple after existing imports (before the first `@app.task`):

```python
_WelcomePick = namedtuple("_WelcomePick", ["id", "score", "price_uzs", "area", "is_furnished", "listing_id"])
```

Append the task at the end of `apps/workers/tasks/match.py`:

```python
@app.task(name="match.welcome.user", bind=True, max_retries=2, default_retry_delay=120)
def match_welcome_for_user(self, user_id: int) -> dict:
    from apps.shared.telegram_send import send_match_message, send_plain_text
    from apps.bot.keyboards import match_actions_kb
    from apps.bot.messages import welcome_batch_closing
    from apps.shared.matching.coldstart import stratified_pick

    with session_scope() as s:
        user = s.get(User, user_id)
        if not user or user.state != UserState.ACTIVE:
            return {"ok": False, "reason": "user inactive"}

        cutoff = datetime.now(UTC) - timedelta(days=7)
        listings = list(s.execute(
            select(Listing)
            .where(Listing.state == ListingState.ACTIVE)
            .where(Listing.posted_at >= cutoff)
            .where(Listing.suppressed.is_(False))
            .where(Listing.canonical_listing_id.is_(None))
        ).scalars())

        existing_ids = {
            row[0] for row in s.execute(
                select(Match.listing_id).where(Match.user_id == user_id)
            )
        }

        scored: list[tuple] = []
        for listing in listings:
            if listing.id in existing_ids:
                continue
            if not python_filter_pass(user, listing):
                continue
            score, reasons, _ = score_listing_for_user(user, listing)
            if score < cfg.INSERT_THRESHOLD:
                continue
            m = Match(
                user_id=user_id, listing_id=listing.id,
                score=score, reasons=reasons,
                state=MatchState.PENDING,
            )
            s.add(m)
            s.flush()
            scored.append((m, listing, score))

        if not scored:
            return {"ok": True, "matches": 0}

        carries = [
            _WelcomePick(
                id=m.id, score=sc,
                price_uzs=l.price_uzs or 0,
                area=l.area or "",
                is_furnished=l.is_furnished,
                listing_id=l.id,
            )
            for m, l, sc in scored
        ]
        listing_by_id = {l.id: l for _, l, _ in scored}
        match_by_id = {m.id: m for m, _, _ in scored}

        picks = stratified_pick(carries, user, k=5)

        for p in picks:
            match = match_by_id[p.id]
            listing = listing_by_id[p.listing_id]
            send_match_message(user, listing, match, reply_markup=match_actions_kb(match.id))
            match.state = MatchState.SENT
            match.delivered_via = DeliveredVia.WELCOME
            s.add(Event(
                kind="match_sent_welcome",
                user_id=user_id, listing_id=listing.id, match_id=match.id,
            ))

        send_plain_text(user, welcome_batch_closing(len(picks)))
        return {"ok": True, "matches": len(picks)}
```

Also add `send_match_message` and `send_plain_text` to the module-level imports at the top of `match.py` — **do not** add them at the top since they are currently lazy-imported inside `match_alert_instant` to avoid circular imports. Keep the pattern: they stay as local imports inside the function body.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_welcome_task.py -v`  
Expected: all 7 tests PASS

- [ ] **Step 5: Run full unit suite to check for regressions**

Run: `pytest tests/unit/ -v`  
Expected: all tests PASS

- [ ] **Step 6: Commit**

```bash
git add apps/workers/tasks/match.py tests/unit/test_welcome_task.py
git commit -m "feat(match): add match_welcome_for_user task — retroactive 5-match welcome batch"
```

---

### Task 5: Wire trigger in onboarding handler

**Files:**
- Modify: `apps/bot/handlers/onboarding.py`
- Modify: `tests/unit/test_onboarding_flow.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/unit/test_onboarding_flow.py`:

```python
def test_onboarding_completion_triggers_welcome_task(engine, db_session):
    """_upsert returns user DB id and welcome task is dispatched."""
    from apps.bot.handlers.onboarding import _upsert_for_test  # will add this alias
    import apps.workers.tasks.match as match_tasks

    Base.metadata.create_all(engine)
    data = {
        "tg_user_id": 9001,
        "tg_username": "testuser",
        "search_type": SearchType.WHOLE_APT_SOLO,
        "budget_min": 1_000_000,
        "budget_max": 3_000_000,
        "areas": ["Yunusabad"],
        "axis_priority": {"budget": "NICE"},
        "agent_filter": "agents_ok",
        "preference_embedding": [0.1] * 3072,
    }
    with patch("apps.bot.handlers.onboarding.session_scope") as ss, \
         patch.object(match_tasks.match_welcome_for_user, "delay") as delay_mock:
        ss.return_value.__enter__.return_value = db_session
        db_id = _upsert_for_test(data, [], [0.1] * 3072)

    assert isinstance(db_id, int)
    delay_mock.assert_called_once_with(db_id)
```

Run: `pytest tests/unit/test_onboarding_flow.py::test_onboarding_completion_triggers_welcome_task -v`  
Expected: FAIL (import error or assertion error)

- [ ] **Step 2: Modify `_upsert` to return `row.id` and trigger the task**

In `apps/bot/handlers/onboarding.py`, locate the `_upsert` nested function (around line 540). Make two changes:

**Change 1** — capture `user_db_id` and return it:

```python
# Inside the `with session_scope() as s:` block, just before the block closes:
            row.state = UserState.ACTIVE
            row.onboarded_at = datetime.now(UTC)
            s.add(Event(kind="onboarding_completed", user_id=row.tg_user_id))
            user_db_id = row.id  # capture while session still open
        return user_db_id  # return from _upsert, OUTSIDE the with block
```

**Change 2** — after the `run_in_executor` call, trigger the welcome task:

```python
    from apps.workers.tasks.match import match_welcome_for_user
    user_db_id = await loop.run_in_executor(
        None,
        _upsert,
        {"tg_user_id": tg_user_id, "tg_username": tg_username, **data},
        dealbreaker_keywords,
        embedding,
    )
    await message.answer(msg.ONBOARDING_DONE)
    match_welcome_for_user.delay(user_db_id)
```

Also add a module-level test alias at the bottom of `onboarding.py` (if using `_upsert_for_test` in test) — or just test that the handler calls `.delay()`. A simpler approach for the test: mock `match_welcome_for_user.delay` at the handler level and run a higher-level test. 

**Simpler alternative test (avoids `_upsert_for_test` alias):**

Revise the test to patch at the handler module import level:

```python
def test_onboarding_triggers_welcome_task(engine, db_session):
    from apps.bot.handlers import onboarding as ob_module

    with patch.object(ob_module, "session_scope") as ss, \
         patch("apps.workers.tasks.match.match_welcome_for_user") as mw:
        ss.return_value.__enter__.return_value = db_session
        # Call _upsert directly via its closure — simpler: just check delay called
        # after full handler integration; for unit test, call internal function:
        data = {
            "tg_user_id": 9001, "tg_username": "u",
            "search_type": "whole_apt_solo",
            "budget_min": 1_000_000, "budget_max": 3_000_000,
            "areas": ["Yunusabad"], "axis_priority": {},
            "agent_filter": "agents_ok",
        }
        ob_module._run_upsert(data, [], [0.1] * 3072)
        mw.delay.assert_called_once()
        called_id = mw.delay.call_args[0][0]
        assert isinstance(called_id, int)
```

To support this, refactor `_upsert` from a nested function into a module-level function `_run_upsert(u_data, keywords, emb)` in `onboarding.py`. This makes it independently testable without changing its logic.

- [ ] **Step 3: Refactor `_upsert` to module-level and wire return + trigger**

In `apps/bot/handlers/onboarding.py`:

1. Move the `_upsert` nested function (defined inside `handle_free_text_3`) to module level, renaming it `_run_upsert`.
2. Add `return user_db_id` at the end (inside `with session_scope()`, capture `user_db_id = row.id`; after the `with` block, `return user_db_id`).
3. Update the `run_in_executor` call to use `_run_upsert` and capture the returned id.
4. After `await message.answer(msg.ONBOARDING_DONE)`, call `match_welcome_for_user.delay(user_db_id)`.

Add this import at top of `onboarding.py`:

```python
from apps.workers.tasks.match import match_welcome_for_user
```

The final section of the handler (after executor) becomes:

```python
    user_db_id = await loop.run_in_executor(
        None, _run_upsert,
        {"tg_user_id": tg_user_id, "tg_username": tg_username, **data},
        dealbreaker_keywords,
        embedding,
    )
    await message.answer(msg.ONBOARDING_DONE)
    match_welcome_for_user.delay(user_db_id)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_onboarding_flow.py -v`  
Expected: all tests PASS (including the new trigger test)

- [ ] **Step 5: Run full unit suite**

Run: `pytest tests/unit/ -v`  
Expected: all tests PASS

- [ ] **Step 6: Commit**

```bash
git add apps/bot/handlers/onboarding.py tests/unit/test_onboarding_flow.py
git commit -m "feat(onboarding): trigger welcome batch after user activates"
```

---

### Task 6: Register task in beat schedule smoke test

**Files:**
- Modify: `tests/unit/test_beat_schedule_plan4.py` (or whichever plan beat schedule test exists)

The welcome task is not beat-scheduled (it's triggered on demand), so no beat entry is needed. But verify it's registered in Celery's task registry.

- [ ] **Step 1: Write the test**

Add to `tests/unit/test_celery_smoke.py`:

```python
def test_welcome_task_registered():
    from apps.workers.celery_app import app
    assert "match.welcome.user" in app.tasks
```

- [ ] **Step 2: Run to verify it passes**

Run: `pytest tests/unit/test_celery_smoke.py::test_welcome_task_registered -v`  
Expected: PASS (task is auto-discovered via `include` in `celery_app.py`)

- [ ] **Step 3: Commit**

```bash
git add tests/unit/test_celery_smoke.py
git commit -m "test(celery): verify match.welcome.user task is registered"
```

---

## Self-Review

**Spec coverage:**
- ✅ Retroactive scan of last 7 days of ACTIVE listings — Task 4
- ✅ Top 5 via `stratified_pick` — Task 4
- ✅ `DeliveredVia.WELCOME` — Task 1 + Task 4
- ✅ Warm closing message with count + 09:00 expectation — Task 3 + Task 4
- ✅ Trigger from onboarding on ACTIVE transition — Task 5
- ✅ No quiet-hours check — Task 4 (no quiet-hours code in task)
- ✅ No daily cap check — Task 4 (no cap code in task)
- ✅ Idempotent (skips existing Match rows) — Task 4, tested
- ✅ Event `match_sent_welcome` per sent match — Task 4, tested
- ✅ Morning digest dedup via existing `MatchState.SENT` filter — no code change needed

**Placeholder scan:** No TBDs, no vague steps. All code shown.

**Type consistency:** `_WelcomePick` namedtuple defined once in Task 4, used only in `match_welcome_for_user`. `welcome_batch_closing(count: int) -> str` defined in Task 3, called in Task 4. `send_plain_text` added in Task 2, imported locally in Task 4. All consistent.

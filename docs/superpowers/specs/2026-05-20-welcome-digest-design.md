# Welcome Digest — Design Spec

**Date:** 2026-05-20  
**Status:** Draft

## Problem

New users who complete onboarding during the day wait up to ~19 hours for their first matches (morning digest at 09:00 Tashkent). The interim is silent because:

1. `match_fanout_listing` is per-listing — new user gets no Match rows for existing inventory.
2. Cold-start check blocks all instant alerts for users with < 10 reactions.
3. `top_1pct_threshold` starts as `None` → treated as 999.0 until daily recompute at 05:00 UTC.

## Goal

Send new users a "welcome batch" of 5 best matches within minutes of completing onboarding, sourced from the last 7 days of active listings. End with a warm message setting expectation for the daily 8-match morning digest.

## Design

### 1. New Celery task: `match.welcome.user`

File: `apps/workers/tasks/match.py` (appended to existing file)

```python
@app.task(name="match.welcome.user", bind=True, max_retries=2, default_retry_delay=120)
def match_welcome_for_user(self, user_id: int) -> dict:
    ...
```

**Logic:**

1. Load user; abort if state != ACTIVE.
2. Query all ACTIVE listings with `posted_at >= now() - 7 days` that are not suppressed and not canonical pointers.
3. For each listing: run `python_filter_pass(user, listing)` + `score_listing_for_user(user, listing)`. Skip if score < `INSERT_THRESHOLD`.
4. Bulk-insert Match rows (idempotent: skip if Match already exists for this user+listing pair).
5. Pick top 5 from inserted matches using `stratified_pick(picks, user, k=5)`.
6. Send each match via `send_match_message` with `reply_markup=match_actions_kb(match.id)`.
7. Send warm closing message: *"Это твой первый обзор! Каждое утро в 09:00 я буду присылать тебе топ-8 свежих вариантов."*
8. Mark sent matches: `state=MatchState.SENT`, `delivered_via=DeliveredVia.WELCOME`.
9. Log Event `kind="match_sent_welcome"` per sent match.

**No quiet-hours check** — user just finished onboarding, clearly active.

**No daily cap check** — welcome fires once per user lifetime, not subject to the 3/day instant cap.

### 2. Trigger point

`apps/bot/handlers/onboarding.py` — at the point where `user.state = UserState.ACTIVE` is set (line ~573), add after the session commit:

```python
from apps.workers.tasks.match import match_welcome_for_user
match_welcome_for_user.delay(user.id)
```

### 3. New enum value

`apps/shared/enums.py` — add to `DeliveredVia`:

```python
WELCOME = "welcome"
```

No DB migration needed (column is an unconstrained string).

### 4. Morning digest dedup

Morning `digest_send_for_user` already filters `Match.state == MatchState.PENDING`. Welcome batch marks its matches as `SENT` → they won't double-send. New listings arriving after onboarding accumulate as PENDING and appear in tomorrow's digest normally.

### 5. Closing message copy

```
🎉 Это был твой первый обзор — {count} лучших вариантов прямо сейчас.

Каждое утро в 09:00 я буду присылать топ-8 свежих квартир под твои критерии. Реагируй 👍 👎 — чем точнее обратная связь, тем лучше подборка.
```

Add to `apps/bot/messages.py`.

## Affected Files

| File | Change |
|------|--------|
| `apps/shared/enums.py` | Add `WELCOME = "welcome"` to `DeliveredVia` |
| `apps/workers/tasks/match.py` | Add `match_welcome_for_user` task |
| `apps/bot/handlers/onboarding.py` | Trigger `match_welcome_for_user.delay(user.id)` after activation |
| `apps/bot/messages.py` | Add welcome closing message string |

## Out of Scope

- No changes to instant alert logic or cold-start threshold.
- No changes to morning digest schedule or cap.
- No retroactive welcome for users already ACTIVE before this ships (one-time only).

## Success Criteria

- New user receives 5 match messages + closing message within ~2 min of completing onboarding.
- `match_sent_welcome` events appear in KPI queries for new cohort.
- Morning digest next day sends only new listings (no double-sends).

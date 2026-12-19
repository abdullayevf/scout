# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Standing instruction (read first, obey always)

When fixing bugs in this codebase, optimize for maintainability, correctness, and clear ownership.

Do not add workarounds, special cases, or new feature-like behavior unless absolutely necessary. First investigate whether the issue is caused by multiple sources of truth, duplicated state, contradictory logic, unclear ownership, or accumulated patches that now conflict.

The preferred fix is consolidation: one source of truth, one clear owner, one understandable flow, and explicit invariants.

Do not simplify by blindly deleting. Deletion is only good when it removes accidental complexity while preserving existing valid behavior. Before removing code, understand what product behavior, edge case, or previous bug fix it protects, and make sure the new design still covers it.

The goal is not fewer lines of code at any cost. The goal is a sturdy system that a new engineer can understand without reverse-engineering scattered logic.

## Project Overview

Scout is an AI-powered apartment hunting bot for Tashkent. Every 15 minutes it reads new rentals from OLX.uz's JSON API, enriches them with Gemini, scores them against each user's preference vector, and delivers instant Telegram alerts or a daily digest.

## Commands

```bash
uv sync                                                # install
uv run pytest                                          # all tests; starts its own embedded Postgres
uv run pytest tests/unit/test_scoring.py -v            # one file
uv run ruff check apps/ tests/
uv run alembic upgrade head                            # migrate DATABASE_URL
uv run alembic revision --autogenerate -m "description"
uv run uvicorn apps.api.main:app --port 8000           # the whole app
uv run python -m apps.bot.main                         # bot only, by polling; use a test bot
curl -X POST localhost:8000/jobs/tick -H "Authorization: Bearer $CRON_SECRET"   # run due jobs
./deploy.sh                                            # deploy to production
```

## Architecture

One ASGI app on Vercel serves the Telegram webhook, `/jobs/tick`, `/admin` and `/health`. QStash calls `/jobs/tick` every 15 minutes. All state is in Postgres. See `docs/ARCHITECTURE.md` for the flow and invariants, and `DEPLOYMENT.md` for hosting.

Constraints to respect:
- **CPU is metered** (4 hours a month). Avoid heavy imports: they run on every cold start.
- **The process freezes after a response.** Await work; never leave a background task.
- **Gemini's free quota counts requests per day.** Prefer one larger request to several.

### Module Layout

```
apps/
  api/main.py           # the ASGI app; router_admin.py is the admin panel
  bot/                  # handlers, FSM states, keyboards, messages, Postgres FSM storage
  workers/jobs.py       # the schedule and the tick runner
  workers/tasks/        # scrape, enrich, match, digest, kpi, purge, recheck
  release.py            # runs on each production build: migrate, set webhook, schedule ticks
  shared/
    models.py config.py db.py enums.py
    scraping/olx_api.py # OLX JSON API client
    llm/gemini.py       # Gemini over HTTP
    enrichment/         # classify + translate, embed, image hashes, language, risk
    matching/           # filters, score, cold start, config, reasons
    dedup/              # duplicate detection
    feedback.py kpi.py phone.py telegram_send.py
```

### Matching Score (apps/shared/matching/score.py, weights in config.py)

```python
score = (
  0.55 * cosine_similarity(user_pref_embedding, listing_embedding)
  + 0.20 * budget_score
  + 0.10 * freshness_score
  + 0.05 * source_rep_score   # owner > agent > other
  + 0.07 * axis_bonus
  - 0.10 * risk_penalty
)
```

### Preference Learning

Every user has a 3072-d embedding vector (same space as listings). On reaction:
- **Like (👍)**: `pref ← 0.95·pref + 0.05·listing_embed`
- **Dislike (👎)**: `pref ← 0.99·pref - 0.01·listing_embed`
- **Contact (📞)**: Like update + triggers 48h/5d KPI chase

Cold-start users (<10 reactions) receive stratified picks via `apps/shared/matching/coldstart.py`.

### Deduplication (apps/shared/dedup/tiered.py)

A new listing is a duplicate of an older live one if they share a phone number, a photo hash, or the district, rooms, floor, building height and price (within 5%). OLX publishes only the district, so never match on location and price alone.

### Telegram Bot FSM

User states: `DELETED → ONBOARDING → ACTIVE → PAUSED`

Onboarding captures budget, search type, districts, rooms, move-in date, dealbreakers, agent preference, and which criteria are a MUST. FSM state is stored in Postgres (`fsm_states`).

### Environment Variables

See `.env.example`.

### Testing

`tests/conftest.py` starts an embedded Postgres with pgvector, so no Docker is needed. Every database test runs against real tables, which are emptied afterwards.

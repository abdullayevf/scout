# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Standing instruction (read first, obey always)

When fixing bugs in this codebase, optimize for maintainability, correctness, and clear ownership.

Do not add workarounds, special cases, or new feature-like behavior unless absolutely necessary. First investigate whether the issue is caused by multiple sources of truth, duplicated state, contradictory logic, unclear ownership, or accumulated patches that now conflict.

The preferred fix is consolidation: one source of truth, one clear owner, one understandable flow, and explicit invariants.

Do not simplify by blindly deleting. Deletion is only good when it removes accidental complexity while preserving existing valid behavior. Before removing code, understand what product behavior, edge case, or previous bug fix it protects, and make sure the new design still covers it.

The goal is not fewer lines of code at any cost. The goal is a sturdy system that a new engineer can understand without reverse-engineering scattered logic.

## Project Overview

Scout is an AI-powered apartment hunting bot for Tashkent. It scrapes OLX.uz listings every 5 minutes, enriches them through an LLM pipeline (translate → classify → embed → dedup), scores them against each user's preference vector, and delivers instant Telegram alerts or a daily digest.

## Commands

All Python commands use `uv run` locally, or run inside Docker containers in production.

```bash
# Run tests
pytest                          # all tests
pytest tests/unit/ -v           # unit tests only (no container spin-up)
pytest tests/unit/test_scoring.py::test_budget_score -v  # single test

# Lint & format
ruff check apps/ tests/         # check
ruff check --fix apps/ tests/   # auto-fix
ruff format apps/ tests/        # format

# Database migrations
alembic upgrade head                                   # apply migrations
alembic revision --autogenerate -m "description"       # generate migration
alembic history                                        # view migration history

# Run services locally (infrastructure only)
docker compose up -d postgres redis

# Run applications
uv run python -m apps.bot.main
uv run celery -A apps.workers.celery_app worker --loglevel=INFO --concurrency=1
uv run celery -A apps.workers.celery_app beat --loglevel=INFO
uvicorn apps.api.main:app --host 0.0.0.0 --port 8000

# Full stack via Docker
docker compose up -d                                   # dev
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d  # prod

# Deploy to production
./deploy.sh                                            # pull + build + up + migrate
```

## Architecture

### Services (docker-compose.yml)

| Service | Purpose | Port |
|---------|---------|------|
| `postgres` | pgvector/pgvector:pg16 for listings + 3072-d embeddings | 5433 |
| `redis` | Celery broker + aiogram FSM state store | 6380 |
| `bot` | Telegram webhook receiver (aiogram 3) | 8080 |
| `api` | FastAPI health check endpoint | 8000 |
| `worker` | Celery worker (concurrency=1) | — |
| `beat` | Celery beat scheduler | — |
| `nginx` | Reverse proxy, routes `/bot/webhook` → bot, `/health` → api | 80/443 |

### Module Layout

```
apps/
  bot/          # Telegram bot — handlers, FSM states, keyboards, messages
  workers/      # Celery tasks — scrape, enrich, match, digest, kpi, purge, recheck
  api/          # FastAPI — /health only
  shared/       # All business logic shared across bot and workers
    models.py           # SQLAlchemy ORM: Listing, User, Match, Event
    config.py           # Pydantic Settings (reads env vars)
    db.py               # Session management
    enums.py            # ListingState, UserState, MatchState, OlxCategory, …
    enrichment/         # LLM pipeline: translate, classify, embed, images, currency, risk
    matching/           # Scoring, filters, cold-start, config, reasons
    dedup/              # 4-tier deduplication
    geo/                # Yandex Geocoder + Routing API
    llm/                # Gemini client, Groq fallback
    scraping/           # httpx + Playwright OLX client, parser, UA rotation
    feedback.py         # Embedding update on user reactions
    kpi.py              # KPI queries
    phone.py            # Phone normalization + hashing
    telegram_send.py    # Async Telegram send helpers
```

### Data Flow

```
OLX.uz
  → scrape (every 5 min) → Listing [PENDING_ENRICH]
  → enrich (every 1 min) → translate → classify → embed (3072-d) → pHash → Listing [ENRICHED]
  → match fanout per listing
      SQL hard filters → Python soft filters → 7-component score
      top score → instant alert (≤ 3/day, quiet hours respected)
      all matches → digest store
  → digest.send.daily (09:00 Tashkent) → top 8 per user
  → user reacts (👍 👎 📞) → preference embedding updated + KPI tracked
```

### Matching Score (7 components, apps/shared/matching/score.py)

```python
score = (
  0.35 * cosine_similarity(user_pref_embedding, listing_embedding)
  + 0.20 * budget_score(listing.price, user.budget)
  + 0.15 * commute_score(route_minutes, user.max_commute)
  + 0.10 * freshness_score(listing.posted_at)
  + 0.10 * source_rep_score(listing.poster_role)   # owner > agent > other
  + 0.05 * axis_bonus(user.axes, listing)
  - 0.05 * risk_penalty(listing.risk_score)
)
```

### Preference Learning

Every user has a 3072-d embedding vector (same space as listings). On reaction:
- **Like (👍)**: `pref ← 0.95·pref + 0.05·listing_embed`
- **Dislike (👎)**: `pref ← 0.99·pref - 0.01·listing_embed`
- **Contact (📞)**: Like update + triggers 48h/5d KPI chase

Cold-start users (<10 reactions) receive stratified picks via `apps/shared/matching/coldstart.py`.

### Deduplication (apps/shared/dedup/tiered.py)

Four-tier cascade applied during enrichment:
1. Phone hash (same poster phone → duplicate)
2. Perceptual hash (pHash of images → visually identical)
3. Address match (exact string match)
4. Cosine similarity > 0.95 on embeddings

### Telegram Bot FSM

User states: `DELETED → ONBOARDING → ACTIVE → PAUSED`

Onboarding has 17 sub-states capturing: budget (min/max UZS), search type, Tashkent district areas, room count, commute origin, furnishing/parking/floor preferences, and axis priorities (MUST/NICE/SKIP per dimension). FSM state is stored in Redis.

### Celery Beat Schedule

Key recurring tasks (all times Asia/Tashkent):
- `scrape.olx.category` — every 5 min per category (long_term_apt, rooms, looking_for)
- `enrich.listings.pending` — every 1 min
- `digest.send.daily` — 09:00 daily
- `kpi.chase.48h.run` / `kpi.chase.5d.run` — every 10 min
- `kpi.weekly.checkin.send` — Sunday 18:00
- `recheck.listings.active` — 08:00 daily
- `purge.listings.dead` — 09:30 daily

### Key Environment Variables

See `.env.example`. Required: `POSTGRES_*`, `REDIS_URL`, `GOOGLE_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_URL`, `YANDEX_GEOCODE_API_KEY`, `YANDEX_ROUTING_API_KEY`. Optional: `GROQ_API_KEY` (LLM fallback), `SCRAPE_PROXY_URL`.

### Testing

Tests use `pytest` + `pytest-asyncio`. Integration tests spin up an ephemeral pgvector container via `testcontainers` (see `tests/conftest.py`). Unit tests in `tests/unit/` have no external dependencies and run fast.

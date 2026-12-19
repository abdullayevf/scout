# Scout architecture

One ASGI app, `apps/api/main.py`, serves everything. It keeps no state between requests.

```mermaid
flowchart LR
    tg([Telegram]) -->|POST /bot/webhook| app
    q[QStash, every 15 min] -->|POST /jobs/tick| app
    admin([Admin]) -->|/admin| app
    app[Scout on Vercel] --> pg[(Neon Postgres + pgvector)]
    app --> olx[OLX JSON API]
    app --> gem[Gemini]
    app --> tg
```

## Scheduler

`apps/workers/jobs.py` holds the only schedule. Each tick takes a Postgres advisory lock, then
runs every due job in order and records it in `job_runs`.

- A job is recorded as started **before** it runs, so a crash cannot repeat a broadcast.
- A failing job never stops the others. Its error shows on `/admin/scrape`.
- A daily job more than 3 hours late waits for its next slot.

| Job | When (Tashkent) |
|---|---|
| `digest.daily` | 09:00 |
| `kpi.chase_48h`, `kpi.chase_5d` | every tick |
| `kpi.weekly_checkin` | Sunday 18:00 |
| `scrape.olx`, `enrich.pending`, `recheck.active` | every tick |
| `kpi.purge_inactive` | 07:00 |
| `purge.dead_bodies`, `match.cleanup_dead`, `match.threshold` | 09:30, 09:45, 10:00 |

## Listing lifecycle

```mermaid
stateDiagram-v2
    [*] --> PENDING_ENRICH: scrape
    PENDING_ENRICH --> ACTIVE: enriched, has a price and an area
    PENDING_ENRICH --> DEAD: no price or area, or failed 3 times
    ACTIVE --> DEAD: OLX says the ad is gone
    DEAD --> [*]: purge
```

1. **Scrape** stores the facts OLX publishes as structured fields: price in UZS, district, rooms,
   floors, coordinates, photos and whether the poster is an agency.
2. **Enrich** makes one Gemini request for the rest (type, parking, summary, Russian translation)
   and one for the embedding, and hashes the photos. Network work runs in parallel. Saving is
   sequential, so duplicates in one batch see each other.
3. **Match** scores the listing against every user who passes the hard filters.

## Invariants

| Invariant | Owner |
|---|---|
| An active listing has a price and an area | `is_deliverable` in `tasks/enrich.py` |
| An OLX or Gemini outage never kills or blames a listing | `OlxUnavailable`, `LLMUnavailable` |
| Every delivery path applies the same hard filters | `matching/filters.py` |
| One match per user and listing | `uq_matches_user_listing` |
| Endpoints refuse all calls while their secret is unset | `_require` in `apps/api/main.py` |

## Duplicates

A new listing points to an older live one if they share a phone number, a photo, or the district,
rooms, floor, building height and price (within 5%). District, rooms and price alone are not
enough: in a sample of 1,197 live listings that rule matched 768.

## Phone numbers

OLX reveals a phone number only to a person on its site, so Scout does not try. Each card links
to the ad, and shows a number only when the description contains one.

## Matching

Gates and weights live in `matching/filters.py`, `matching/score.py` and `matching/config.py`.
Reactions update the user's preference embedding in `shared/feedback.py`.

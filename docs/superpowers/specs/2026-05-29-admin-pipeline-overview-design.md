# Admin Pipeline Overview — Design

**Date:** 2026-05-29
**Status:** Approved (brainstorm), pending implementation plan

## Problem

The admin dashboard (`/admin`) shows only product-ratio KPIs (like/contact/mute rate,
days-to-success). It has no at-a-glance view of *pipeline health* — whether the
scrape → enrich → match machine is actually working.

This gap let a real failure sit unnoticed: prod ran 4 commits behind, the phone-extraction
rewrite was never deployed, and **0 of 989 active listings had a phone**. Nothing on the
dashboard surfaced it. The operator only found out when the contact button "did nothing".

## Goal

Add a lean **Pipeline** section to the existing `/admin` page that answers "is the machine
working?" in one glance, and would have screamed on the 0-phones failure class.

**Non-goals:** No proactive alerting (dashboard-only, decided in brainstorm). No new routes,
templates, or dependencies. No changes to the existing ratio KPIs.

## Decisions (from brainstorm)

- **Purpose:** Pipeline health / ops — catch breakage fast.
- **Alerting model:** Dashboard only. No beat task, no Telegram alert.
- **Delivery shape:** Enhance the existing `/admin` page (Shape A). Pipeline section sits
  *above* the existing ratio cards. One route, least code.
- **Signals chosen:** listing funnel counts, phone fill rate, enrich throughput + freshness.
  (Schema/deploy-head signal was considered and dropped.)

## Architecture

One new query function, co-located with the existing KPI queries; the existing page handler
calls it and passes the result to the existing template, which gains one new section.

```
GET /admin → require_admin → page_kpi(s):
    ratios   = like_rate / contact_rate / mute_rate / days_to_success   (existing, unchanged)
    pipeline = pipeline_health(s)                                       (new)
  → render admin_kpi.html  [ Pipeline section + existing KPI cards ]
```

### Component: `pipeline_health(session) -> dict`

**Location:** `apps/shared/kpi.py` (same module and style as `like_rate`, `contact_rate`).

**Returns:**

```python
{
  "funnel":     {"pending_enrich": int, "active": int, "dead": int},     # GROUP BY listings.state
  "phone_fill": {"with_phone": int, "active_total": int, "pct": float},  # active w/ contact_phones / active
  "throughput": {"enriched_1h": int, "enriched_24h": int},               # enriched_at >= now() - interval
  "freshness":  {"newest_listing_age_min": float | None,                 # now() - max(created_at)
                 "last_enrich_age_min":    float | None},                # now() - max(enriched_at)
}
```

**Query notes:**
- `funnel`: single `SELECT state, count(*) FROM listings GROUP BY state`. Missing states
  default to 0 (don't assume all three keys present in the result set).
- `phone_fill`: `with_phone` = active listings where `array_length(contact_phones, 1) > 0`;
  `active_total` = all active. `pct` = `round(100 * with_phone / active_total, 1)`,
  guarding division by zero (`active_total == 0 → pct = 0.0`).
- `throughput`: two counts over `enriched_at >= now() - interval '1 hour'` / `'24 hours'`.
- `freshness`: `max(created_at)` and `max(enriched_at)`; convert to age in minutes.
  Return `None` for either if the table is empty (no rows → `max` is NULL).

All columns confirmed to exist on `Listing` (`apps/shared/models.py`): `state`, `contact_phones`,
`enriched_at`, `created_at`.

### Component: `page_kpi` handler

**Location:** `apps/api/router_admin.py` (existing handler, line ~34).

Change: also call `pipeline_health(s)` and add the result to the template context. No change
to the existing ratio computation or to auth (`require_admin` unchanged).

### Component: `admin_kpi.html` Pipeline section

**Location:** `apps/api/templates/admin_kpi.html` (existing template).

New section rendered *above* the existing ratio cards, reusing the card CSS already defined
in `admin_base.html`. Four compact stat groups:

- **Funnel:** `pending_enrich N · active M · dead P`
- **Phone fill:** `X / M active phoned (Y%)` — visually red-tinted when `pct == 0`
  (the today's-failure signal).
- **Throughput:** `enriched: A last 1h · B last 24h`
- **Freshness:** `newest listing Nm ago · last enrich Mm ago` (show `—` when age is `None`).

## Data Flow

No new data sources. All reads are aggregate queries over the existing `listings` table,
issued within the request handler's existing session scope.

## Error Handling

- Empty table: `freshness` ages return `None`, rendered as `—`. `phone_fill.pct` guards
  zero division and returns `0.0`.
- The page is read-only; no writes, no state transitions, no new failure modes.
- Auth is unchanged (`require_admin` cookie check).

## Testing

Unit test `pipeline_health` against a seeded session (follows the existing `tests/` pattern
for KPI functions):

- Seed listings across states (`pending_enrich`, `active`, `dead`), some with `contact_phones`,
  some without, with `enriched_at` / `created_at` set at controlled timestamps.
- Assert `funnel` counts match seeded distribution (incl. a state with 0 rows → key present, value 0).
- Assert `phone_fill.with_phone`, `active_total`, and `pct` (incl. the `active_total == 0 → 0.0` guard).
- Assert `throughput.enriched_1h` / `enriched_24h` respect the time windows.
- Assert `freshness` ages are computed, and return `None` on an empty table.

## Lean Guarantees

~1 query function + 1 template section + 1 unit test. Zero new routes, template files,
dependencies, or beat tasks. The existing ratio KPIs are untouched.

# Scout — Architecture Map

> Generated 2026-05-29 from code (`apps/`). Mermaid renders in GitHub, VS Code (Markdown Preview Mermaid Support), and Obsidian.
> ⚠️ markers flag **invariant holes** — places where the design trusts data it has not verified. These are the root-cause class behind the recent whack-a-mole bugs.

---

## 1. Container view (services + externals)

```mermaid
flowchart TB
    user([Telegram User]):::actor

    subgraph ext[External services]
        olx[OLX.uz<br/>+ CloudFront bot-guard<br/>+ friction.olxgroup.com JWT]:::ext
        yandex[Yandex Geocode + Routing]:::ext
        gemini[Gemini / Vertex AI<br/>translate · classify · embed]:::ext
        groq[Groq<br/>LLM fallback]:::ext
        cbu[CBU<br/>USD→UZS rate]:::ext
    end

    subgraph host[Scout host - docker compose]
        nginx[nginx<br/>:80/:443 reverse proxy]:::svc
        bot[bot<br/>aiogram webhook :8080]:::svc
        api[api<br/>FastAPI :8000 health + /admin]:::svc
        worker[worker<br/>Celery concurrency=1<br/>+ Xvfb headed Chromium]:::svc
        beat[beat<br/>Celery scheduler]:::svc
        pg[(postgres<br/>pgvector :5433<br/>3072-d embeddings)]:::store
        redis[(redis :6380<br/>Celery broker + FSM)]:::store
    end

    user <-->|webhook| nginx
    nginx --> bot
    nginx --> api
    bot <--> redis
    bot --> pg
    worker <--> redis
    beat --> redis
    worker --> pg
    api --> pg
    worker -->|scrape + phone reveal| olx
    worker --> yandex
    worker --> gemini
    worker --> groq
    worker --> cbu

    classDef actor fill:#2b6cb0,color:#fff,stroke:#1a365d;
    classDef ext fill:#d69e2e,color:#000,stroke:#744210;
    classDef svc fill:#2f855a,color:#fff,stroke:#22543d;
    classDef store fill:#6b46c1,color:#fff,stroke:#322659;
```

---

## 2. Pipeline data flow (the core machine)

```mermaid
flowchart LR
    olx[OLX list page]:::ext

    olx -->|scrape.olx.category<br/>every 30 min| L0

    subgraph scrape[scrape task]
        L0[Create Listing<br/>title+price skeleton<br/><b>state = PENDING_ENRICH</b>]:::pending
    end

    L0 -->|enrich.listings.pending<br/>every 60s| EN

    subgraph EN[enrich task — one Playwright detail fetch owns it all]
        E0[detail fetch + reveal-click] --> E1[translate→ru]
        E1 --> E2[currency→price_uzs]
        E2 --> E3[LLM classify<br/>search_type·rooms·role·furnish…]
        E3 --> E4[images + pHash]
        E4 --> E5[geocode→lat/lng]
        E5 --> E6[phones: reveal ∪ text-scrape]
        E6 --> E7[risk score + suppress]
        E7 --> E8[dedup → canonical_listing_id]
        E8 --> E9[embed 3072-d]
        E9 --> FLIP[<b>state = ACTIVE</b>]:::active
    end

    FLIP -->|match.fanout.listing| MF

    subgraph MF[match fanout — per listing]
        G1{state==ACTIVE<br/>not suppressed<br/>not canonical}
        G2[SQL hard filters<br/>→ candidate users]
        G3[Python soft filters]
        G4[7-component score]
        G5{score ≥ INSERT_THRESHOLD}
        G1 --> G2 --> G3 --> G4 --> G5
        G5 -->|yes| M0[Match<br/><b>state = PENDING</b>]:::pending
    end

    M0 -->|score ≥ user.top_1pct_threshold<br/>& not cold-start| INST[match.alert.instant]
    M0 -->|all matches| DIG[digest.send.daily<br/>09:00 Tashkent, top 8]

    INST --> TG[Telegram card]:::actor
    DIG --> TG
    TG -->|👍 👎 📞| FB[feedback:<br/>update pref embedding<br/>+ KPI chase]
    FB --> pg[(Listing/User/Match/Event)]:::store

    classDef ext fill:#d69e2e,color:#000;
    classDef pending fill:#dd6b20,color:#fff;
    classDef active fill:#2f855a,color:#fff;
    classDef actor fill:#2b6cb0,color:#fff;
    classDef store fill:#6b46c1,color:#fff;
```

---

## 3. State machines

### 3.1 ListingState — `apps/shared/enums.py:11`

```mermaid
stateDiagram-v2
    [*] --> PENDING_ENRICH: scrape creates skeleton
    PENDING_ENRICH --> PENDING_ENRICH: detail fetch BLOCKED (CloudFront)<br/>stays pending, retried next cycle
    PENDING_ENRICH --> ACTIVE: enrich completes (enrich.py:187)
    ACTIVE --> DEAD: recheck finds listing gone (03:00 UTC)
    DEAD --> [*]: purge.listings.dead (04:30 UTC)

    note right of ACTIVE
        ⚠️ HOLE: the flip to ACTIVE (enrich.py:187)
        runs UNCONDITIONALLY. No check that
        contact_phones, price_uzs, or area exist.
        An empty-phone listing becomes ACTIVE and
        is matched → "Номер не найден" on Contact.
    end note
```

Only **3** states. (CLAUDE.md mentions `ENRICHED` — that is stale doc; code goes straight to `ACTIVE`.)

### 3.2 UserState — `apps/shared/enums.py:42`

```mermaid
stateDiagram-v2
    [*] --> ONBOARDING: /start
    ONBOARDING --> ACTIVE: profile built + welcome batch
    ACTIVE --> PAUSED: /pause
    PAUSED --> ACTIVE: /resume or paused_until elapsed
    ACTIVE --> SUCCESS: user found a place (rented)
    ACTIVE --> DELETED: /stop
    PAUSED --> DELETED: /stop
    SUCCESS --> [*]
    DELETED --> [*]
```

### 3.3 MatchState — `apps/shared/enums.py:50`

```mermaid
stateDiagram-v2
    [*] --> PENDING: fanout inserts (score ≥ INSERT_THRESHOLD)
    PENDING --> SENT: delivered (instant / digest / welcome)
    PENDING --> DEAD: listing went DEAD (match.cleanup.dead)
    SENT --> LIKED: 👍
    SENT --> DISLIKED: 👎
    SENT --> CONTACTED: 📞
    LIKED --> CONTACTED: 📞
    CONTACTED --> RENTED: KPI chase confirms rented
    LIKED --> [*]
    DISLIKED --> [*]
    RENTED --> [*]
    DEAD --> [*]
```

---

## 4. Matching rules (the gate chain)

A `(user, listing)` pair becomes a delivered match only if it passes **every** gate, in order:

| # | Gate | Where | Rule |
|---|------|-------|------|
| 1 | Listing eligible | `match.py:33-38` | `state==ACTIVE` AND `not suppressed` AND `canonical_listing_id is None` |
| 2 | Search-type compat | `filters.py:10-53` | `SEARCH_TYPE_COMPAT[user.search_type]` contains listing type |
| 3 | Budget MUST | `filters.py:56-63` | unless axis=NICE: `budget_min ≤ price_uzs ≤ budget_max` |
| 4 | Agent filter | `filters.py:66-67` | if listing poster=AGENT, user must allow `agents_ok` |
| 5 | Seen set | `filters.py:70-71` | listing.id not in `user.seen_set` |
| 6 | Distrust set | `filters.py:74-75` | listing.phone_hash not in `user.distrust_set` |
| 7 | Rooms MUST | `filters.py:86-88` | if axis=MUST: `listing.rooms == user.rooms` |
| 8 | Area MUST | `filters.py:91-97` | if axis=MUST: area/location match; negative mask always applied |
| 9 | Dealbreakers | `filters.py:100-111` | structured (`no_first_floor`/`no_shared_bathroom`/`must_have_parking`) + keyword |
| 10 | Gender compat | `filters.py:114-117` | for shared/roommate searches |
| 11 | Score threshold | `match.py:55` | `score ≥ INSERT_THRESHOLD` |

**Instant-alert extra gates** (`match.py:76-115`): `score ≥ user.top_1pct_threshold` · not cold-start · not quiet hours · under `INSTANT_DAILY_CAP`/day.

### 7-component score — `apps/shared/matching/score.py`
```
score = 0.35·cosine(pref, listing) + 0.20·budget + 0.15·commute
      + 0.10·freshness + 0.10·source_rep + 0.05·axis_bonus − 0.05·risk
```

> ⚠️ **HOLE: no contact-reachability gate.** None of gates 1–11 check `contact_phones != []`. A listing with no extractable phone passes the whole chain, gets delivered, and dead-ends at the Contact button. Same exposure for `price_uzs is None` and `area is None` (gates skip them rather than reject).

---

## 5. Scheduled tasks — `apps/workers/celery_app.py:41`

| Task | Schedule (UTC) | Purpose |
|------|----------------|---------|
| `scrape.olx.category` | every 30 min | harvest OLX list pages → PENDING_ENRICH skeletons |
| `enrich.listings.pending` | every 60 s | enrich up to 50 pending → ACTIVE |
| `recheck.listings.active` | 03:00 daily | ACTIVE listing gone from OLX → DEAD |
| `match.cleanup.dead` | 04:45 daily | PENDING matches of DEAD listings → DEAD |
| `digest.send.daily` | 04:00 (09:00 Tashkent) | top 8 PENDING matches per active user |
| `purge.listings.dead` | 04:30 daily | drop DEAD listing bodies |
| `match.threshold.recompute` | 05:00 daily | per-user `top_1pct_threshold` (reaction p99 → personal → global → bootstrap) |
| `kpi.chase.48h.run` / `kpi.chase.5d.run` | every 10 min | post-contact follow-ups |
| `kpi.weekly.checkin.send` | Sun 13:00 | weekly check-in |
| `kpi.maintenance.purge_inactive` | 02:00 daily | purge inactive users |

---

## 6. Invariants — stated vs actually enforced

| Invariant the product needs | Enforced? | Where it should live |
|------------------------------|-----------|----------------------|
| A delivered listing has a contact path | ✅ yes | `source_url` is NOT NULL — always a valid deep-link; phone is a bonus, not required (OLX blocks server-side reveal, see §7) |
| A delivered listing has a price | ✅ yes | `is_deliverable` gate (`enrich.py`) |
| A delivered listing has an area/location | ✅ yes | `is_deliverable` gate (`enrich.py`) |
| A blocked fetch never enriches an empty skeleton | ✅ yes | `enrich.py:44-48` |
| ACTIVE only after real detail data | ✅ intended, but ⚠️ "real" doesn't include phone | `enrich.py:44-48` |
| One match row per (user, listing) | ✅ yes | `uq_matches_user_listing` + fanout idempotency `match.py:43-49` |
| Dead listings stop being matched | ✅ yes | `match.cleanup.dead` + gate 1 |

### The core fix (consolidation, per CLAUDE.md) — IMPLEMENTED 2026-05-29
One listing-completeness predicate — `is_deliverable(listing)` in `enrich.py` — is the **sole owner** of the `ACTIVE` flip:

```
ACTIVE requires: price_uzs is not None  AND  area is not None
otherwise → DEAD   (page already loaded, so the gap won't close on retry)
```

Phone is intentionally **not** required: OLX blocks server-side reveal (§7), so
requiring it would DEAD most listings. The contact path is guaranteed by
`source_url` instead. This closes the bug class at the state boundary rather
than patching each symptom downstream.

---

## 7. Phone reveal — current mechanism & the real gate

```mermaid
sequenceDiagram
    participant E as enrich task
    participant B as Playwright (headed/xvfb)
    participant CF as CloudFront
    participant OLX as OLX page
    participant FR as friction.olxgroup.com

    E->>B: DetailFetcher.fetch(url)
    B->>CF: GET olx.uz home (warm-up)
    CF-->>B: cookies OR 403 block page
    B->>OLX: GET listing
    B->>OLX: click "show phone"
    OLX->>FR: mint friction-token (JWT, action=reveal_phone_number)
    FR-->>OLX: token (⏱ 15s TTL)
    OLX->>OLX: GET /api/v1/offers/{id}/limited-phones/<br/>headers: friction-token, x-fingerprint, x-device-id
    OLX-->>B: phone JSON → button text
    B-->>E: revealed_phone (or None on any failure)
```

**The blocker is the `friction-token`** — RS256 JWT, 15-second TTL, minted server-side by `friction.olxgroup.com` on click. Can't be forged.

**Proven dead end (2026-05-29 live capture):** clicking reveal from our automated browser triggers `POST friction.olxgroup.com/challenge`, which returns `{"challenge":{"type":"blocked"}}` — OLX's anti-bot blocks the reveal for datacenter-IP/automation. No token is minted, so the `limited-phones` GET never fires. Calling the API directly is therefore impossible (it needs a token the blocked challenge won't issue). The 13 prior fixes beat CloudFront at the *page* level but were never going to beat this *separate* anti-bot at the *reveal* level.

**Decision → deep-link contact model.** Scout no longer attempts server-side phone reveal. Every match card carries a one-tap `🔗 Открыть на OLX` button (`source_url`). When a phone was extractable from the description text we show it; otherwise the user opens the ad and reveals the number on their own device/session (where friction passes). Contact never dead-ends. See `keyboards.match_actions_kb` / `olx_link_kb` and `handlers/match_callbacks.on_contact`.

---

## 8. Module → responsibility (ownership map)

| Module | Owns |
|--------|------|
| `apps/workers/tasks/scrape.py` | OLX list harvest → skeleton listings |
| `apps/workers/tasks/enrich.py` | the entire PENDING→ACTIVE transform + the (broken) completeness gate |
| `apps/shared/scraping/playwright_detail.py` | detail fetch + phone reveal (CloudFront war) |
| `apps/shared/enrichment/*` | translate · classify · embed · images · currency · risk |
| `apps/shared/dedup/tiered.py` | 4-tier dedup → canonical pointer |
| `apps/shared/matching/filters.py` | hard (SQL) + soft (Python) gates |
| `apps/shared/matching/score.py` | 7-component score |
| `apps/workers/tasks/match.py` | fanout · instant alert · threshold · dead cleanup · welcome |
| `apps/workers/tasks/digest.py` | daily top-8 digest |
| `apps/workers/tasks/{kpi,recheck,purge}.py` | KPI chases · liveness recheck · purge |
| `apps/bot/handlers/*` | onboarding FSM · match callbacks · commands · settings |
| `apps/shared/feedback.py` | reaction → preference-embedding update |
```

# Graph Report - .  (2026-05-29)

## Corpus Check
- 157 files · ~146,238 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 1015 nodes · 2380 edges · 69 communities (63 shown, 6 thin omitted)
- Extraction: 93% EXTRACTED · 7% INFERRED · 0% AMBIGUOUS · INFERRED: 172 edges (avg confidence: 0.64)
- Token cost: 0 input · 655,539 output

## Community Hubs (Navigation)
- [[_COMMUNITY_Match Reason Formatting|Match Reason Formatting]]
- [[_COMMUNITY_Onboarding FSM Handlers|Onboarding FSM Handlers]]
- [[_COMMUNITY_Enrichment & Dedup|Enrichment & Dedup]]
- [[_COMMUNITY_Deployment & Architecture|Deployment & Architecture]]
- [[_COMMUNITY_Geo Routing & Scoring|Geo Routing & Scoring]]
- [[_COMMUNITY_Admin Panel & KPI Callbacks|Admin Panel & KPI Callbacks]]
- [[_COMMUNITY_OLX Scraping & Parsing|OLX Scraping & Parsing]]
- [[_COMMUNITY_Bot Commands|Bot Commands]]
- [[_COMMUNITY_Settings & Embeddings|Settings & Embeddings]]
- [[_COMMUNITY_Image & Browser Scraping|Image & Browser Scraping]]
- [[_COMMUNITY_Preference Learning|Preference Learning]]
- [[_COMMUNITY_ORM Models & Filters|ORM Models & Filters]]
- [[_COMMUNITY_Matching Design Spec|Matching Design Spec]]
- [[_COMMUNITY_Match Action Callbacks|Match Action Callbacks]]
- [[_COMMUNITY_Inline Keyboards|Inline Keyboards]]
- [[_COMMUNITY_Cold-Start Picker|Cold-Start Picker]]
- [[_COMMUNITY_Currency & Risk Scoring|Currency & Risk Scoring]]
- [[_COMMUNITY_KPI Dashboard Queries|KPI Dashboard Queries]]
- [[_COMMUNITY_Soft Match Filters|Soft Match Filters]]
- [[_COMMUNITY_E2E Pipeline Fixtures|E2E Pipeline Fixtures]]
- [[_COMMUNITY_Match Model & Threshold|Match Model & Threshold]]
- [[_COMMUNITY_Digest & Match Fanout|Digest & Match Fanout]]
- [[_COMMUNITY_Language & Translation|Language & Translation]]
- [[_COMMUNITY_KPI Task Tests|KPI Task Tests]]
- [[_COMMUNITY_Welcome Batch Task|Welcome Batch Task]]
- [[_COMMUNITY_Digest Task Tests|Digest Task Tests]]
- [[_COMMUNITY_Listing Classification Fields|Listing Classification Fields]]
- [[_COMMUNITY_Match Cleanup Task|Match Cleanup Task]]
- [[_COMMUNITY_Match Fanout Tests|Match Fanout Tests]]
- [[_COMMUNITY_User & Event Models|User & Event Models]]
- [[_COMMUNITY_App Config|App Config]]
- [[_COMMUNITY_Bot Entrypoint & Errors|Bot Entrypoint & Errors]]
- [[_COMMUNITY_Bot Message Strings|Bot Message Strings]]
- [[_COMMUNITY_Matching Weights Config|Matching Weights Config]]
- [[_COMMUNITY_Sample Image Fixture|Sample Image Fixture]]
- [[_COMMUNITY_Admin Panel Design|Admin Panel Design]]
- [[_COMMUNITY_Onboarding Design|Onboarding Design]]
- [[_COMMUNITY_Image pHash|Image pHash]]
- [[_COMMUNITY_Gemini JSON Call|Gemini JSON Call]]
- [[_COMMUNITY_Cosine Component|Cosine Component]]
- [[_COMMUNITY_Risk Penalty Component|Risk Penalty Component]]
- [[_COMMUNITY_Plan 34 Boundary|Plan 3/4 Boundary]]

## God Nodes (most connected - your core abstractions)
1. `User` - 67 edges
2. `session_scope()` - 66 edges
3. `Match` - 65 edges
4. `Listing` - 53 edges
5. `Event` - 46 edges
6. `Base` - 40 edges
7. `UserState` - 39 edges
8. `MatchState` - 35 edges
9. `ListingState` - 27 edges
10. `score_listing_for_user()` - 26 edges

## Surprising Connections (you probably didn't know these)
- `Cold-start gate + stratified picker` --conceptually_related_to--> `digest_send_for_user()`  [INFERRED]
  docs/superpowers/plans/2026-05-11-plan-3-matching.md → apps/workers/tasks/digest.py
- `7-component scoring formula` --conceptually_related_to--> `match_fanout_listing()`  [INFERRED]
  docs/superpowers/plans/2026-05-11-plan-3-matching.md → apps/workers/tasks/match.py
- `Welcome batch (retroactive 5-match)` --conceptually_related_to--> `match_welcome_for_user()`  [INFERRED]
  docs/superpowers/plans/2026-05-20-welcome-digest-plan.md → apps/workers/tasks/match.py
- `Two-tier scraping (httpx + Playwright)` --conceptually_related_to--> `scrape_olx_category()`  [INFERRED]
  docs/superpowers/plans/2026-05-10-plan-1-foundation-ingestion.md → apps/workers/tasks/scrape.py
- `48h/5d KPI chase loop` --conceptually_related_to--> `kpi_chase_48h_run()`  [INFERRED]
  docs/superpowers/plans/2026-05-12-plan-4-feedback-kpi.md → apps/workers/tasks/kpi.py

## Hyperedges (group relationships)
- **Celery light/heavy worker split sharing Redis broker** — service_worker, service_worker_heavy, service_beat, service_redis [INFERRED 0.85]
- **Discovery to move-in feedback loop** — enrichment_pipeline, match_fanout, preference_learning, kpi_chase_funnel [INFERRED 0.85]
- **Admin dashboard render flow (handler -> Jinja base -> data table)** — router_admin_page_users, templates_admin_base, templates_admin_users, table_users [INFERRED 0.85]
- **Onboarding FSM conversation flow** — bot_states_onboarding, handlers_onboarding_cb_start, handlers_onboarding_cb_axis_priority, handlers_onboarding_trigger_done, handlers_onboarding_build_profile_async [INFERRED 0.85]
- **Match reaction to preference update loop** — handlers_match_callbacks_on_like, handlers_match_callbacks_on_dislike_reason, handlers_match_callbacks_on_contact, shared_feedback_apply_like, shared_models_user [INFERRED 0.85]
- **KPI chase + check-in funnel** — handlers_kpi_callbacks_on_chase_48h_yes, handlers_kpi_callbacks_on_chase_5d_yes, shared_models_match, shared_enums_userstate, shared_kpi_contact_rate [INFERRED 0.75]
- **LLM enrichment pipeline order** — enrichment_translate_ensure_ru, enrichment_classify_classify_listing, enrichment_embed_embed_listing, enrichment_risk_compute_risk [INFERRED 0.85]
- **Seven-component matching score** — matching_score_cosine, matching_score_budget_score, matching_score_commute_score, matching_score_freshness_score, matching_score_source_rep, matching_score_axis_bonus, matching_score_risk_penalty [INFERRED 0.95]
- **Match fanout: hard filter to soft filter to score** — matching_filters_sql_filter_candidates, matching_filters_python_filter_pass, matching_score_score_listing_for_user [INFERRED 0.85]
- **Scrape→Enrich→Match→Digest pipeline** — tasks_scrape_scrape_olx_category, tasks_enrich_enrich_listing, tasks_match_match_fanout_listing, tasks_digest_digest_send_for_user [INFERRED 0.85]
- **KPI chase + check-in lifecycle** — tasks_kpi_kpi_chase_48h_run, tasks_kpi_kpi_chase_5d_run, tasks_kpi_kpi_weekly_checkin_send, tasks_kpi_kpi_maintenance_purge_inactive [INFERRED 0.75]
- **Instant alert + threshold recompute flow** — tasks_match_match_fanout_listing, tasks_match_match_alert_instant, tasks_match_match_threshold_recompute [INFERRED 0.85]
- **Scout Matching & Delivery Subsystem Design** — specs_2026_05_10_apt_hunter_design, specs_2026_05_11_plan_3_matching_design, specs_2026_05_20_welcome_digest_design [INFERRED 0.85]
- **E2E Enrichment Pipeline Test + Fixtures** — integration_test_e2e_pipeline, fixtures_gemini_classify_owner, fixtures_yandex_geocode_yunusabad, fixtures_olx_detail_owner [INFERRED 0.90]
- **Matching Scoring Test Suite** — unit_test_scoring, unit_test_matching_config, shared_matching_score, shared_matching_config [INFERRED 0.80]
- **KPI subsystem tests** — unit_test_kpi_tasks_test_kpi_chase_48h_sends_and_marks_done, unit_test_kpi_queries_test_like_rate_correct, unit_test_beat_schedule_plan4_test_kpi_chase_48h_in_schedule [INFERRED 0.85]
- **OLX scraping subsystem tests** — unit_test_olx_client_test_fetch_list_returns_html_and_marks_success, unit_test_olx_parser_list_test_parse_list_extracts_at_least_one_card, unit_test_olx_parser_detail_test_parse_detail_owner, unit_test_health_monitor_test_window_records_outcomes [INFERRED 0.85]
- **Feedback dislike-handling tests** — unit_test_feedback_test_apply_dislike_expensive_tightens_budget, unit_test_feedback_test_apply_dislike_area_adds_to_mask, unit_test_feedback_test_apply_dislike_fishy_adds_phone_hash, unit_test_feedback_test_apply_dislike_seen_adds_listing_id [INFERRED 0.85]
- **Onboarding FSM flow tests** — unit_test_onboarding_flow_test_start_sends_welcome, unit_test_onboarding_flow_test_search_type_whole_apt_skips_gender, unit_test_onboarding_flow_test_budget_preset_stored, unit_test_onboarding_flow_test_commute_origin_text_geocodes_and_advances, unit_test_onboarding_flow_test_axis_priority_iterates_then_stays, unit_test_onboarding_flow_test_onboarding_triggers_welcome_task [INFERRED 0.85]
- **KPI chase/check-in callback tests** — unit_test_kpi_callbacks_test_chase_48h_yes_sets_contacted_and_schedules_5d, unit_test_kpi_callbacks_test_chase_48h_no_writes_event, unit_test_kpi_callbacks_test_chase_5d_yes_marks_rented_and_user_success, unit_test_kpi_callbacks_test_weekly_found_marks_success, unit_test_kpi_callbacks_test_rented_pause_sets_user_paused [INFERRED 0.85]
- **Matching filter tests** — unit_test_filters_test_python_filter_rooms_mismatch_drops, unit_test_filters_test_python_filter_dealbreaker_first_floor_drops, unit_test_filters_test_sql_filter_drops_paused_user, unit_test_filters_test_sql_filter_budget_must_drops_out_of_range [INFERRED 0.85]

## Communities (69 total, 6 thin omitted)

### Community 0 - "Match Reason Formatting"
Cohesion: 0.06
Nodes (66): chase_48h_kb(), chase_5d_kb(), weekly_checkin_kb(), age_human(), build_reasons(), format_uzs(), Templated reason strings for match messages.  Reasons are computed once at fanou, Carrier for facts the reason builder needs but the listing alone     doesn't exp (+58 more)

### Community 1 - "Onboarding FSM Handlers"
Cohesion: 0.08
Nodes (59): _flush, _track, Onboarding, Settings, GeocodeResult, cb_agent_filter(), cb_area_custom(), cb_area_done() (+51 more)

### Community 2 - "Enrichment & Dedup"
Cohesion: 0.06
Nodes (50): dedup_decide(), find_canonical_for(), _normalize_address(), Return an existing Listing that should be the canonical for `candidate`, or None, Sets candidate.canonical_listing_id if a canonical is found. Returns the canonic, classify_listing(), Enrichment pipeline (lang→translate→classify→embed), Plan 1: Foundation + Ingestion (+42 more)

### Community 3 - "Deployment & Architecture"
Cohesion: 0.05
Nodes (46): Alembic env.py, FastAPI app, health(), Cold-start Stratified Picks, Daily Digest (top 8), Docker Compose Base Stack, Docker Compose Prod Overrides, Enrichment Pipeline (+38 more)

### Community 4 - "Geo Routing & Scoring"
Cohesion: 0.08
Nodes (48): _total_duration_seconds, _coerce_seconds(), geocode(), _haversine_minutes(), _in_uzbekistan(), _normalize_query(), Total trip duration in seconds from a Yandex Router /v2/route response.      The, Return travel time in minutes using Yandex Routing API, haversine fallback. (+40 more)

### Community 5 - "Admin Panel & KPI Callbacks"
Cohesion: 0.10
Nodes (42): action_delete(), action_pause(), action_resume(), action_suppress(), page_kpi(), page_listings(), page_scrape(), page_users() (+34 more)

### Community 6 - "OLX Scraping & Parsing"
Cohesion: 0.07
Nodes (37): HealthWindow, DetailPage dataclass, ListCard dataclass, DetailPage, _detect_currency(), _extract_floor_pair(), _extract_int(), _first_direct_text() (+29 more)

### Community 7 - "Bot Commands"
Cohesion: 0.08
Nodes (40): cb_delete_yes, cb_reonboard_yes, cmd_delete, cmd_help, cmd_pause, cmd_resume, require_active_user, cmd_start (+32 more)

### Community 8 - "Settings & Embeddings"
Cohesion: 0.07
Nodes (26): build_listing_embedding_text(), build_user_pref_text(), embed_listing(), _build_profile_async, _build_profile_async(), cb_settings_area_done(), cb_settings_budget(), cb_settings_commute_mode() (+18 more)

### Community 9 - "Image & Browser Scraping"
Cohesion: 0.08
Nodes (20): compute_phash(), download_and_phash(), featureMember, response, GeoObjectCollection, test_reveal_phone_live(), _ensure_furnishing_mix(), Headed-under-xvfb defeats CloudFront fingerprinting (+12 more)

### Community 10 - "Preference Learning"
Cohesion: 0.15
Nodes (36): Preference Embedding Learning, apply_contact(), apply_dislike, apply_dislike_area(), apply_dislike_expensive(), apply_dislike_fishy(), apply_dislike_generic(), apply_dislike_seen() (+28 more)

### Community 11 - "ORM Models & Filters"
Cohesion: 0.23
Nodes (24): DeclarativeBase, _run_upsert(), test_enrich_one_full_pipeline(), test_insert_and_query_listing(), Hard filters: SQL-side cheap pruning + Python-side per-listing checks., BathroomType, DeliveredVia, GenderConstraint (+16 more)

### Community 12 - "Matching Design Spec"
Cohesion: 0.07
Nodes (28): matching/config.py, matching/score.py, scraping/playwright_phone.py (PhoneRevealer), Scout MVP Design Spec, Cold-Start Calibration Digest, Daily 09:00 Digest, Four-Tier Deduplication Cascade, Per-Reason Feedback Routing Math (+20 more)

### Community 13 - "Match Action Callbacks"
Cohesion: 0.22
Nodes (28): on_contact(), on_dislike_open(), on_dislike_reason(), on_like(), _owns_match(), Match action button handlers — state transitions + ML feedback (Plan 4)., Return (match, user) if the Telegram user owns the match, else (None, None)., _make_cb() (+20 more)

### Community 14 - "Inline Keyboards"
Cohesion: 0.10
Nodes (14): areas_kb(), axis_priority_kb(), confirm_kb(), dealbreakers_kb(), dislike_reasons_kb(), search_type_kb(), start_kb(), test_areas_kb_toggles_checkmark() (+6 more)

### Community 15 - "Cold-Start Picker"
Cohesion: 0.18
Nodes (23): _reset_user_prefs(), _ensure_areas(), is_cold_start(), _quartile_buckets(), Cold-start detection and stratified digest picker.  A user is in cold-start whil, Split items into 4 buckets by price_uzs quartile (inclusive lower).      Returns, Pick up to k matches with quartile / area / furnishing diversity.      Inputs:, stratified_pick() (+15 more)

### Community 16 - "Currency & Risk Scoring"
Cohesion: 0.16
Nodes (19): convert_to_uzs(), fetch_cbu_usd_to_uzs(), parse_price_text(), Fetch and cache today's CBU USD->UZS rate. Returns rate., compute_risk(), convert_to_uzs, fetch_cbu_rate, parse_price_text (+11 more)

### Community 17 - "KPI Dashboard Queries"
Cohesion: 0.18
Nodes (19): contact_rate(), days_to_success(), like_rate(), mute_rate(), KPI dashboard queries. All functions accept a SQLAlchemy Session and return scal, Fraction of matches created in the window that were liked, contacted, or rented., Fraction of matches created in the window that resulted in contact or rent., Median days from user creation to success_at (users who found an apartment). (+11 more)

### Community 18 - "Soft Match Filters"
Cohesion: 0.27
Nodes (20): _area_match(), python_filter_pass(), Per-listing Python filters that SQL can't cheaply do.      Returns True if the (, SEARCH_TYPE_COMPAT, _Listing, test_python_filter_area_must_drops_when_tuman_mismatch_and_no_substring(), test_python_filter_area_must_passes_on_tuman(), test_python_filter_area_must_passes_via_substring() (+12 more)

### Community 19 - "E2E Pipeline Fixtures"
Cohesion: 0.11
Nodes (16): bot/handlers/match_callbacks.py, cbu_rate.json fixture, gemini_classify_owner.json fixture, olx_detail_agent.html fixture, olx_detail_owner.html fixture, olx_list_long_term.html fixture, yandex_geocode_yunusabad.json fixture, shared/models.py (+8 more)

### Community 20 - "Match Model & Threshold"
Cohesion: 0.19
Nodes (17): DeliveredVia, MatchState, Match, Match, test_delivered_via_enum_values(), test_match_create_minimal(), test_match_state_enum_values(), test_match_table_exists() (+9 more)

### Community 21 - "Digest & Match Fanout"
Cohesion: 0.23
Nodes (14): match_actions_kb(), SQL-level cheap filters. Returns active User rows that could     plausibly match, sql_filter_candidates(), Welcome Digest Plan, Welcome batch (retroactive 5-match), send_match_message(), digest_send_for_user(), Daily 09:00 Tashkent digest sender.  Beat fires digest.send.daily once at 04:00 (+6 more)

### Community 22 - "Language & Translation"
Cohesion: 0.23
Nodes (11): detect_language(), Returns one of: 'ru', 'uz-latn', 'uz-cyrl', 'unknown'., ensure_ru(), detect_language, test_detects_russian(), test_detects_uzbek_cyrillic(), test_detects_uzbek_latin(), test_short_text_falls_back_to_unknown_or_ru() (+3 more)

### Community 23 - "KPI Task Tests"
Cohesion: 0.25
Nodes (14): _clean_tables(), _match(), Truncate all tables after each test so committed rows don't bleed., test_kpi_chase_48h_sends_and_marks_done(), test_kpi_chase_48h_skips_inactive_user(), test_kpi_chase_48h_skips_not_yet_due(), test_kpi_chase_5d_sends_to_contacted_match(), test_kpi_purge_inactive_deletes_old_users() (+6 more)

### Community 24 - "Welcome Batch Task"
Cohesion: 0.35
Nodes (12): _run_upsert, test_onboarding_triggers_welcome_task(), _listing(), test_welcome_idempotent_skips_existing_matches(), test_welcome_logs_events(), test_welcome_marks_delivered_via_welcome(), test_welcome_sends_top_5_and_closing(), test_welcome_skips_inactive_user() (+4 more)

### Community 25 - "Digest Task Tests"
Cohesion: 0.42
Nodes (9): _clean_tables(), _listing(), Truncate all tables after each test so committed rows don't bleed into other tes, test_digest_filters_dead_listings(), test_digest_sends_top_k_for_warm_user(), test_digest_skips_when_no_pending(), test_digest_uses_stratifier_for_cold_user(), _user() (+1 more)

### Community 26 - "Listing Classification Fields"
Cohesion: 0.20
Nodes (9): agent_fee_text, bathroom_type, gender_constraint, has_parking, is_first_floor, is_furnished, poster_role, search_type (+1 more)

### Community 27 - "Match Cleanup Task"
Cohesion: 0.36
Nodes (7): _listing(), Tests for match_cleanup_dead task.  Each test begins with a clean slate (all mat, Delete all match rows before each test to avoid cross-test bleed., test_cleanup_marks_dead_listing_matches_dead(), test_cleanup_skips_non_pending_matches(), wipe_matches(), match_cleanup_dead

### Community 28 - "Match Fanout Tests"
Cohesion: 0.64
Nodes (7): _listing(), test_fanout_inserts_matches_for_eligible_users(), test_fanout_respects_insert_threshold(), test_fanout_skips_canonical_pointer(), test_fanout_skips_suppressed_listing(), _user(), match_fanout_listing

### Community 29 - "User & Event Models"
Cohesion: 0.36
Nodes (7): Event, User, test_event_create(), test_event_table_exists(), test_user_create_minimal(), test_user_table_exists(), test_user_tg_user_id_unique()

### Community 30 - "App Config"
Cohesion: 0.38
Nodes (4): BaseSettings, Settings, test_settings_loads_from_env(), test_telegram_fields_present()

### Community 31 - "Bot Entrypoint & Errors"
Cohesion: 0.29
Nodes (3): on_error(), Last-resort handler so an unhandled exception never leaves the user     in silen, Bot message strings (RU)

### Community 32 - "Bot Message Strings"
Cohesion: 0.40
Nodes (4): ONBOARDING_DONE, welcome_batch_closing(), test_onboarding_done_mentions_first_matches(), test_welcome_batch_closing_includes_count()

### Community 35 - "Sample Image Fixture"
Cohesion: 0.50
Nodes (4): Fjord and Mountain Valley, Sample Fixture: Fjord Landscape Photo, Image-Processing / pHash Test Fixture, Rocky Mountain Peak Foreground

### Community 36 - "Admin Panel Design"
Cohesion: 0.67
Nodes (4): Admin Panel + Onboarding Cleanup Plan, FastAPI admin panel (token cookie auth), Admin Panel + Onboarding Cleanup Design Spec, _track/_flush onboarding message cleanup

### Community 42 - "Onboarding Design"
Cohesion: 0.67
Nodes (3): Onboarding FSM (17 states), Plan 2: Bot Onboarding, Onboarding UX Fixes

## Knowledge Gaps
- **69 isolated node(s):** `deploy.sh script`, `search_type`, `gender_constraint`, `is_furnished`, `has_parking` (+64 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **6 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `session_scope()` connect `Admin Panel & KPI Callbacks` to `Match Reason Formatting`, `Onboarding FSM Handlers`, `Enrichment & Dedup`, `Geo Routing & Scoring`, `OLX Scraping & Parsing`, `Bot Commands`, `Settings & Embeddings`, `ORM Models & Filters`, `Match Action Callbacks`, `Cold-Start Picker`, `Currency & Risk Scoring`, `Digest & Match Fanout`, `App Config`?**
  _High betweenness centrality (0.147) - this node is a cross-community bridge._
- **Why does `User` connect `Cold-Start Picker` to `Match Reason Formatting`, `Onboarding FSM Handlers`, `Admin Panel & KPI Callbacks`, `Bot Commands`, `Settings & Embeddings`, `Preference Learning`, `ORM Models & Filters`, `Match Action Callbacks`, `KPI Dashboard Queries`, `Soft Match Filters`, `Match Model & Threshold`, `Digest & Match Fanout`, `KPI Task Tests`, `Welcome Batch Task`, `Digest Task Tests`, `Match Fanout Tests`, `User & Event Models`, `App Config`?**
  _High betweenness centrality (0.082) - this node is a cross-community bridge._
- **Why does `Listing` connect `ORM Models & Filters` to `Match Reason Formatting`, `Enrichment & Dedup`, `Admin Panel & KPI Callbacks`, `OLX Scraping & Parsing`, `Preference Learning`, `Match Action Callbacks`, `Soft Match Filters`, `Digest & Match Fanout`, `Welcome Batch Task`, `Digest Task Tests`, `Match Cleanup Task`, `Match Fanout Tests`, `App Config`?**
  _High betweenness centrality (0.082) - this node is a cross-community bridge._
- **Are the 12 inferred relationships involving `User` (e.g. with `BathroomType` and `DeliveredVia`) actually correct?**
  _`User` has 12 INFERRED edges - model-reasoned connections that need verification._
- **Are the 11 inferred relationships involving `Match` (e.g. with `BathroomType` and `DeliveredVia`) actually correct?**
  _`Match` has 11 INFERRED edges - model-reasoned connections that need verification._
- **Are the 10 inferred relationships involving `Listing` (e.g. with `BathroomType` and `DeliveredVia`) actually correct?**
  _`Listing` has 10 INFERRED edges - model-reasoned connections that need verification._
- **Are the 9 inferred relationships involving `Event` (e.g. with `BathroomType` and `DeliveredVia`) actually correct?**
  _`Event` has 9 INFERRED edges - model-reasoned connections that need verification._
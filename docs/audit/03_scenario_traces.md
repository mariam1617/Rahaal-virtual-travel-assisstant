# Pass 2 — End-to-end scenario traces

Runtime probes disabled LLM keys and used an isolated SQLite file. State below is restricted to what the invocation and captured graph results demonstrate; UI behavior is also traced from its call sites. Full outputs are in `docs/audit/scratch/`.

## 1. “Plan 3 days in Luxor, budget $400”

1. Supervisor heuristic routes the English request to planner.
2. No profile is required for this request. Draft extraction reads duration 3 and budget 400, and matches Luxor only when the text contains the English city spelling (`src/agents/planner/draft_generator.py:160-183`).
3. Draft generator searches a hardcoded catalog and calculates travel from fixed route data/fallbacks. It fetches weather but does not use it (`src/agents/planner/draft_generator.py:32-42`; `src/tools/maps.py:10-11,299-349`).
4. Budget and temporal validators run; repair uses fixed replacement templates. The generated plan in the probe was titled “3-Day Authentic Journey in Luxor”, estimated at $187, but repeated the same attractions/restaurants on multiple days. It then interrupted at human approval (`scratch/scenario-probes.txt`).
5. Evaluator labels a good plan `status="approved"` before the user approves; approval channel remains pending. No date was assigned to activity entries.

**Observed divergence:** a plausible title and total are returned, but location selection and schedule diversity/weather grounding are not dependable; approval status is contradictory. Findings F15-F16.

## 2. “Hi” then “3 days, $500”

1. “Hi” hydrates no profile; `needs_profiling=True`, so supervisor routes to profiling.
2. Profiling asks for destination, duration, and budget.
3. The next message provides duration/budget. Requirement extraction defaults destination to Cairo, resulting in `{destination: Cairo, duration_days: 3, total_budget: 500}`.
4. Despite all extracted fields appearing complete, the profiling node returns `next_agent="profiling_completed"` and no planner handoff. Streamlit starts a new supervisor thread per message and only includes the most recent three displayed messages, not prior graph state.

Runtime values are in `scratch/scenario-probes.txt`; source is `src/agents/feedback/profiling.py:120-129,198-205`, `app.py:770-793`. Findings F5-F6.

## 3. Plan shown, user rejects, then “remove the Karnak visit”

1. Planner plan lives in the supervisor interrupt/pending UI payload.
2. Reject resumes the wrong graph (planner rather than supervisor); UI then clears `pending_approval`.
3. The follow-up message runs with a new supervisor thread and a state assembled from recent chat only; `current_plan` is not carried forward.
4. Feedback modifier's absent-plan branch returns without editing.

The graph-level probe showed a plan persisted at the interrupt, but UI trace and source show it is not passed into the next turn. `scratch/scenario-probes.txt`; `app.py:671-725,770-793`; `src/agents/feedback/itinerary_update.py:538-555`. Finding F5.

## 4. “I don't like museums, remove it and change Day 2”

1. Heuristic classifies the compound text as `trip_adjustment`, not a durable preference.
2. The trip-modification parser interpreted the target as `"it and change day 2"`; it did not identify a museum target, so the plan stayed unchanged while the response claimed validation/success (`scratch/scenario-probes.txt`).
3. The separate interest extractor has no negative polarity; “I hate museums” was extracted and merged into `liked_interests=['museums']` (`scratch/state-feedback-shortcuts.txt`).
4. When a compound preference + plan change does route through LTM, its AI confirmation becomes `messages[-1]`; the modifier parses that instead of the user's message. Day 2 reproduction changed Day 1 restaurant and left Day 2 unchanged (`scratch/temporal-compound-probe.txt`).

Sources: `src/agents/feedback/preference_learning.py:186-205,334-340`; `src/agents/feedback/itinerary_update.py:557-561`; `src/services/profile_service.py:141-144`. Findings F8-F9.

## 5. Foreign tourist asks “do I need a visa?” with no nationality

1. Tourist intent parser identifies visa/advisory.
2. Advisories obtains nationality from optional preferences and passes `None` to the query (`src/agents/tourist_help/advisories.py:29-39,62-70`).
3. The code path cannot reach a grounded result in this checkout: importing TouristRAG raises `ModuleNotFoundError: src.rag.kb` (`scratch/import-probes.txt`, `src/rag/tourist_rag/answer.py:25`).
4. Therefore no verified response/no-nationality follow-up can be claimed from runtime evidence. Any fallback behavior beyond the import failure remains unverified.

Finding F1-F2. This is an explicitly blocked runtime scenario, not an assumed answer.

## 6. “I need an ambulance” with/without coordinates, geocoder failure, foreign result

1. No coordinates: location resolver leaves the state as-is.
2. Coordinates plus mock provider unavailable: output records unavailable location data; then emergency RAG import fails as above (`scratch/scenario-probes.txt`).
3. Stub geocoder returns Paris with `in_egypt=False`; resolver still sets `current_location='Paris'`.
4. Equator latitude `0` is discarded because coordinate extraction uses truthiness (`candidate.get("lat") or ...`).

Sources: `src/agents/tourist_help/intent_resolver.py:101-139`; `src/services/location.py:20-22`. Finding F13 and the RAG issue F2. Emergency response content is not verified.

## 7. “Book this plan”: approval, resume, retry, calendar

1. In Streamlit, “Book this plan” dispatched as a new execution request includes `approval_status="blocked"` and no current plan; the execution node returns blocked.
2. In approval-card flow, interrupt originates in supervisor graph, but UI always resumes `planner_app` with that thread ID. Reproduction returns another interrupt and no approval; parent supervisor resume correctly routes to execution.
3. Parent resume marks bookings confirmed via mock booking, but generated bookings lack date. Calendar rejects every event with “Calendar event start date is required.”
4. Mixed valid/invalid calendar entries produce `calendar_status="partial"`.
5. Unsupported booking type is marked non-retryable, but routing loops back to SearchBooking while attempt count remains below three; runtime ends with `GraphRecursionError`.

Evidence: `scratch/approval-resume-repro.txt`, `scratch/scenario-approval-booking.txt`; `app.py:374-379,671-710`; `src/agents/execution/booking.py:64-84,113-175`; `src/agents/execution/calendar_sync.py:28-52`; `src/tools/calendar.py:22-27`. Findings F3-F4, F10-F11, F17.

## 8. “5 days in Paris” and “help me plan something”

- “5 days in Paris” routes to `out_of_scope`, with an Egypt-only response. Raw draft parser, if called without supervisor scope gate, defaults unknown city to Cairo.
- “help me plan something” routes to profiling and asks clarifying questions. The profiling graph then terminates with `profiling_completed`; a full plan is not handed off.

Captured outputs: `scratch/scope-language-probe.txt`; source: `src/agents/planner/draft_generator.py:160-183`, `src/agents/feedback/profiling.py:198-205`. The normal out-of-scope routing is correct; fallback extraction mismatch and profiling handoff are defects.

## 9. Second planning request in the same thread

- Streamlit's primary supervisor invocation intentionally computes a new thread ID per message, so `completed_steps`/`handoff_count` from the prior turn are not checkpointed into that turn (`app.py:786-793`). That avoids one class of stale routing state but also means conversation state is not checkpoint state.
- Direct reuse of `planner_app` with the same thread and no reset retained `advanced_repair_attempts` (1 → 2) in the runtime probe (`scratch/scenario-extended.txt`; planner checkpointer at `src/agents/planner/graph.py:88-89`).
- The planner API reuses `planner-{destination}-{duration}` across callers, but explicitly initializes `repair_attempts` and `advanced_repair_attempts` to zero (`src/api/planner.py:31-36`). This reduces counter carryover there but does not prevent same-key concurrent checkpoint collisions.

Finding F14. No claim that normal Streamlit turns retain supervisor counters; the code uses unique thread IDs.

## 10. Arabic and mixed-language input

- Arabic-only city request routes to profiling; draft extraction cannot match Arabic city names and defaults to Cairo.
- Mixed “Plan 3 days in الأقصر budget $400” routes to planner because of English planning terms, but destination extraction still defaults to Cairo.

Unicode-safe input was built in the probe; outputs in `scratch/scope-language-probe.txt`. Sources: `src/agents/planner/draft_generator.py:160-167`; heuristic language/destination handling in `src/agents/supervisor/router.py` (runtime-only locale handling not shown). This is confirmed for the exercised inputs, not every Arabic phrasing.

## 11. Concurrent users / module-level state

- `planner_app` is a module-level graph with `MemorySaver`; API thread IDs use only destination and duration and fixed `"api_user"` preferences. Same-key simultaneous calls can share checkpoint namespace.
- Geocoder cache and throttle are module-level shared state (`src/services/location_services.py:16-21,24-54`); this is intended caching/throttling, not user itinerary state.
- No simultaneous race test was run. Namespace sharing is proven; actual cross-request contamination is an unverified runtime risk.

Finding F14; map and exact API caller config are in `00_map.md` and `src/api/planner.py:16-36`.

## 12. App restart and persistence

- `MemorySaver` checkpoint contents and Streamlit `session_state` are process memory and disappear on restart (`app.py:212-216,418-428`; `src/agents/planner/graph.py:88-89`).
- User profile is stored through SQLite-backed repository/service; it can survive app restart.
- No itinerary persistence repository was found in the invocation path. A plan shown in session is not established as durable.

This distinction is documented in `00_map.md`; plan-state loss across ordinary turns is F5.

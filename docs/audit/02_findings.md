# Confirmed findings

All findings below were confirmed by source trace, runtime output, or both. Severity is an audit prioritization, not a CVSS score. The audit was read-only; no source or test files were changed.

## Critical / high impact

### F1 — Public API and test collection are blocked by import errors

**Evidence.** `src/api/supervisor.py:5,9-10` imports `create_supervisor_graph` from `src.agents.supervisor.router`, but the function is defined in `src/agents/supervisor/graph.py:15`; mypy reports the missing attribute and pytest collection fails with that `ImportError` (`scratch/pytest.txt`, `scratch/mypy.txt`). Separately, `src/api/tourist_help.py:20` annotates with `Union` without importing it (mypy `Name "Union" is not defined`); `src/rag/tourist_rag/answer.py:25` imports `src.rag.kb`, which is absent, and a direct import probe raises `ModuleNotFoundError`. These are three independent import-time defects.

**Trace.** Importing `src.main` imports the supervisor API router; that import raises before FastAPI starts. Tourist-help API module import and TouristRAG answers also fail independently. This blocks the API endpoints and four test modules at collection, not merely one optional branch.

### F2 — Tourist-help RAG import failure blocks retrieval; status loss can mask errors

**Evidence.** Advisories imports the broken `src.rag.tourist_rag.answer` module before its query exception handler (`src/agents/tourist_help/advisories.py:51-56,66-73`); emergency tries that import and then an alias import (`src/agents/tourist_help/emergency.py:36-40`). Direct import output is `ModuleNotFoundError: No module named 'src.rag.kb'` (`scratch/scenario-probes.txt`). The graph therefore aborts before retrieval/verification. Separately, verifier defaults a missing `rag_status` to `"answered"` (`src/agents/tourist_help/verification.py:339-347`), while `AppState` does not declare `rag_status` or `out_of_scope` (`src/state/app_state.py:17-115`). A two-node probe shows those undeclared fields disappear from downstream state (`scratch/undeclared-state-probe-2.txt`).

**Trace.** A visa or ambulance request enters tourist-help, then the RAG import fails before retrieval; the import is outside the retrieval `try`, so it is not converted into the intended safe fallback. The undeclared-status/default issue is an independent failure mode if an error result is returned by another path. Visa/emergency answer quality is therefore not trustworthy, and the active RAG path fails before producing a grounded result.

### F3 — Supervisor approval interrupt cannot be resumed through the UI's stored graph

**Evidence.** `app.py:811` stores `use_supervisor=True` because the interrupt came from the supervisor graph, but `app.py:671-685` always resumes `planner_app` with `Command(resume=...)`. The supervisor graph is invoked with a `MemorySaver` in Streamlit (`app.py:212-216`); the planner has a separate module-level `MemorySaver` (`src/agents/planner/graph.py:88-89`). Runtime reproduction: UI-style planner resume returned another interrupt with `approval=None`; resuming the parent supervisor thread returned `approval='approved'` and routed to execution (`scratch/approval-resume-repro.txt`).

**Trace.** Initial supervisor call checkpoints the suspended planner subgraph under the supervisor's parent thread. The UI resumes the independent planner graph/checkpointer under that thread ID, so the approval payload is not applied to the suspended parent execution.

### F4 — “Book this plan” is dispatched with no plan state and is blocked

**Evidence.** The Streamlit execution dispatcher sends only `approval_status="blocked"` and the latest message (`app.py:374-379`); the execution node blocks unless approval is `"approved"` and also expects `current_plan` to extract bookable items (`src/agents/execution/booking.py:64-84`). The supervisor's execution subgraph also has no plan in a fresh per-message state after a rejected/finished plan (`app.py:770-793`).

**Trace.** The phrase routes to execution in a new message turn, but the invocation contains no `current_plan` and is explicitly marked blocked; therefore no booking call is attempted. This is separate from the deliberate approve button flow.

## High / medium impact

### F5 — Rejected plan and feedback state do not persist across Streamlit turns

**Evidence.** Streamlit passes only the most recent three chat messages to each supervisor invocation (`app.py:770-773`), assigns a new supervisor thread ID for each message (`app.py:786-793`), and does not add `current_plan` or `trip_requirements` to that invocation state. On rejection it clears `pending_approval` (`app.py:724-725`). The feedback modifier's absent-plan path returns a response rather than modifying anything (`src/agents/feedback/itinerary_update.py:538-555`).

**Trace.** Plan interrupt contains a plan locally in pending UI state; rejection ends that flow and clears pending state. A later “remove the Karnak visit” is a new graph thread without `current_plan`, so the modifier cannot find the itinerary. `scratch/scenario-probes.txt` confirms the feedback path reports no active itinerary.

### F6 — Profiling defaults missing destination to Cairo and never hands off to planning

**Evidence.** `src/agents/feedback/profiling.py:120-129` explicitly defaults absent destination to `"Cairo"`; `src/agents/feedback/profiling.py:198-205` always returns `next_agent="profiling_completed"` even when `needs_profiling=False`. Runtime trace for “3 days, $500” produced destination Cairo, duration 3, budget 500, and still returned `profiling_completed` (`scratch/scenario-probes.txt`). The separate draft parser also initializes destination to Cairo when it finds no known English city (`src/agents/planner/draft_generator.py:160-167`).

**Trace.** “Hi” triggers profiling. The following turn supplies duration/budget but neither destination nor a persistent profile; the system fabricates a Cairo default, marks constraints complete, then terminates the profiling graph rather than invoking the planner.

### F7 — State schema silently drops tourist-help status and scope flags

**Evidence.** Only `messages` has a reducer; all other keys use normal TypedDict channels (`src/state/app_state.py:17-19`). The state schema has no `rag_status` or `out_of_scope`, although tourist nodes return both (map in `00_map.md`; direct probe in `scratch/undeclared-state-probe-2.txt`). `tests/test_app_state.py:48-56` detects the undeclared keys and fails.

**Trace.** A node's immediate conditional edge can inspect its returned update, but the next node's state is filtered to declared channels. Later verification therefore cannot reliably distinguish retrieval failure/out-of-scope status.

### F8 — Feedback compound request consumes its own assistant confirmation

**Evidence.** Preference learning documents the compound route appending an AI confirmation before the itinerary modifier (`src/agents/feedback/preference_learning.py:334-340`). The runtime modifier reads `messages[-1]` (`src/agents/feedback/itinerary_update.py:557-561`). Runtime probe with “I am vegetarian, so change Day 2 dinner to a vegetarian restaurant” returned `feedback_type='both'`; the modifier's `notes` were the assistant confirmation, changed Day 1 dinner, and left Day 2 unchanged (`scratch/temporal-compound-probe.txt`).

**Trace.** The LTM node appends confirmation. The subsequent modifier treats that new assistant message as the user instruction; no day is parsed, so its default replacement hits Day 1.

### F9 — Negative interest statements become positive profile interests

**Evidence.** The interest extractor matches the token “museum” without negation handling (`src/agents/feedback/preference_learning.py:186-205`); legacy profile merge adds extracted interests to `liked_interests` (`src/services/profile_service.py:141-144`). Runtime probe of “I hate museums” yielded `liked_interests=['museums']` (`scratch/state-feedback-shortcuts.txt`).

**Trace.** The word match extracts museums, then the merge path stores it as liked, so future itineraries may preferentially add the activity the user rejected. This is not just a missing feature: it reverses meaning.

### F10 — Unsupported booking type loops until LangGraph recursion limit

**Evidence.** The booking node marks unsupported types non-retryable (`src/agents/execution/booking.py:113-117`), but `route_booking` ignores `retryable` and routes every failure with `booking_attempts < 3` back to `SearchBooking` (`src/agents/execution/booking.py:167-175`). `booking_attempts` is not incremented for that unsupported result in this path. Runtime probe ended in `GraphRecursionError` (`scratch/scenario-extended.txt` and `scratch/scenario-approval-booking.txt`).

**Trace.** Unsupported type → non-retryable result → failed status with low attempt count → route `"retry"` → same input path repeats; the graph's retry limit is not reached.

### F11 — Calendar sync fails for generated bookings because no date is generated

**Evidence.** Booking items use `activity.date` or `plan.start_date` (`src/agents/execution/booking.py:54-60`); the runtime booking payload had `date=None`. Calendar sync passes `booking.date` as `start_date` (`src/agents/execution/calendar_sync.py:28-33`), and the calendar tool returns failure if no date (`src/tools/calendar.py:22-27`). The approval runtime probe confirmed booking `confirmed` but nine calendar events failed with “Calendar event start date is required” (`scratch/approval-resume-repro.txt`).

**Trace.** Approved items are marked booked, but all generated calendar entries lack required dates; partial mixed-validity lists return `"partial"` (`src/agents/execution/calendar_sync.py:47-52`).

### F12 — Temporal validator can crash while reporting missing schedule fields

**Evidence.** It records missing `start_time`/`end_time` at `src/agents/planner/temporal_validator.py:37-40`, but independently proceeds to `elif start < opening or end > closing` at `src/agents/planner/temporal_validator.py:51-56`. A plan with opening/closing values but absent start/end raises `TypeError: '<' not supported between instances of 'NoneType' and 'float'` (`scratch/temporal-compound-probe.txt`); mypy also reports the `None` comparison at line 56 (`scratch/mypy.txt`).

**Trace.** The first check appends an error but does not skip the activity. If opening and closing parse successfully, the later comparison uses `None` for `start` and raises instead of returning validation errors.

### F13 — Foreign geocoder results are accepted as current location

**Evidence.** `LocationResponse.in_egypt` explicitly reports `False` for non-Egypt coordinates (`src/services/location.py:20-22`), but `resolve_location_node` stores `loc.label` without checking `in_egypt` (`src/agents/tourist_help/intent_resolver.py:117-139`). Runtime stub returned Paris, France with `in_egypt=False`; node output still set `current_location='Paris'` (`scratch/scenario-probes.txt`).

**Trace.** A user with foreign coordinates can get downstream Egyptian-specific recommendations/emergency routing using a non-Egypt location. Also, `extract_coordinates` uses `candidate.get("lat") or ...` (`src/agents/tourist_help/intent_resolver.py:101-105`), so valid latitude `0` is lost; this edge case is source-proven.

### F14 — Same-destination planner API requests share checkpoint namespace and identity

**Evidence.** `src/api/planner.py:16-20` gives every request the fixed `"api_user"` identity and `"unknown"` nationality; `src/api/planner.py:36` sets thread ID only from destination and duration. `PlannerRequest` contains only destination, duration, budget, and accessibility fields (`src/api/models.py:7-11`), with no caller identity. Thus different callers making the same destination/duration request share a checkpoint key and identical placeholder preference identity. The endpoint does initialize repair counters to zero (`src/api/planner.py:31-35`), so the graph-level persistence observed by direct repeated planner calls is more severe on callers that don't reset them.

**Trace.** Concurrent same-destination/duration requests address the same `MemorySaver` namespace. A runtime concurrency collision was not stress-tested; the namespace collision and shared identity are confirmed by the invocation inputs.

### F15 — Plan is marked “approved” before explicit human approval

**Evidence.** `plan_evaluation_node` sets `current_plan.status` to `"approved"` when grade is good (`src/agents/planner/evaluator.py:30-45`); only afterward the graph enters `human_approval` and interrupts (`src/agents/planner/graph.py:68-84`; `src/agents/execution/hitl.py:31-43`). API maps that plan directly while reporting `approval_required=True` (`src/api/planner.py:38-56`). Runtime output reports `plan.status='approved'`, `approval_status='pending'`, `approval_required=True`, and `is_executable=False` (`scratch/scenario-extended.txt`). Existing test asserts this state as expected (`tests/test_planner.py:319-332`).

**Trace.** Quality evaluation's internal “approved” label is conflated with user approval and is serialized before the approval interrupt is resolved.

## Confirmed hardcoded shortcuts / generic output

### F16 — Planner content and repair behavior are largely static, not destination-grounded

**Evidence.** Places are a hardcoded in-memory catalog (`src/tools/maps.py:10-11,264-301`); unknown destinations fall back recursively to Cairo (`src/tools/maps.py:299-301`); unknown routes return generic fixed estimates (`src/tools/maps.py:341-349`). The draft generator cycles through catalog entries (`src/agents/planner/draft_generator.py:78-80`) and fetches weather into `weather` without using it (`src/agents/planner/draft_generator.py:32-33`). Repair alternatives and travel values are hardcoded (`src/agents/planner/repairs.py:10-57,111-116`). Runtime: `search_local_places(destination="Siwa")` returned Cairo POIs; the generated title said Siwa while plan activities included Pyramids/GEM/Koshary (`scratch/scenario-extended.txt`). The Luxor plan repeated activity/restaurant selections across days and ignored the weather data.

**Trace.** Destination lookup miss → Cairo fallback list → draft uses returned items under requested destination/title; generic route values and preset repair templates create plausible-looking but unverified itineraries.

### F17 — Booking and calendar integrations are mock/local results, not external execution

**Evidence.** The booking adapter is explicitly a mock endpoint and returns a locally constructed `mock-...` booking ID (`src/tools/booking_mock.py:10-46`); `src/tools/calendar.py:40-48` returns a locally constructed event. Tests assert those mock confirmations (`tests/test_execution.py:27-35,69-88`). No live external provider was exercised. The response can present these as bookings/calendar confirmations despite there being no provider transaction in the executed path.

**Trace.** Approval can lead to `booking_status='confirmed'` from the deterministic mock, then local calendar event creation; “confirmed” does not establish a real reservation or Google Calendar write.

## Other confirmed behavior gaps

- User-provided “Plan 3 days in الأقصر budget $400” routes to planner but the English-only destination parser defaults to Cairo; Arabic-only destination request routes to profiling (`scratch/scope-language-probe.txt`; `src/agents/planner/draft_generator.py:160-167`).
- “5 days in Paris” is correctly sent out of scope, but the raw draft parser independently defaults it to Cairo if called directly; this is a latent mismatch, not observed in the supervisor's normal path (`scratch/scope-language-probe.txt`; draft parser above).
- Process-memory `MemorySaver` and Streamlit session state do not survive restart; profile persistence is SQLite-backed. No persisted itinerary store was found. Evidence: `app.py:212-216,418-428`, `src/agents/planner/graph.py:88-89`, `docs/audit/00_map.md` invocation map.

## Unverified suspicions

- Live LLM outputs may contain additional hallucinations or routing variance; probes deliberately disabled provider keys and do not establish online-model behavior.
- No real Google Calendar, booking provider, or production geocoder was contacted. Provider-side failures, data handling, or real transaction behavior remain unverified.
- Concurrent checkpoint interference is a concrete risk from shared thread IDs, but simultaneous requests were not scheduled in a race test.
- Visa handling with missing nationality cannot be runtime-verified until the RAG import blocker is resolved. Source path reads nationality as optional (`src/agents/tourist_help/advisories.py:29-39,62-70`), but no claim is made about the resulting answer.

# Batch 1 notes

## Design decisions

- D1. The active plan lives in the database. It is loaded at the start of every turn and saved at the end of every turn. It does NOT live only in a checkpoint or in Streamlit `session_state`.
- D2. An interrupt is always resumed on the same graph object and the same `thread_id` that raised it.
- D3. `plan.status` vocabulary: `draft -> validated -> approved -> booked` (plus `review` for a plan that failed quality evaluation and `modified` after a user edit). `approved` means ONLY "the user explicitly approved". Quality grades belong in `plan_quality`.
- D4. Owner key for stored plans: `user:<user_id>` for registered users, `guest:<session_id>` for everyone else. Never share across owners.

## Baseline and branch

- `develop` / `origin/develop` do not exist in this checkout. Based `fix/batch1-state` on the user-selected `fix/batch0-unblock`; existing worktree changes are being preserved and are not part of this batch's commits.
- Step 0 overlap check: no matching recent file commits on `origin/main`; remote branches checked. `origin/develop` history query was unavailable.

## Before trace

Run with `GEMINI_API_KEY`, `GOOGLE_API_KEY`, and `OPENAI_API_KEY` unset, `RAG_USE_LLM=0`, and `GEOCODER_PROVIDER=mock`:

```text
resolve_location               wrote ['messages']
hydrate_context                wrote ['context_loaded', 'is_guest']
supervisor                     wrote ['completed_steps', 'confidence', 'handoff_count', 'intent', 'is_egypt_scoped', 'next_agent', 'routing_reason', 'target_subgraph']
  PAUSED: waiting for approval (interrupt)
-> plan: None | approval: None | next_agent: planner
```

The interrupt carries the plan, while the parent graph's final `current_plan` is absent. A separate `python scripts/trace_turn.py --resume approve --thread t1` process constructs a new `MemorySaver`; it has no prior checkpoint and routes the empty resume input to profiling instead of approving. This CLI limitation is recorded rather than hidden; the same-process graph test in Step 1 exercises the real resume.

The existing four scenario tests report `4 xfailed`; running them with `--runxfail` confirms the expected assertions fail (invented Cairo destination, missing follow-up plan, unresolved approval on the planner graph, and booking input missing the plan). Raw outputs: `docs/batch1_scenarios_before.txt`.

The complete baseline is `45 failed, 269 passed, 4 xfailed` (see `docs/batch1_before.txt`). Failures include the pre-existing planner, supervisor, feedback/profile, tourist-help/RAG, and answered-verification failures from Batch 0; none are being addressed in Step 0.

## Code-path inventory

- UI graph/checkpointer/thread: `get_supervisor` is `@st.cache_resource` and creates one supervisor graph with `MemorySaver`; `handle_prompt` invokes it using `supervisor-{session_id}-{turn_index}`. Each chat turn receives a new checkpoint thread.
- Approval lifecycle: `pending_approval` is initialized/cleared in session state, set from the interrupt in `handle_prompt` with that exact supervisor thread ID and `use_supervisor=True`, read in `render_approval_panel`, and resumed there on the graph selected by `resume_target` with that same thread.
- Invoke/stream sites after Step 2: `app.py` routes the supervisor and each `dispatch_specialist` invocation through `run_turn`, resumes approvals through `resume_turn`, and retains the direct execution invocation after explicit approval. `src/api/supervisor.py` and `src/api/feedback.py` use `run_turn`; `src/api/planner.py` intentionally remains a direct planner invocation with a unique per-request thread ID. No `.stream(` call sites found in those files.
- `plan_version`: no helper exists; occurrences are approval payload/state fields and HITL validation. `last_user_text`: no helper exists.

## Step 1 — resume on the owning graph

- Overlap check: `origin/develop` remains unavailable. `origin/feat/hitl-approval-flow` contains `fb2f8e0`, which changed approval UI handling but still calls `planner_app.invoke` for resume; this step is not already implemented, so it was preserved and the focused fix proceeded.
- Added `resume_target` to `src/runner.py`; approval now chooses the cached supervisor graph when `use_supervisor` is true and the planner graph otherwise, with the original pending `thread_id`. The supervisor pending ID is assigned from the same `supervisor_config` used for its invocation.
- If resume returns another interrupt, `pending_approval` is refreshed with its plan, payload, graph choice, and same thread; otherwise the existing approval/rejection and execution handling continues.
- `tests/test_resume_same_graph.py`: 3 passed, covering same-supervisor/thread approval and both graph-selection cases. No LLM getters are enabled and the scenario tests are offline-stubbed.
- Post-change full suite: `45 failed, 272 passed, 4 xfailed`; compared with baseline, there are no new failures and no previously failing tests disappeared. See `docs/batch1_after.txt`; pre-existing failures are not fixed here.
- Manual UI check not run: local `AppTest` cannot render the app because the installed Streamlit `container()` rejects the `key` argument (`TypeError` before the UI loads). The same-graph integration test verifies approval resume, but does not claim the requested button-level approve/reject check.

## Step 2 — persist active plans across turns

- Overlap check: `git fetch --all -q` succeeded, but `origin/develop` is absent, so its requested history query is unavailable. `git branch -r` and `git log --all` over the Step 2 files showed no existing plan repository/version helper or matching Step 2 implementation; the in-flight `origin/feature/state-and-memory` branch did not contain these files.
- Added `src/state/plan_version.py` and `src/db/repositories/plan_repo.py`. The repository uses the existing `DEFAULT_DB_PATH` and close-on-exit SQLite connection pattern, persists active plans and optional requirements, keeps plan content version independent of status, isolates owners, rejects a plan ID collision across owners, and prunes expired guest rows only during guest saves.
- Added `owner_key_for`, `run_turn`, and `resume_turn` in `src/runner.py`. New turns send one `HumanMessage`, reset per-turn counters with a fresh `completed_steps` list, load the owner’s active plan, and inject saved requirements only when explicitly enabled. Resume uses `Command(resume=...)` without turn resets. Persistence failures log a warning without interrupting the graph.
- The original trace establishes that an interrupted graph result has no top-level `current_plan`, while its `__interrupt__` payload carries a serialized plan dictionary. `_persist` therefore also saves the plan from an interrupt payload; without this, a first plan would not reach the database until a later resume, contrary to D1.
- Invocation inventory:
  - `app.py`: `handle_prompt` now uses `run_turn` with only the new prompt and preserves `supervisor-{session_id}-{turn_index}`. Each planner, tourist-help, feedback, and execution branch in `dispatch_specialist` uses `run_turn` and preserves its `route-{session_id}` thread. The UI resume handler uses `resume_turn` and the graph/thread chosen by Step 1. The post-approval execution invocation remains direct because it is the continuation after explicit approval and passes the approved plan explicitly. The blocked booking value is unchanged.
  - `src/api/supervisor.py`: uses `run_turn` with request `user_id`/`session_id`; this graph had no prior checkpointer or thread config, so the wrapper receives an empty config.
  - `src/api/feedback.py`: uses `run_turn`, retaining its existing `feedback-{user_id}` graph thread. An optional `session_id` was added to the request; when an unregistered caller omits it, a per-request guest session ID prevents accidental cross-session plan sharing.
  - `src/api/planner.py`: intentionally not converted to `run_turn`; `PlannerRequest` has no `user_id`, so its thread ID is `planner-anon-{uuid8}` to prevent identical destination/duration requests from sharing checkpoints.
  - `src/runner.py` retains `execute_graph_sync` as the generic helper; `run_turn` and `resume_turn` own the new invocation behavior.
- `tests/test_plan_persistence.py` covers database round-trip/restart, upsert and `created_at`, corrupt JSON, active-plan replacement, owner isolation including plan-ID collision, guest purging, content-only versioning, registered/guest owner keys, per-turn state and optional requirements, resume persistence without resets, API wiring/thread isolation, and the real offline plan-interrupt-reject-follow-up on a different thread. `tests/test_plan_persistence.py tests/test_resume_same_graph.py`: 14 passed.
- Additional validation: `tests/test_planner.py`: 33 passed, 1 failed in `test_poor_plan_preserves_best_effort_status_and_warning`; this same failure is recorded in the Step 0 baseline. `tests/test_supervisor.py`: 33 passed, 4 failed; all four are also baseline failures. The two existing Feedback API tests fail for unregistered users in `ProfileStore.ensure_user_profile`; both failures are present in `docs/batch1_before.txt`. The new API wiring tests pass.

## Step 3 — separate quality from approval

- Overlap check: `origin/develop` remains absent. `ea392c6` (the existing plan-bound HITL and AppState hygiene work) is already an ancestor of this branch, and `git log HEAD..origin/main` showed no newer relevant changes. The HITL patch therefore preserves that gate and changes only its explicit-approval return.
- The good-plan evaluator now sets `plan.status="validated"`; the poor-plan path remains `"review"`. The HITL approval branch now returns a copied plan with `status="approved"`; rejection remains `"review"`.
- Booking needed no edit: the existing success branch already returns `current_plan` with status `"booked"` (`src/agents/execution/booking.py`), inherited from the base branch.
- The status-reader search found no quality decision based on `plan.status=="approved"`; supervisor routing uses the separate `approval_status`. The Planner API already sets `approval_required` from the interrupt and keeps `approval_status="pending"` while review is pending. Tests now assert this mapping and the validated → approved / review transitions.
- Validation: 17 focused persistence/resume/status tests passed. `tests/test_planner.py`: 33 passed, 1 failed in the same baseline `test_poor_plan_preserves_best_effort_status_and_warning` (`KeyError: plan_quality`).
- Commit status: Step 2 is `7830bf6`; Step 3 is `527f174`. The Step 3 commit includes the notes update and records the Step 2 call-site/persistence details omitted from the Step 2 commit.

## Step 4 — feedback correctness

- Overlap check: `origin/develop` remains absent. Remote branch history was inspected; no matching Step 4 implementation was found.
- Removed the shadowed first `itinerary_modifier_node`; the remaining graph-used implementation now gets the latest actual user turn through `src/utils/messages.py::last_user_text`. The same helper is used by the insight extractor and LTM fallback when no pending extraction exists. It handles message tuples, dicts, and message objects, then falls back to `user_query`.
- Interest extraction now assigns avoid polarity to negated keywords within four words and does not add those values to legacy interests. PreferenceItems take precedence over the same legacy interest in the profile merge. Trip edits such as “remove the museum on day 2” are not recorded as preferences; “skip” remains an explicit avoid signal as requested.
- Added table tests for hate/don’t like/no more/love, trip-change exclusion, legacy/item precedence, supported message shapes, and an end-to-end “both” case that captures the modifier parser input and verifies it equals the original user message.
- Validation: 11 focused tests passed; the Feedback suite is 51 passed, 3 failed. The three failures (`test_profile_store_vector_insight_search` and the two unregistered-user Feedback API tests) also fail in the Step 0 baseline. `tests/test_profile_service.py tests/test_preference_inversion.py`: 17 passed after updating the directly related legacy/item precedence assertion. `ruff check --select F811 src/agents/feedback/itinerary_update.py` passes. The requested broad `ruff check --select F811 src` reports three unrelated F811 findings in `src/agents/supervisor/router.py`.

## Step 5 — profiling hand-off

- Overlap check: `origin/develop` remains absent. `git log --all` and remote branch inspection showed no existing requirements hand-off implementation in profiling, supervisor graph, PlanRepository, or runner.
- Profiling no longer assumes Cairo when destination is missing; it initializes an empty destination so `detect_missing_constraints` prompts for it. “Weekend” is explicitly three days, and “week” uses a whole-word match.
- The supervisor now conditionally routes completed profiling to the planner and incomplete profiling to turn end. A profile-handoff marker and planner return edge keep the planner result/approval routing intact without an extra profiling/planning loop.
- Added SQLite `conversation_state` storage for serialized requirements plus `needs_profiling`; `run_turn` injects only those saved requirements whose previous turn ended in profiling, persists updated requirements while questions remain, and clears them after the planner hand-off. Ordinary plan requirements remain opt-in through the existing `inject_requirements` parameter.
- `tests/test_profiling_handoff.py` covers “Hi” asking for details, a separate-thread “3 days, $500” turn asking only for the destination, and “Luxor” handing off to the real offline planner, plus missing-destination and week/weekend extraction. The scenario also verifies plan persistence and conversation-state clearing.
- Validation: `tests/test_profiling_handoff.py`: 3 passed; focused existing profiling extraction/node tests: 4 passed; profiling persistence plus resume tests: 7 passed. Syntax and whitespace checks passed.
- The Step 5 commit command reported denial, but commit `1df6f53` is now present and contains the Step 5 changes. No second commit attempt was made.

## Step 6 — geocoding edge cases

- Overlap check: `origin/develop` remains absent. Remote history contains the structured geocoding service work but no Step 6 coordinate-zero or outside-Egypt resolver handling.
- `extract_coordinates` now uses explicit `None` checks for latitude and longitude aliases, preserving a valid zero latitude. `resolve_location_node` now marks successful non-Egypt reverse-geocodes `outside_egypt`, clears raw coordinates, and removes any previous `current_location`; existing success and failure branches are unchanged.
- Added offline stub tests for latitude zero, Paris, Cairo, and geocoder failure with serialized output containing no “Location unavailable” text. Tourist Help messaging for the outside-Egypt result remains Dev 3’s responsibility and is not changed here.
- Validation: `tests/test_location_edges.py`: 4 passed; `tests/test_geocoding.py`: 14 passed. Combined with `tests/test_tourist_help.py`, the location tests passed; the 10 Tourist Help failures are all listed in the Step 0 baseline.
- Step 6 changes remain uncommitted. A full-worktree `git diff --check` also reports trailing whitespace in the pre-existing `app.py` logging/spacing edits; the Step 6 file and notes pass targeted whitespace checks.

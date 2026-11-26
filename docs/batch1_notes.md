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
- Approval lifecycle: `pending_approval` is initialized/cleared in session state, set from the interrupt in `handle_prompt` with that exact supervisor thread ID and `use_supervisor=True`, read in `render_approval_panel`, and resumed there with `Command(resume=...)`; current code always resumes `planner_app`.
- Invoke/stream sites: `app.py` invokes planner, tourist-help, feedback, execution, planner resume, execution after approval, and supervisor; `src/api/feedback.py` invokes feedback; `src/api/planner.py` invokes planner; `src/runner.py` invokes its supplied graph. No `.stream(` call sites found in those files.
- `plan_version`: no helper exists; occurrences are approval payload/state fields and HITL validation. `last_user_text`: no helper exists.

## Step 1 — resume on the owning graph

- Overlap check: `origin/develop` remains unavailable. `origin/feat/hitl-approval-flow` contains `fb2f8e0`, which changed approval UI handling but still calls `planner_app.invoke` for resume; this step is not already implemented, so it was preserved and the focused fix proceeded.
- Added `resume_target` to `src/runner.py`; approval now chooses the cached supervisor graph when `use_supervisor` is true and the planner graph otherwise, with the original pending `thread_id`. The supervisor pending ID is assigned from the same `supervisor_config` used for its invocation.
- If resume returns another interrupt, `pending_approval` is refreshed with its plan, payload, graph choice, and same thread; otherwise the existing approval/rejection and execution handling continues.
- `tests/test_resume_same_graph.py`: 3 passed, covering same-supervisor/thread approval and both graph-selection cases. No LLM getters are enabled and the scenario tests are offline-stubbed.
- Post-change full suite: `45 failed, 272 passed, 4 xfailed`; compared with baseline, there are no new failures and no previously failing tests disappeared. See `docs/batch1_after.txt`; pre-existing failures are not fixed here.
- Manual UI check not run: local `AppTest` cannot render the app because the installed Streamlit `container()` rejects the `key` argument (`TypeError` before the UI loads). The same-graph integration test verifies approval resume, but does not claim the requested button-level approve/reject check.

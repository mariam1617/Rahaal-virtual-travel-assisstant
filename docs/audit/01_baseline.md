# Pass 1 — Tooling baseline and triage

The requested checks were run against `src/` and `tests/`. Raw output is retained in `docs/audit/scratch/`.

| Check | Result | Triage |
|---|---|---|
| `ruff check src tests` | 778 findings, exit 1 | Broad lint debt is not itself a behavioral finding. Confirmed import/name defects are reported below. |
| `mypy --ignore-missing-imports src tests` | 44 errors in 17 files, exit 1 | Triage retained the temporal-validator `None` comparison (runtime repro below), undefined `Union`, missing `create_supervisor_graph`, duplicate modifier definition, and unsafe optional feedback decision. Other type diagnostics are not treated as bugs without runtime evidence. |
| `vulture src` | Ran in temporary venv, exit 3 | Many public graph/API methods and TypedDict fields appear unused to static analysis. No dead-code claim is confirmed solely from Vulture output. Weather fetch assigned but unused is independently confirmed by source inspection (`src/agents/planner/draft_generator.py:32-33`). |
| `bandit -r src` | 3 low-severity, 0 medium/high, exit 1 | Two `B106` reports are the HTTP auth scheme string `"bearer"`; one `B110` is a swallowed demo-seed exception. No high/medium security finding. The swallowed database error can conceal failed demo-user seeding (`src/services/auth.py:114-128`). |
| `pytest -q` | Collection interrupted by 4 errors | `src/api/supervisor.py:5` imports a graph factory from the wrong module; `src/api/tourist_help.py:20` uses `Union` without importing it; `src/rag/tourist_rag/answer.py:25` imports nonexistent `src.rag.kb`. The first import error also prevents collection of several otherwise unrelated test modules. See `scratch/pytest.txt` and `scratch/import-probes.txt`. |
| Selected runnable tests | 129 passed, 6 failed | Failure details below and in `scratch/pytest-selected.txt`. |

## Confirmed test failures

1. `tests/test_planner.py::test_poor_plan_preserves_best_effort_status_and_warning` raises `KeyError: 'plan_quality'`: the test calls the fallback node with the evaluator's partial update, but the fallback itself does not return that key (`src/agents/planner/evaluator.py:52-71`; test at `tests/test_planner.py:397-410`).
2. The heuristic supervisor benchmark sends “I want to visit Luxor and Aswan next month” to `profiling`, while `tests/test_supervisor.py:101-106` expects `planner`.
3. `tests/test_supervisor.py:157` checks literal `"Low confidence"` in `routing_reason`; the actual reason says “Ambiguous or introductory intent…” (`scratch/pytest-selected.txt`).
4. `tests/test_supervisor.py::test_context_hydration_known_user` expected the seeded demo user but ran against the disposable audit DB with no matching user.
5. `tests/test_supervisor.py::test_supervisor_graph_unknown_user_enters_profiling` expected profiling for a detailed Cairo request; actual context logic proceeds without forced profiling.
6. `tests/test_app_state.py::test_all_state_keys_declared` fails for `rag_status` and `out_of_scope`; runtime state probe confirms those keys do not persist through `StateGraph(AppState)`.

## Tests that pass without establishing product behavior

- `tests/test_app_state.py:96-106` catches any exception in the planner route and only prints it; it has no success assertion.
- `tests/test_planner.py:57-61` accepts any positive route estimates. The unknown-route implementation returns generic fixed values (`src/tools/maps.py:341-349`), so the test does not establish route accuracy.
- `tests/test_planner.py:319-335` expects `current_plan.status == "approved"` while `__interrupt__` is nonempty and the separate approval status is still pending. This test codifies the status mismatch rather than detecting it.
- The default booking adapter returns `booking_id="mock-..."` (`src/tools/booking_mock.py:10-46`), and calendar events are constructed locally (`src/tools/calendar.py:40-48`). Tests that assert “confirmed” establish mock-path behavior, not an external reservation or calendar write (`tests/test_execution.py:27-35,69-88`).

## Reproducible runtime evidence

- LLM keys were disabled and `RAG_USE_LLM=0` for probes; temporary SQLite state was isolated under `scratch/`.
- `scratch/temporal-compound-probe.txt` reproduces both a validator `TypeError` and a compound Day 2 feedback request changing Day 1 instead.
- Other runtime traces are retained in `scenario-probes.txt`, `scenario-extended.txt`, `scenario-approval-booking.txt`, `approval-resume-repro.txt`, `scope-language-probe.txt`, `state-feedback-shortcuts.txt`, and the two `undeclared-state-probe*.txt` files.

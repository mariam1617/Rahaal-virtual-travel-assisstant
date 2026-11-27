# Pass 0 — Graph and invocation map

Scope inspected: `src/`, `tests/`, and the Streamlit entry point `app.py`. This is an inventory of graph structure and state flow, not a findings list.

## Shared graph state

All five graphs are constructed with `StateGraph(AppState)` (`src/state/app_state.py:17`; `src/agents/*/graph.py`). `AppState` is a `TypedDict(total=False)`. Only `messages` has a reducer, `add_messages` (`src/state/app_state.py:19`); all other keys use last-write/overwrite semantics. Most node functions return partial dictionaries. Exceptions to that pattern are `resolve_location_node` (returns the whole input state when there are no coordinates and spreads it into both other returns), both profiling functions (spread the state), and the runtime `itinerary_modifier_node` (the later of two definitions; see below).

Tourist-help nodes also return `out_of_scope` and `rag_status`, neither of which is declared in `AppState` (the other channels are declared in `src/state/app_state.py:17-115`). A minimal two-node runtime probe (`scratch/undeclared-state-probe-2.txt`) shows that values for undeclared keys are absent from the next node's state and final graph output. The immediate conditional edge can still see the preceding node's update (`scratch/undeclared-state-probe.txt`).

## Compiled graphs

| Graph / schema | Nodes | Edges and conditional labels | Entry / exits | Checkpointer |
|---|---|---|---|---|
| Supervisor (`src/agents/supervisor/graph.py:25-67`) / `AppState` | `resolve_location`, `hydrate_context`, `supervisor`, `out_of_scope`, `profiling`, `planner`, `tourist_help`, `execution`, `feedback` | `START→resolve_location→hydrate_context`; `route_context`: `supervisor→supervisor`, `profiling→profiling`; `supervisor_conditional_edge`: `out_of_scope→out_of_scope`, `profiling→profiling`, `planner→planner`, `tourist_help→tourist_help`, `execution→execution`, `feedback→feedback`, `FINISH→END`; each specialist returns to `supervisor`; `out_of_scope→END`; `profiling→END` | `START`; terminal `END` via `FINISH`, out-of-scope, or profiling | `create_supervisor_graph(checkpointer=None)` compiles with its argument. Streamlit supplies `MemorySaver`; the API graph uses the default `None`. |
| Planner (`src/agents/planner/graph.py:41-86`) / `AppState` | `draft_generator`, `constraint_validator`, `constraint_repair`, `repair_fallback`, `temporal_accessibility_validator`, `advanced_repair`, `advanced_repair_fallback`, `plan_evaluation`, `evaluation_fallback`, `human_approval` | `START→draft_generator→constraint_validator`; `route_validation`: `valid→temporal_accessibility_validator`, `repair→constraint_repair`, `fallback→repair_fallback`; repair loops to validator; fallback to `END`; `route_advanced_validation`: `valid→plan_evaluation`, `repair→advanced_repair`, `fallback→advanced_repair_fallback`; repair loops to temporal validator; fallback to `END`; evaluation: `good→human_approval`, `poor→evaluation_fallback`; both terminal nodes go to `END` | `START`; terminal nodes `repair_fallback`, `advanced_repair_fallback`, `evaluation_fallback`, `human_approval` | `planner_checkpointer = MemorySaver()` is attached to module-level `planner_app` (`src/agents/planner/graph.py:88-89`). Factory default is otherwise `None`. |
| Tourist help (`src/agents/tourist_help/graph.py:65-110`) / `AppState` | `resolve_location_node`, `intent_parser_node`, `emergency`, `advisories`, `recommendations`, `verification`, `planner_agent`, `fallback` | `START→resolve_location_node→intent_parser_node`; `route_request`: `emergency→emergency`, `advisories→advisories`, `recommendations→recommendations`, `planner_agent→planner_agent`, `fallback→fallback`; each RAG/fallback node: `_is_out_of_scope` yields `end→END` or `verification→verification`; `verification→END`; `planner_agent→END` | `START`; `END` | Factory default `None`; module-level `tourist_help_app` uses no checkpointer. |
| Feedback (`src/agents/feedback/graph.py:51-90`) / `AppState` | `feedback_router`, `itinerary_modifier`, `insight_extractor`, `ltm_updater`, `feedback_fallback` | `START→feedback_router`; `route_feedback`: `itinerary_modifier→itinerary_modifier`, `insight_extractor→insight_extractor`, `feedback_fallback→feedback_fallback`; `insight_extractor→ltm_updater`; `route_after_ltm`: `itinerary_modifier→itinerary_modifier`, `end→END`; modifier/fallback→`END` | `START`; `END` | Factory default `None`; module-level `feedback_app` uses no checkpointer. |
| Execution (`src/agents/execution/graph.py:16-33`) / `AppState` | `SearchBooking`, `booking_fallback`, `CalendarSync` | `START→SearchBooking`; `route_booking`: `confirmed→CalendarSync`, `retry→SearchBooking`, `blocked→END`, `fallback→booking_fallback`; fallback and CalendarSync→`END` | `START`; `END` | Factory default `None`; module-level `execution_app` uses no checkpointer. |

### Node state reads and returns

These are node-function state accesses and literal update keys. Helper-derived reads are called out separately. All listed node returns are partial updates unless noted above.

**Supervisor graph**

| Node | Reads | Returns |
|---|---|---|
| `resolve_location` | `raw_coordinates`, `coordinates`, `current_location`, `trip_requirements` via the shared location resolver | `current_location`, `location_details`, `raw_coordinates`; returns whole state if no valid coordinates |
| `hydrate_context` | `user_id`, `messages` | `context_loaded`, `context_warning`, `is_guest`, `needs_profiling`, `next_agent`, `user_preferences` |
| `supervisor` | `messages`, `completed_steps`, `handoff_count`, `max_handoff_count`, `target_subgraph`, `next_agent`, `approval_status`, `is_egypt_scoped` | `completed_steps`, `confidence`, `handoff_count`, `intent`, `is_egypt_scoped`, `next_agent`, `routing_reason`, `target_subgraph` |
| `out_of_scope` | `intent` | `is_egypt_scoped`, `messages`, `next_agent`, `rejection_reason`, `response` |
| `profiling` | Delegates to profiling check: `messages`, `trip_requirements` | `messages`, `missing_constraints`, `needs_profiling`, `next_agent`, `response`; spreads the state |
| `planner`, `tourist_help`, `execution`, `feedback` | Subgraph-specific reads listed below | Subgraph-specific partial updates; parent graph merges them using `AppState` reducers |

**Planner graph**

| Node | Reads | Returns |
|---|---|---|
| `draft_generator` | `trip_requirements`, `user_preferences`; fallback requirement extraction reads `messages` | `current_plan`, `messages`, `next_agent`, `response` |
| `constraint_validator` | `current_plan`, `trip_requirements`, `repair_attempts` | `budget_overage`, `constraint_errors`, `current_plan`, `is_constraint_valid`, `next_agent`, `total_cost` |
| `constraint_repair` | `current_plan`, `repair_attempts`, `constraint_errors`, `budget_overage`, `trip_requirements` | `current_plan`, `messages`, `next_agent`, `repair_attempts`, `response`, `total_cost` |
| `repair_fallback` | `constraint_errors` | `is_constraint_valid`, `messages`, `next_agent`, `response` |
| `temporal_accessibility_validator` | `current_plan`, `user_preferences` | `accessibility_errors`, `advanced_errors`, `is_accessibility_valid`, `is_advanced_valid`, `is_temporal_valid`, `next_agent`, `temporal_errors` |
| `advanced_repair` | `current_plan`, `advanced_repair_attempts`, `user_preferences` | `advanced_repair_attempts`, `current_plan`, `next_agent` |
| `advanced_repair_fallback` | none | `evaluation`, `is_advanced_valid`, `next_agent`, `plan_quality` |
| `plan_evaluation` | `current_plan`, `advanced_errors` | `current_plan`, `evaluation`, `is_executable`, `messages`, `next_agent`, `plan_quality`, `response` |
| `evaluation_fallback` | `current_plan` | `current_plan`, `is_executable`, `messages`, `next_agent`, `response` |
| `human_approval` | `current_plan` | `approval_required`, `approval_status`, `current_plan`, `is_executable`, `next_agent`, `response` |

**Tourist-help graph**

| Node | Reads | Returns |
|---|---|---|
| `resolve_location_node` | Coordinate candidates and existing `current_location` | `current_location`, `location_details`, `raw_coordinates`; returns whole state if no coordinates |
| `intent_parser_node` | `messages`, `user_query` | `current_intent`, `help_domain`, `intent`, `next_help_node`, `user_query` |
| `emergency` | `current_location`; latest query from `user_query`/`messages` | `candidate_response`, `current_intent`, `help_domain`, `next_agent`, `out_of_scope`, `rag_status`, `response`, `retrieval_sources`, `retrieved_context` |
| `advisories` | Latest query from `user_query`/`messages`; `user_preferences.nationality` | `candidate_response`, `current_intent`, `help_domain`, `is_verified`, `next_agent`, `out_of_scope`, `pending_question`, `rag_status`, `response`, `retrieval_sources`, `retrieved_context`, `verified_response` |
| `recommendations` | Latest query from `user_query`/`messages`; `current_location`; `user_preferences.interests` | Same response/retrieval keys as `advisories`, except no `pending_question` |
| `fallback` | `user_query`; TouristRAG helper | Response/retrieval keys, `out_of_scope`, `is_verified`, `help_domain`, `current_intent`, `next_agent` |
| `verification` | `out_of_scope`, `candidate_response`, `response`, `user_query`, `messages`, `retrieved_context`, `context`, `rag_docs`, `draft_response`, `help_domain`, `intent_category`, `errors`, `rag_status`, `retrieval_sources` | `errors`, `is_verified`, `messages`, `next_agent`, `rag_status`, `response`, `retrieval_sources`, `verification_result`, `verified_response` |
| `planner_agent` | none | `next_agent`, `response` |

**Feedback graph**

| Node | Reads | Returns |
|---|---|---|
| `feedback_router` | Last message or `user_query` via `extract_user_prompt_from_state` | `feedback_classification`, `feedback_confidence`, `feedback_reasoning`, `feedback_type`, `next_agent` |
| `itinerary_modifier` | `current_plan`, `messages`, `trip_requirements`, `user_preferences`, `user_query` | `accessibility_errors`, `constraint_errors`, `current_plan`, `evaluation`, `is_advanced_valid`, `is_constraint_valid`, `is_executable`, `messages`, `next_agent`, `plan_modification`, `plan_quality`, `response`, `temporal_errors`, `total_cost` |
| `insight_extractor` | Last `messages` item or `user_query` | `extracted_insights`, `next_agent`, `pending_preferences` |
| `ltm_updater` | `feedback_type`, `messages`, `pending_preferences`, `user_id`, `user_preferences` | `messages`, `next_agent`, `response`, `user_preferences` |
| `feedback_fallback` | none | `messages`, `next_agent`, `response` |

There are two source definitions named `itinerary_modifier_node` (`src/agents/feedback/itinerary_update.py:463` and `:538`). Python binds the later definition at import time; the graph's `itinerary_modifier` node refers to that final binding. Its runtime return contains only the listed keys; its absent-plan branch returns only `response`, `messages`, and `next_agent`.

**Execution graph**

| Node | Reads | Returns |
|---|---|---|
| `SearchBooking` | `approval_status`, `current_plan`, `trip_requirements`, `booking_attempts`, mock booking flags | `booking_attempts`, `booking_errors`, `booking_status`, `bookings`, `current_plan`, `is_executable`, `next_agent` |
| `booking_fallback` | `booking_errors` | `booking_errors`, `booking_status`, `next_agent`, `response` |
| `CalendarSync` | `booking_status`, `bookings`, `trip_requirements`, mock calendar flag | `calendar_errors`, `calendar_events`, `calendar_status`, `next_agent` |

### Routing-label and reachability check

By inspection, each conditional function's return labels has an entry in its graph's edge map: supervisor (`supervisor_conditional_edge`), context (`route_context`), planner (`route_validation`, `route_advanced_validation`, evaluation lambda), tourist help (`route_request`, `_is_out_of_scope`), feedback (`route_feedback`, `route_after_ltm`), and execution (`route_booking`). Every registered graph node has an incoming path from `START` or a conditional/normal edge. The separately declared first `itinerary_modifier_node` function is shadowed at import time and is not the graph's runtime callable; it is not a graph node distinct from the later definition.

## Application invocation paths

| Caller | Graph invoked | Config / thread ID |
|---|---|---|
| Streamlit `handle_prompt` (`app.py:793`) | Cached supervisor graph | `{"configurable":{"thread_id":f"supervisor-{session_id}-{turn_index}"}}`; a new ID is computed per user message |
| Streamlit `dispatch_specialist` (`app.py:328,353,364,374`) | Planner, tourist help, feedback, execution respectively | Same config shape: `thread_id=f"{route}-{session_id}"` |
| Streamlit approval handler (`app.py:683`) | `planner_app` resume via `Command(resume=...)` | `thread_id=pending["thread_id"]` |
| Streamlit approval handler (`app.py:704`) | `execution_app` | `thread_id=f"execution-{session_id}"` |
| FastAPI supervisor (`src/api/supervisor.py:29,51`) | Compiled `supervisor_app` via `execute_graph_sync` | No config passed |
| FastAPI planner (`src/api/planner.py:22-36`) | Module-level `planner_app` | `thread_id=f"planner-{destination}-{duration_days}"` |
| FastAPI feedback (`src/api/feedback.py:62-64`) | Module-level `feedback_app` | `thread_id=f"feedback-{user_id}"` |
| FastAPI tourist help (`src/api/tourist_help.py`, invocation through `execute_graph_sync`) | Module-level `tourist_help_app` | No config passed |
| Generic runner (`src/runner.py:4-10`) | Supplied compiled graph | Calls `invoke(input_state)` with no config |

`MemorySaver` is process-memory checkpoint storage; the graph checkpointing configuration above does not itself persist across application restarts. Persistent user profiles are stored separately through SQLite-backed `ProfileService`/repositories.

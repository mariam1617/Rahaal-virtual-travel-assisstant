# AppState Key Audit

This audit documents all state keys read or written across the codebase, their presence in legacy `SupervisorState` and `OverallState`, and their inclusion decision in the unified `AppState`.

| Key | In SupervisorState | In OverallState | Files That Read | Files That Write | Decision |
| --- | --- | --- | --- | --- | --- |
| `accessibility_errors` | No | No | None | itinerary_update.py, temporal_validator.py | Include in AppState |
| `advanced_errors` | No | No | evaluator.py | temporal_validator.py | Include in AppState |
| `advanced_repair_attempts` | No | No | graph.py, repairs.py | repairs.py | Include in AppState |
| `approval_required` | No | No | None | hitl.py | Include in AppState |
| `approval_status` | No | No | booking.py | hitl.py | Include in AppState |
| `approved_plan_version` | No | No | None | None | Include in AppState (Reserved for Dev 2: plan approval token) |
| `booking_attempts` | No | Yes | booking.py | booking.py | Include in AppState |
| `booking_errors` | No | Yes | booking.py | booking.py | Include in AppState |
| `booking_status` | No | Yes | booking.py, calendar_sync.py | booking.py | Include in AppState |
| `bookings` | No | Yes | calendar_sync.py | booking.py | Include in AppState |
| `budget_overage` | No | No | repairs.py | constraint_validator.py | Include in AppState |
| `calendar_errors` | No | Yes | None | calendar_sync.py | Include in AppState |
| `calendar_events` | No | Yes | None | calendar_sync.py | Include in AppState |
| `calendar_status` | No | Yes | None | calendar_sync.py | Include in AppState |
| `candidate_response` | No | Yes | verification.py | advisories.py, emergency.py, intent_resolver.py, recommendations.py | Include in AppState |
| `completed_steps` | Yes | No | graph.py, router.py | graph.py, router.py | Include in AppState |
| `confidence` | Yes | No | None | router.py | Include in AppState |
| `constraint_errors` | No | Yes | repairs.py | constraint_validator.py, itinerary_update.py | Include in AppState |
| `context` | No | No | verification.py | None | Include in AppState (fallback read in tourist_help/verification.py) |
| `context_loaded` | Yes | Yes | None | context.py | Include in AppState |
| `context_warning` | Yes | Yes | None | context.py | Include in AppState |
| `coordinates` | No | No | intent_resolver.py | None | Include in AppState |
| `curr_location` | Yes | No | router.py | None | Include in AppState (DEPRECATED alias of current_location) |
| `current_intent` | No | Yes | intent_resolver.py | advisories.py, emergency.py, intent_resolver.py, recommendations.py | Include in AppState |
| `current_location` | Yes | Yes | emergency.py, intent_resolver.py, recommendations.py, router.py | intent_resolver.py | Include in AppState |
| `current_plan` | Yes | Yes | booking.py, constraint_validator.py, evaluator.py, hitl.py, itinerary_update.py, repairs.py, temporal_validator.py | booking.py, constraint_validator.py, draft_generator.py, evaluator.py, hitl.py, itinerary_update.py, repairs.py | Include in AppState |
| `draft_response` | No | No | verification.py | None | Include in AppState (fallback read in tourist_help/verification.py) |
| `errors` | No | Yes | verification.py | verification.py | Include in AppState |
| `evaluation` | No | No | None | evaluator.py, itinerary_update.py, repairs.py | Include in AppState |
| `extracted_insights` | No | Yes | None | preference_learning.py | Include in AppState |
| `feedback_classification` | No | No | None | router.py | Include in AppState |
| `feedback_confidence` | No | Yes | None | router.py | Include in AppState |
| `feedback_reasoning` | No | Yes | None | router.py | Include in AppState |
| `feedback_type` | No | Yes | graph.py, preference_learning.py, router.py | router.py | Include in AppState |
| `greeted` | No | No | None | None | Include in AppState (Reserved for Dev 4: greet only once) |
| `handoff_count` | Yes | No | graph.py, router.py | graph.py | Include in AppState |
| `handoff_to` | No | No | None | None | Include in AppState (Reserved for Dev 2/3/4: explicit hand-off between subgraphs) |
| `help_domain` | No | Yes | intent_resolver.py, verification.py | advisories.py, emergency.py, intent_resolver.py, recommendations.py | Include in AppState |
| `intent` | Yes | No | router.py | intent_resolver.py, router.py | Include in AppState |
| `intent_category` | No | No | verification.py | None | Include in AppState (fallback read in tourist_help/verification.py) |
| `is_accessibility_valid` | No | No | None | temporal_validator.py | Include in AppState |
| `is_advanced_valid` | No | No | graph.py | itinerary_update.py, repairs.py, temporal_validator.py | Include in AppState |
| `is_constraint_valid` | No | Yes | graph.py | constraint_validator.py, itinerary_update.py, repairs.py | Include in AppState |
| `is_egypt_scoped` | Yes | No | router.py | router.py | Include in AppState |
| `is_executable` | No | No | None | booking.py, evaluator.py, hitl.py, itinerary_update.py | Include in AppState |
| `is_guest` | No | No | None | None | Include in AppState (Reserved for Dev 1: anonymous user isolation) |
| `is_temporal_valid` | No | No | None | temporal_validator.py | Include in AppState |
| `is_verified` | No | Yes | None | verification.py | Include in AppState |
| `location_details` | Yes | Yes | None | intent_resolver.py | Include in AppState |
| `max_handoff_count` | Yes | No | router.py | None | Include in AppState |
| `messages` | Yes | Yes | draft_generator.py, evaluator.py, graph.py, intent_resolver.py, itinerary_update.py, preference_learning.py, profiling.py, repairs.py, router.py, router.py, verification.py | draft_generator.py, evaluator.py, graph.py, itinerary_update.py, preference_learning.py, profiling.py, repairs.py, router.py, verification.py | Include in AppState (Annotated with add_messages reducer) |
| `missing_constraints` | No | No | None | profiling.py | Include in AppState |
| `mock_booking_failure` | No | No | booking.py | None | Include in AppState (test mock flag read in execution) |
| `mock_booking_failures_remaining` | No | No | booking.py | None | Include in AppState (test mock flag read in execution) |
| `mock_calendar_failure` | No | No | calendar_sync.py | None | Include in AppState (test mock flag read in execution) |
| `needs_profiling` | Yes | Yes | context.py | context.py, profiling.py | Include in AppState |
| `next_agent` | Yes | Yes | router.py | advisories.py, booking.py, calendar_sync.py, constraint_validator.py, context.py, draft_generator.py, emergency.py, evaluator.py, graph.py, graph.py, graph.py, hitl.py, intent_resolver.py, itinerary_update.py, preference_learning.py, profiling.py, recommendations.py, repairs.py, router.py, router.py, temporal_validator.py, verification.py | Include in AppState |
| `next_help_node` | No | No | None | intent_resolver.py | Include in AppState |
| `pending_preferences` | No | Yes | preference_learning.py | preference_learning.py | Include in AppState |
| `pending_question` | No | No | None | None | Include in AppState (Reserved for Dev 3: e.g. ask nationality) |
| `plan_modification` | No | Yes | None | itinerary_update.py | Include in AppState |
| `plan_quality` | No | No | graph.py | evaluator.py, itinerary_update.py, repairs.py | Include in AppState |
| `plan_version` | No | No | None | None | Include in AppState (Reserved for Dev 2: plan versioning) |
| `rag_docs` | No | No | verification.py | None | Include in AppState (fallback read in tourist_help/verification.py) |
| `raw_coordinates` | No | Yes | intent_resolver.py | intent_resolver.py | Include in AppState |
| `rejection_reason` | Yes | No | None | router.py | Include in AppState |
| `repair_attempts` | No | Yes | constraint_validator.py, graph.py, repairs.py | repairs.py | Include in AppState |
| `response` | Yes | No | verification.py | advisories.py, booking.py, draft_generator.py, emergency.py, evaluator.py, graph.py, graph.py, hitl.py, intent_resolver.py, itinerary_update.py, preference_learning.py, profiling.py, recommendations.py, repairs.py, router.py, verification.py | Include in AppState |
| `retrieval_sources` | No | No | None | None | Include in AppState (Reserved for Dev 3: RAG source documents) |
| `retrieved_context` | No | Yes | verification.py | advisories.py, emergency.py, recommendations.py | Include in AppState |
| `routing_reason` | Yes | No | None | router.py | Include in AppState |
| `session_id` | No | No | router.py | None | Include in AppState |
| `target_subgraph` | Yes | No | None | graph.py | Include in AppState |
| `temporal_errors` | No | No | None | itinerary_update.py, temporal_validator.py | Include in AppState |
| `total_cost` | No | Yes | None | constraint_validator.py, itinerary_update.py, repairs.py | Include in AppState |
| `trip_requirements` | Yes | Yes | booking.py, calendar_sync.py, constraint_validator.py, draft_generator.py, intent_resolver.py, itinerary_update.py, profiling.py, repairs.py | None | Include in AppState |
| `user_id` | Yes | Yes | context.py, preference_learning.py, router.py | None | Include in AppState |
| `user_preferences` | Yes | Yes | draft_generator.py, itinerary_update.py, repairs.py, router.py, temporal_validator.py | context.py, preference_learning.py | Include in AppState |
| `user_query` | Yes | Yes | intent_resolver.py, itinerary_update.py, preference_learning.py, router.py, verification.py | intent_resolver.py | Include in AppState (DEPRECATED; prefer reading last human message) |
| `verification_result` | No | Yes | None | verification.py | Include in AppState |
| `verified_response` | No | Yes | None | intent_resolver.py, verification.py | Include in AppState |

## Summary & Reducer Audit
- Total keys audited: 81
- **Reducer Audit**: Only `messages` retains a reducer (`Annotated[List[BaseMessage], add_messages]`). All other keys are overwritten directly.
- **Execution Subgraph Reducer Audit**: Nodes in `src/agents/execution/` (`booking.py`, `calendar_sync.py`, `hitl.py`) overwrite their returned lists (`booking_errors`, `calendar_errors`, `errors`) completely or return explicit lists (e.g. `[]` or `errors`). None relied on `operator.add` deltas.
- **Deprecated Keys Retained**: `curr_location` (alias for `current_location`), `user_query` (in favor of reading the last human message from `messages`).
- **Fallback & Test Keys Retained**: `context`, `draft_response`, `intent_category`, `rag_docs`, `mock_booking_failure`, `mock_booking_failures_remaining`, `mock_calendar_failure`.

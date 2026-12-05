"""Unified graph state for Ra7al: the single source of truth.

Rules:
- Only `messages` has a reducer. Every other key is plain overwrite.
- Nodes return only the keys they change (never `{**state, ...}` in new code).
- Nodes return only NEW messages: {"messages": [ai_msg]}.
"""
from typing import Annotated, Any

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

from src.state.schema import GeneratedPlan, TripRequirements, UserPreferences


class AppState(TypedDict, total=False):
    # ---- Conversation & identity ----
    messages: Annotated[list[BaseMessage], add_messages]
    user_id: str
    session_id: str
    is_guest: bool                      # reserved (Dev 1: anonymous user isolation)
    user_query: str                     # DEPRECATED: read the last human message instead
    response: str                       # final user-facing text for this turn

    # ---- Long-term memory / context hydration ----
    user_preferences: UserPreferences | None
    context_loaded: bool
    context_warning: str
    needs_profiling: bool
    profiling_handoff: bool
    missing_constraints: list[str]

    # ---- Current trip (session) ----
    trip_requirements: TripRequirements | None
    current_plan: GeneratedPlan | None

    # ---- Supervisor routing ----
    next_agent: str
    target_subgraph: str
    handoff_to: str                     # reserved (Dev 2/3/4): explicit hand-off between subgraphs
    intent: str
    routing_reason: str
    confidence: float
    is_egypt_scoped: bool
    rejection_reason: str
    completed_steps: list[str]
    handoff_count: int
    max_handoff_count: int

    # ---- Location (Story 2.1) ----
    raw_coordinates: dict[str, float] | None
    coordinates: Any
    current_location: str               # canonical formatted address string
    curr_location: str                  # DEPRECATED alias of current_location
    location_details: dict[str, Any]    # structured: city, governorate, neighborhood, country_code, lat, lon, error

    # ---- Tourist Help / RAG / verification (Stories 2.x) ----
    current_intent: str
    help_domain: str
    next_help_node: str
    rag_status: str                   # answered | no_answer | out_of_scope | error | unknown
    out_of_scope: bool
    candidate_response: str
    retrieved_context: str
    rag_status: str                     # answered | no_answer | out_of_scope | error (set by the RAG nodes)
    out_of_scope: bool                  # True => skip verification, response is a safe refusal
    requested_destination: str          # city/region the user asked about (recommendations)
    is_verified: bool
    verified_response: str
    verification_result: dict[str, Any]
    pending_question: str               # reserved (Dev 3): e.g. ask nationality
    retrieval_sources: list[dict[str, Any]]  # reserved (Dev 3)
    context: str                        # fallback for retrieved_context in verification
    draft_response: str                 # fallback for candidate_response in verification
    intent_category: str                # fallback for help_domain in verification
    rag_docs: Any                       # fallback for retrieved_context in verification

    # ---- Planner (Stories 3.x) ----
    is_constraint_valid: bool
    constraint_errors: list[str]
    repair_attempts: int
    budget_overage: float
    total_cost: float
    is_temporal_valid: bool
    is_accessibility_valid: bool
    is_advanced_valid: bool
    temporal_errors: list[str]
    accessibility_errors: list[str]
    advanced_errors: list[str]
    advanced_repair_attempts: int
    evaluation: dict[str, Any]
    plan_quality: str
    is_executable: bool

    # ---- Approval / execution (Stories 4.x) ----
    plan_version: str                   # reserved (Dev 2)
    approved_plan_version: str          # reserved (Dev 2)
    approval_status: str                # "approved" | "rejected" | "pending"
    approval_required: bool
    booking_status: str
    booking_attempts: int
    booking_retryable: bool
    bookings: list[dict[str, Any]]
    booking_errors: list[str]
    calendar_status: str
    calendar_events: list[dict[str, Any]]
    calendar_errors: list[str]
    errors: list[str]
    mock_booking_failure: bool          # test mock flag
    mock_booking_failures_remaining: int | None  # test mock flag
    mock_calendar_failure: bool         # test mock flag

    # ---- Feedback & memory (Stories 5.x) ----
    feedback_type: str
    feedback_confidence: float
    feedback_reasoning: str
    feedback_classification: dict[str, Any]
    extracted_insights: list[dict[str, Any]]
    pending_preferences: dict[str, Any]
    plan_modification: dict[str, Any]
    greeted: bool                       # reserved (Dev 4): greet only once

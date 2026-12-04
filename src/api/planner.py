"""Planner API endpoint for synchronous itinerary generation and validation."""

from uuid import uuid4

from fastapi import APIRouter

from src.agents.planner.graph import planner_app
from src.api.models import PlannerRequest, PlannerResponse
from src.state.schema import TripRequirements, UserPreferences


router = APIRouter(prefix="/planner", tags=["Planner Agent"])


@router.post("/plan", response_model=PlannerResponse)
def create_plan(request: PlannerRequest) -> PlannerResponse:
    """Generate, validate, repair, and evaluate a planner itinerary."""
    duration_days = (
        (request.end_date - request.start_date).days + 1
        if request.start_date and request.end_date
        else request.duration_days
    )
    if request.start_date and request.end_date:
        user_request = (
            f"Plan a trip in {request.destination} from "
            f"{request.start_date.isoformat()} through {request.end_date.isoformat()}"
        )
    else:
        user_request = f"Plan {duration_days} days in {request.destination}"
    preferences = UserPreferences(
        user_id="api_user",
        name="API User",
        nationality="unknown",
        accessibility_needs=request.accessibility_needs,
    )
    result = planner_app.invoke(
        {
            "messages": [("user", user_request)],
            "trip_requirements": TripRequirements(
                destination=request.destination,
                duration_days=duration_days,
                start_date=request.start_date.isoformat() if request.start_date else None,
                end_date=request.end_date.isoformat() if request.end_date else None,
                total_budget=request.total_budget,
            ),
            "user_preferences": preferences,
            "repair_attempts": 0,
            "advanced_repair_attempts": 0,
            "errors": [],
            "constraint_errors": [],
        },
        config={"configurable": {"thread_id": f"planner-anon-{uuid4().hex[:8]}"}},
    )
    plan = result.get("current_plan")
    interrupted = bool(result.get("__interrupt__"))
    response = (
        "Your itinerary is ready for review and explicit approval before execution."
        if interrupted
        else result.get("response", "")
    )
    return PlannerResponse(
        plan=plan.model_dump() if plan else {},
        is_constraint_valid=result.get("is_constraint_valid", False),
        is_advanced_valid=result.get("is_advanced_valid", False),
        is_executable=result.get("is_executable", False) and not interrupted,
        evaluation=result.get("evaluation", {}),
        response=response,
        temporal_errors=result.get("temporal_errors", []),
        accessibility_errors=result.get("accessibility_errors", []),
        errors=result.get("advanced_errors", []) + result.get("constraint_errors", []),
        approval_required=interrupted,
        approval_status=result.get("approval_status", "pending"),
        booking_status="blocked" if interrupted else "not_started",
        booking_attempts=0,
        bookings=[],
        booking_errors=[],
        calendar_status="not_started",
        calendar_events=[],
        calendar_errors=[],
    )

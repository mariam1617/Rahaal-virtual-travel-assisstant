"""Human approval gate for executable itineraries."""

from typing import Any, Dict

from langgraph.types import interrupt

from src.state.plan_version import plan_version as compute_plan_version
from src.state.schema import GeneratedPlan


def human_approval_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Pause before execution until the user explicitly approves the plan."""
    plan = state.get("current_plan")
    if not isinstance(plan, GeneratedPlan):
        return {
            "is_executable": False,
            "approval_status": "rejected",
            "response": "No executable itinerary is available for approval.",
            "next_agent": "human_approval_completed",
        }

    plan_id = getattr(plan, "plan_id", None) or getattr(plan, "id", None)
    plan_version = getattr(plan, "version", None) or compute_plan_version(plan)

    decision = interrupt(
        {
            "type": "plan_approval",
            "message": "Review this itinerary and explicitly approve it before execution.",
            "plan": plan.model_dump(),
            "plan_id": plan_id,
            "plan_version": plan_version,
            "evaluation": state.get("evaluation"),
            "plan_quality": state.get("plan_quality"),
        }
    )

    version_matches = True
    if isinstance(decision, dict):
        if plan_id is not None and "plan_id" in decision and decision["plan_id"] != plan_id:
            version_matches = False
        if (
            plan_version is not None
            and "plan_version" in decision
            and decision["plan_version"] != plan_version
        ):
            version_matches = False

    approved = version_matches and (
        decision is True
        or (isinstance(decision, dict) and decision.get("approved") is True)
    )

    if approved:
        approved_plan = plan.model_copy(update={"status": "approved"})
        return {
            "current_plan": approved_plan,
            "approval_status": "approved",
            "approval_required": False,
            "response": "Your itinerary was approved and is ready for execution.",
            "next_agent": "execution_pending",
        }

    updated_plan = plan.model_copy(update={"status": "review"})
    return {
        "current_plan": updated_plan,
        "is_executable": False,
        "approval_status": "rejected",
        "approval_required": False,
        "response": "The itinerary was not approved and no execution actions were taken.",
        "next_agent": "human_approval_completed",
    }
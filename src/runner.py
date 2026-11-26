import logging
from typing import Any, Dict, Optional

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from src.db.repositories.plan_repo import PlanRepository
from src.services.profile_service import ProfileService
from src.state.schema import GeneratedPlan

logger = logging.getLogger(__name__)

PER_TURN_RESET = {
    "completed_steps": [],
    "handoff_count": 0,
    "repair_attempts": 0,
    "advanced_repair_attempts": 0,
    "booking_attempts": 0,
}

def execute_graph_sync(compiled_graph: Any, input_state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Executes a LangGraph compiled graph synchronously.
   
    """
    try:
        
        result = compiled_graph.invoke(input_state)
        return result
    except Exception as e:
        
        raise RuntimeError(f"Graph execution failed: {str(e)}")


def resume_target(pending: dict, supervisor_graph, planner_graph):
    """Return the graph and config that own this pending interrupt."""
    graph = supervisor_graph if pending.get("use_supervisor") else planner_graph
    return graph, {"configurable": {"thread_id": pending["thread_id"]}}


def owner_key_for(user_id: Optional[str], session_id: str) -> str:
    if user_id and ProfileService.default().is_registered(user_id):
        return f"user:{user_id}"
    return f"guest:{session_id}"


def _persist(owner_key: str, result: Dict[str, Any]) -> None:
    try:
        plan = result.get("current_plan")
        if plan is None:
            for pending_interrupt in result.get("__interrupt__", ()):
                value = getattr(pending_interrupt, "value", None)
                if isinstance(value, dict) and value.get("plan") is not None:
                    plan = value["plan"]
                    break
        if isinstance(plan, dict):
            plan = GeneratedPlan.model_validate(plan)
        if plan is not None:
            PlanRepository().save_active(owner_key, plan, result.get("trip_requirements"))
    except Exception:
        logger.warning("Could not persist active plan", exc_info=True)


def run_turn(
    graph: Any,
    user_text: str,
    *,
    owner_key: str,
    config: Dict[str, Any],
    extra: Optional[Dict[str, Any]] = None,
    inject_requirements: bool = False,
) -> Dict[str, Any]:
    repository = PlanRepository()
    plan, requirements = repository.load_active(owner_key)
    conversation_requirements, previously_profiling = repository.load_requirements(owner_key)
    reset = {**PER_TURN_RESET, "completed_steps": []}
    state = {
        "messages": [HumanMessage(content=user_text)],
        **reset,
        **(extra or {}),
    }
    if plan is not None:
        state["current_plan"] = plan
    if previously_profiling and conversation_requirements is not None:
        state["trip_requirements"] = conversation_requirements
    elif inject_requirements and requirements is not None:
        state["trip_requirements"] = requirements
    result = graph.invoke(state, config)
    _persist(owner_key, result)
    current_requirements = result.get("trip_requirements") or state.get("trip_requirements")
    if result.get("needs_profiling") is True and current_requirements is not None:
        try:
            repository.save_requirements(
                owner_key,
                current_requirements,
                needs_profiling=True,
            )
        except Exception:
            logger.warning("Could not persist conversation requirements", exc_info=True)
    elif previously_profiling and (
        result.get("profiling_handoff")
        or "planner" in result.get("completed_steps", [])
    ):
        repository.clear_requirements(owner_key)
    return result


def resume_turn(
    graph: Any,
    resume_value: Any,
    *,
    owner_key: str,
    config: Dict[str, Any],
) -> Dict[str, Any]:
    result = graph.invoke(Command(resume=resume_value), config)
    _persist(owner_key, result)
    return result
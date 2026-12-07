import logging
import typing
from functools import lru_cache

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from src.db.repositories.plan_repo import PlanRepository
from src.history.hooks import rating_reply, record_if_approved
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
@lru_cache(maxsize=1)
def _get_plan_repository():
    return PlanRepository()

def execute_graph_sync(compiled_graph: typing.Any, input_state: dict[str, typing.Any]) -> dict[str, typing.Any]:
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


def owner_key_for(user_id: str | None, session_id: str) -> str:
    if user_id and ProfileService.default().is_registered(user_id):
        return f"user:{user_id}"
    return f"guest:{session_id}"


def _persist(
    owner_key: str,
    result: dict[str, typing.Any],
    fallback_requirements: typing.Any = None,
) -> None:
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
        reqs = result.get("trip_requirements") or fallback_requirements
        if plan is not None:
            PlanRepository().save_active(owner_key, plan, reqs)
        record_payload = result if result.get("trip_requirements") is not None or reqs is None else {**result, "trip_requirements": reqs}
        record_if_approved(owner_key, record_payload)   # never raises; registered users only
    except Exception:
        logger.warning("Could not persist active plan", exc_info=True)


def run_turn(
    graph: typing.Any,
    user_text: str,
    *,
    owner_key: str,
    config: dict[str, typing.Any],
    extra: dict[str, typing.Any] | None = None,
    inject_requirements: bool = False,
) -> dict[str, typing.Any]:
    early = rating_reply(owner_key, user_text)      # history/rating chat is answered here, graph skipped
    if early is not None:
        return early
    repository = _get_plan_repository()
    plan, requirements = repository.load_active(owner_key)
    conversation_requirements, previously_profiling = repository.load_requirements(owner_key)
    reset = {**PER_TURN_RESET, "completed_steps": []}
    state = {
        "messages": [HumanMessage(content=user_text)],
        **reset,
        **(extra or {}),
    }
    if plan is not None and "current_plan" not in (extra or {}):
        state["current_plan"] = plan
    explicit_reqs = "trip_requirements" in (extra or {})
    if not explicit_reqs:
        if previously_profiling and conversation_requirements is not None:
            state["trip_requirements"] = conversation_requirements
        elif inject_requirements and requirements is not None:
            state["trip_requirements"] = requirements
    result = graph.invoke(state, config)
    _persist(owner_key, result, fallback_requirements=state.get("trip_requirements"))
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
        or result.get("current_plan") is not None
        or result.get("needs_profiling") is False
        or explicit_reqs
    ):
        repository.clear_requirements(owner_key)
    return result


def resume_turn(
    graph: typing.Any,
    resume_value: typing.Any,
    *,
    owner_key: str,
    config: typing.Dict[str, typing.Any],
) -> typing.Dict[str, typing.Any]:
    result = graph.invoke(Command(resume=resume_value), config)
    repository = _get_plan_repository()
    _, stored_reqs = repository.load_active(owner_key)
    _persist(owner_key, result, fallback_requirements=stored_reqs)
    if result.get("needs_profiling") is not True:
        try:
            repository.clear_requirements(owner_key)
        except Exception:
            logger.warning("Could not clear conversation requirements on resume", exc_info=True)
    return result
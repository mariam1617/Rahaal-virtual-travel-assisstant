from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.memory import MemorySaver

from src.agents.feedback.profiling import profiling_agent_node
from src.agents.feedback.profiling import detect_missing_constraints
from src.agents.supervisor.context import hydrate_context_node, route_context
from src.agents.supervisor.router import (
    out_of_scope_responder_node,
    supervisor_conditional_edge,
    supervisor_router_node,
)
from src.agents.tourist_help.intent_resolver import resolve_location_node
from src.state.app_state import AppState


def route_after_profiling(state: AppState) -> str:
    requirements = state.get("trip_requirements")
    if (
        state.get("needs_profiling") is False
        and not detect_missing_constraints(requirements)
    ):
        return "planner"
    return "end"


def route_after_planner(state: AppState) -> str:
    if state.get("profiling_handoff"):
        if state.get("approval_status") in {"approved", "rejected"} or state.get(
            "next_agent"
        ) in {"execution_pending", "human_approval_completed"}:
            return "clear_handoff"
        return "end"
    return "supervisor"


def clear_profiling_handoff_node(state: AppState) -> dict:
    return {"profiling_handoff": False}


def create_supervisor_graph(checkpointer=None):
    """
    Build and compile the Supervisor LangGraph workflow with conditional routing
    and fallback edges.
    """
    from src.agents.execution.graph import execution_app
    from src.agents.feedback.graph import feedback_app
    from src.agents.planner.graph import planner_app
    from src.agents.tourist_help.graph import tourist_help_app

    workflow = StateGraph(AppState)

    # 1. Add nodes (subgraphs mounted directly)
    workflow.add_node("supervisor", supervisor_router_node)
    workflow.add_node("out_of_scope", out_of_scope_responder_node)
    workflow.add_node("profiling", profiling_agent_node)
    workflow.add_node("clear_profiling_handoff", clear_profiling_handoff_node)
    workflow.add_node("resolve_location", resolve_location_node)
    workflow.add_node("hydrate_context", hydrate_context_node)

    workflow.add_node("planner", planner_app)
    workflow.add_node("tourist_help", tourist_help_app)
    workflow.add_node("execution", execution_app)
    workflow.add_node("feedback", feedback_app)

    # 2. Edges & conditional routing
    workflow.add_edge(START, "resolve_location")
    workflow.add_edge("resolve_location", "hydrate_context")
    workflow.add_conditional_edges(
        "hydrate_context",
        route_context,
        {"supervisor": "supervisor", "profiling": "profiling"},
    )
    workflow.add_conditional_edges(
        "supervisor",
        supervisor_conditional_edge,
        {
            "out_of_scope": "out_of_scope",
            "profiling": "profiling",
            "planner": "planner",
            "tourist_help": "tourist_help",
            "execution": "execution",
            "feedback": "feedback",
            "FINISH": END,
        },
    )
    workflow.add_conditional_edges(
        "planner",
        route_after_planner,
        {
            "supervisor": "supervisor",
            "clear_handoff": "clear_profiling_handoff",
            "end": END,
        },
    )
    workflow.add_edge("clear_profiling_handoff", "supervisor")
    workflow.add_edge("tourist_help", "supervisor")
    workflow.add_edge("execution", "supervisor")
    workflow.add_edge("feedback", "supervisor")
    workflow.add_edge("out_of_scope", END)
    workflow.add_conditional_edges(
        "profiling",
        route_after_profiling,
        {"planner": "planner", "end": END},
    )

    return workflow.compile(checkpointer=checkpointer)

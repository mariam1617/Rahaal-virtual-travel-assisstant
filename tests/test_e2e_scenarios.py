"""Batch 1 regression scenarios for state continuity across user turns."""

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from src.agents.execution.graph import execution_app
from src.agents.planner.graph import planner_app
from src.agents.supervisor.graph import create_supervisor_graph

pytestmark = pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="Batch 1 thread/state lifecycle behavior is not implemented yet",
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("RAG_USE_LLM", "0")
    monkeypatch.setenv("GEOCODER_PROVIDER", "mock")
    for getter in (
        "src.agents.supervisor.router.get_router_llm",
        "src.agents.feedback.router.get_feedback_router_llm",
        "src.agents.tourist_help.verification.get_verification_llm",
        "src.rag.tourist_rag.answer.get_answer_llm",
    ):
        monkeypatch.setattr(getter, lambda: None)


def _supervisor(thread_id):
    return (
        create_supervisor_graph(checkpointer=MemorySaver()),
        {"configurable": {"thread_id": thread_id}},
    )


def _start_plan(graph, config):
    return graph.invoke(
        {
            "user_id": "batch1-scenario-user",
            "messages": [("user", "Plan 3 days in Luxor, budget $400")],
            "current_intent": "unclassified",
        },
        config=config,
    )


def test_profiling_followup_does_not_invent_destination_or_end_early():
    graph, config = _supervisor("batch1-profiling")
    graph.invoke(
        {
            "user_id": "batch1-profile-user",
            "messages": [("user", "Hi")],
            "current_intent": "unclassified",
        },
        config=config,
    )

    result = graph.invoke(
        {"messages": [("user", "3 days, $500")]},
        config=config,
    )

    requirements = result.get("trip_requirements")
    destination = (
        requirements.get("destination")
        if isinstance(requirements, dict)
        else getattr(requirements, "destination", None)
    )
    assert destination is None
    assert result.get("next_agent") != "profiling_completed"


def test_rejected_plan_is_available_to_followup_modification():
    graph, plan_config = _supervisor("batch1-plan")
    planned = _start_plan(graph, plan_config)
    interrupts = planned.get("__interrupt__", [])
    assert interrupts
    plan = interrupts[0].value.get("plan")
    assert plan

    planner_app.invoke(
        Command(resume={"approved": False}),
        config=plan_config,
    )

    followup_graph, followup_config = _supervisor("batch1-followup")
    result = followup_graph.invoke(
        {
            "user_id": "batch1-scenario-user",
            "messages": [
                ("user", "Plan 3 days in Luxor, budget $400"),
                ("assistant", "Itinerary rejected."),
                ("user", "Remove the Karnak visit"),
            ],
            "current_intent": "unclassified",
        },
        config=followup_config,
    )

    assert result.get("current_plan") is not None
    assert result.get("plan_modification")


def test_approval_resume_updates_the_supervisor_thread():
    graph, config = _supervisor("batch1-approval")
    planned = _start_plan(graph, config)
    interrupts = planned.get("__interrupt__", [])
    assert interrupts

    payload = interrupts[0].value
    wrong_graph_result = planner_app.invoke(
        Command(
            resume={
                "approved": True,
                "plan_id": payload.get("plan_id"),
                "plan_version": payload.get("plan_version"),
            }
        ),
        config=config,
    )

    assert wrong_graph_result.get("approval_status") == "approved"


def test_booking_followup_has_the_current_plan():
    plan_graph, plan_config = _supervisor("batch1-booking-plan")
    planned = _start_plan(plan_graph, plan_config)
    interrupts = planned.get("__interrupt__", [])
    assert interrupts
    plan = interrupts[0].value.get("plan")
    assert plan

    result = execution_app.invoke(
        {
            "approval_status": "blocked",
            "messages": [("user", "Book this plan")],
        }
    )

    assert result.get("booking_status") == "blocked"
    assert result.get("current_plan") == plan

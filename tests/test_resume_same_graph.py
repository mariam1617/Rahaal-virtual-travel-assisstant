import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from src.agents.supervisor.graph import create_supervisor_graph
from src.runner import resume_target


@pytest.fixture
def offline(monkeypatch):
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("RAG_USE_LLM", "0")
    monkeypatch.setenv("GEOCODER_PROVIDER", "mock")
    for getter in (
        "src.agents.supervisor.router.get_router_llm",
        "src.agents.feedback.router.get_feedback_router_llm",
        "src.agents.tourist_help.verification.get_verification_llm",
        "src.rag.tourist_rag.answer.get_answer_llm",
    ):
        monkeypatch.setattr(getter, lambda: None)


def test_supervisor_interrupt_resumes_approved_on_same_graph(offline):
    graph = create_supervisor_graph(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "resume-same-graph"}}

    result = graph.invoke(
        {
            "user_id": "resume-test-user",
            "messages": [("user", "Plan 3 days in Luxor, budget $400")],
            "current_intent": "unclassified",
        },
        config=config,
    )
    assert result.get("__interrupt__")

    resumed = graph.invoke(Command(resume={"approved": True}), config=config)

    assert resumed.get("approval_status") == "approved"


@pytest.mark.parametrize(
    ("use_supervisor", "expected_graph"),
    [(True, "supervisor"), (False, "planner")],
)
def test_resume_target_selects_pending_graph_and_thread(
    use_supervisor, expected_graph
):
    supervisor_graph = object()
    planner_graph = object()

    graph, config = resume_target(
        {"use_supervisor": use_supervisor, "thread_id": "resume-thread"},
        supervisor_graph,
        planner_graph,
    )

    assert graph is (
        supervisor_graph if expected_graph == "supervisor" else planner_graph
    )
    assert config == {"configurable": {"thread_id": "resume-thread"}}

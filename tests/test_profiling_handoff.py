from langgraph.checkpoint.memory import MemorySaver

from src.agents.feedback.profiling import (
    detect_missing_constraints,
    extract_constraints_from_text,
    update_session_preferences,
)
from src.agents.supervisor.graph import create_supervisor_graph
from src.db.repositories.plan_repo import PlanRepository
import src.runner as runner


def test_missing_destination_is_not_defaulted_to_cairo():
    updated = update_session_preferences({}, {"total_budget": 500.0})

    assert updated["trip_requirements"].destination == ""
    assert detect_missing_constraints(updated["trip_requirements"]) == [
        "destination",
        "duration",
    ]


def test_weekend_is_three_days_and_week_is_word_bounded():
    assert extract_constraints_from_text("a weekend trip")["duration_days"] == 3
    assert extract_constraints_from_text("one week in Luxor")["duration_days"] == 7
    assert extract_constraints_from_text("weekend plans")["duration_days"] == 3
    assert "duration_days" not in extract_constraints_from_text("weekender plans")


def test_requirements_persist_until_profiling_hands_off_to_planner(
    tmp_path, monkeypatch
):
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

    repository = PlanRepository(str(tmp_path / "profiling.sqlite"))
    monkeypatch.setattr(runner, "PlanRepository", lambda: repository)
    graph = create_supervisor_graph(checkpointer=MemorySaver())
    owner_key = "guest:profiling-session"

    first = runner.run_turn(
        graph,
        "Hi",
        owner_key=owner_key,
        config={"configurable": {"thread_id": "profiling-1"}},
    )
    saved, needs_profiling = PlanRepository(repository.db_path).load_requirements(
        owner_key
    )
    assert first["needs_profiling"] is True
    assert "city or region" in first["response"].lower()
    assert saved is not None
    assert needs_profiling is True

    second = runner.run_turn(
        graph,
        "3 days, $500",
        owner_key=owner_key,
        config={"configurable": {"thread_id": "profiling-2"}},
    )
    saved, needs_profiling = repository.load_requirements(owner_key)
    assert second["missing_constraints"] == ["destination"]
    assert "city or region" in second["response"].lower()
    assert "how many days" not in second["response"].lower()
    assert "budget" not in second["response"].lower()
    assert saved.duration_days == 3
    assert saved.total_budget == 500.0
    assert needs_profiling is True

    third = runner.run_turn(
        graph,
        "Luxor",
        owner_key=owner_key,
        config={"configurable": {"thread_id": "profiling-3"}},
    )
    assert third.get("__interrupt__")
    assert repository.load_active(owner_key)[0] is not None
    assert repository.load_requirements(owner_key) == (None, False)

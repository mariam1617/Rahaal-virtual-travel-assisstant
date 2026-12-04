import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

import src.runner as runner
from src.agents.supervisor.graph import create_supervisor_graph
from src.api import feedback as feedback_api
from src.api import planner as planner_api
from src.api import supervisor as supervisor_api
from src.api.models import PlannerRequest
from src.db.repositories.plan_repo import PlanRepository
from src.state.plan_version import plan_version
from src.state.schema import (
    GeneratedPlan,
    ItineraryDay,
    TripRequirements,
    UserPreferences,
)


def _plan(plan_id="plan-1", status="validated", activity="Karnak Temple"):
    return GeneratedPlan(
        plan_id=plan_id,
        status=status,
        days=[
            ItineraryDay(
                day_number=1,
                activities=[{"name": activity, "time": "morning"}],
            )
        ],
    )


def test_plan_repository_roundtrip_upsert_and_corrupt_row(tmp_path):
    repo = PlanRepository(str(tmp_path / "plans.sqlite"))
    first = _plan("first")
    requirements = TripRequirements(destination="Luxor", duration_days=3)

    repo.save_active("user:a", first, requirements)
    loaded_plan, loaded_requirements = repo.load_active("user:a")
    assert loaded_plan == first
    assert loaded_requirements == requirements
    restarted_repo = PlanRepository(repo.db_path)
    assert restarted_repo.load_active("user:a") == (first, requirements)

    repo.save_active("user:b", _plan("dict"), {"destination": "Cairo"})
    assert repo.load_active("user:b")[1] == TripRequirements(destination="Cairo")

    repo.save_active("user:c", GeneratedPlan(days=[ItineraryDay(day_number=1)]))
    generated_id = restarted_repo.load_active("user:c")[0].plan_id
    assert generated_id.startswith("plan_")
    assert len(generated_id) == len("plan_") + 8

    repo.save_active("user:a", _plan("second", activity="Luxor Temple"))
    assert repo.load_active("user:a")[0].plan_id == "second"

    with sqlite3.connect(repo.db_path) as conn:
        created_at = conn.execute(
            "SELECT created_at FROM plans WHERE plan_id = 'second'"
        ).fetchone()[0]

    updated = _plan("second", status="review", activity="Valley of the Kings")
    repo.save_active("user:a", updated)
    assert repo.load_active("user:a")[0] == updated
    with sqlite3.connect(repo.db_path) as conn:
        row = conn.execute(
            "SELECT created_at, plan_json FROM plans WHERE plan_id = 'second'"
        ).fetchone()
        assert row[0] == created_at
        assert json.loads(row[1])["days"][0]["activities"][0]["name"] == "Valley of the Kings"

        conn.execute("UPDATE plans SET plan_json = ? WHERE plan_id = 'second'", ("{bad json",))
        conn.commit()
    assert repo.load_active("user:a") == (None, None)


def test_plan_repository_roundtrips_itinerary_dates(tmp_path):
    repo = PlanRepository(str(tmp_path / "dated-plans.sqlite"))
    plan = GeneratedPlan(
        plan_id="dated-plan",
        start_date="2026-12-01",
        end_date="2026-12-02",
        days=[
            ItineraryDay(
                day_number=1,
                date="2026-12-01",
                activities=[{"name": "Museum", "date": "2026-12-01"}],
            )
        ],
    )
    requirements = TripRequirements(
        destination="Cairo",
        duration_days=2,
        start_date="2026-12-01",
        end_date="2026-12-02",
        total_budget=None,
    )

    repo.save_active("user:dated", plan, requirements)

    loaded_plan, loaded_requirements = repo.load_active("user:dated")
    assert loaded_plan == plan
    assert loaded_requirements == requirements


def test_plan_repository_isolates_owner_keys(tmp_path):
    repo = PlanRepository(str(tmp_path / "plans.sqlite"))
    repo.save_active("user:a", _plan("a", activity="A"))
    repo.save_active("user:b", _plan("b", activity="B"))
    repo.save_active("guest:s1", _plan("guest", activity="Guest"))

    assert repo.load_active("user:a")[0].days[0].activities[0]["name"] == "A"
    assert repo.load_active("user:b")[0].days[0].activities[0]["name"] == "B"
    assert repo.load_active("guest:s1")[0].days[0].activities[0]["name"] == "Guest"
    assert repo.load_active("guest:s2") == (None, None)

    with pytest.raises(ValueError, match="already owned"):
        repo.save_active("user:b", _plan("a", activity="replacement"))
    assert repo.load_active("user:a")[0].days[0].activities[0]["name"] == "A"


def test_guest_purge_removes_only_old_guest_rows(tmp_path):
    repo = PlanRepository(str(tmp_path / "plans.sqlite"))
    repo.save_active("guest:old", _plan("old-guest"))
    repo.save_active("guest:recent", _plan("recent-guest"))
    repo.save_active("user:old", _plan("old-user"))
    old = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    with sqlite3.connect(repo.db_path) as conn:
        conn.execute("UPDATE plans SET updated_at = ? WHERE plan_id = 'old-guest'", (old,))
        conn.execute("UPDATE plans SET updated_at = ? WHERE plan_id = 'old-user'", (old,))
        conn.commit()

    repo.save_active("guest:new", _plan("new-guest"))

    with sqlite3.connect(repo.db_path) as conn:
        remaining = {
            row[0] for row in conn.execute("SELECT plan_id FROM plans").fetchall()
        }
    assert remaining == {"recent-guest", "old-user", "new-guest"}


def test_plan_version_tracks_content_not_status():
    original = _plan()
    assert plan_version(original) == plan_version(original.model_copy())
    assert plan_version(original) == plan_version(
        original.model_copy(update={"status": "approved"})
    )
    assert plan_version(original) != plan_version(
        _plan(activity="Valley of the Kings")
    )


def test_owner_key_uses_registered_users_or_guest_sessions(monkeypatch):
    class Profiles:
        def is_registered(self, user_id):
            return user_id == "registered"

    monkeypatch.setattr(runner.ProfileService, "default", lambda: Profiles())

    assert runner.owner_key_for("registered", "session-a") == "user:registered"
    assert runner.owner_key_for("anonymous", "session-a") == "guest:session-a"


def test_planner_api_uses_a_unique_anonymous_thread_id(monkeypatch):
    class Planner:
        def __init__(self):
            self.configs = []

        def invoke(self, state, config):
            self.configs.append(config)
            return {"current_plan": _plan(), "evaluation": {}}

    planner = Planner()
    monkeypatch.setattr(planner_api, "planner_app", planner)
    request = PlannerRequest(destination="Luxor", duration_days=3)

    planner_api.create_plan(request)
    planner_api.create_plan(request)

    thread_ids = [
        config["configurable"]["thread_id"] for config in planner.configs
    ]
    assert all(thread_id.startswith("planner-anon-") for thread_id in thread_ids)
    assert len(set(thread_ids)) == 2


def test_supervisor_api_runs_only_the_new_message(monkeypatch):
    captured = {}

    def fake_run_turn(graph, user_text, **kwargs):
        captured.update(user_text=user_text, **kwargs)
        return {"response": "ok", "next_agent": "profiling"}

    monkeypatch.setattr(supervisor_api, "run_turn", fake_run_turn)
    monkeypatch.setattr(
        supervisor_api, "owner_key_for", lambda user_id, session_id: "user:api"
    )

    response = supervisor_api.supervisor_chat(
        supervisor_api.ChatRequest(
            user_id="api",
            session_id="api-session",
            message="Hi",
        )
    )

    assert response.response == "ok"
    assert captured["user_text"] == "Hi"
    assert captured["owner_key"] == "user:api"
    assert captured["extra"]["session_id"] == "api-session"
    assert "messages" not in captured["extra"]


def test_feedback_api_uses_run_turn_and_supplied_guest_session(monkeypatch):
    captured = {}
    profile = UserPreferences(user_id="guest", name="Traveler")

    monkeypatch.setattr(
        feedback_api.ProfileStore, "get_user_profile", lambda user_id: profile
    )
    monkeypatch.setattr(
        feedback_api, "owner_key_for", lambda user_id, session_id: f"guest:{session_id}"
    )

    def fake_run_turn(graph, user_text, **kwargs):
        captured.update(user_text=user_text, **kwargs)
        return {"response": "updated"}

    monkeypatch.setattr(feedback_api, "run_turn", fake_run_turn)

    response = feedback_api.process_user_feedback(
        feedback_api.FeedbackAPIRequest(
            user_id="guest",
            session_id="stable-session",
            message="Remove Karnak",
        )
    )

    assert response.response == "updated"
    assert captured["user_text"] == "Remove Karnak"
    assert captured["owner_key"] == "guest:stable-session"
    assert captured["config"]["configurable"]["thread_id"] == "feedback-guest"
    assert "messages" not in captured["extra"]


class RecordingGraph:
    def __init__(self, result=None, graph=None):
        self.result = result
        self.graph = graph
        self.state = None
        self.config = None

    def invoke(self, state, config):
        self.state = state
        self.config = config
        if self.graph is not None:
            return self.graph.invoke(state, config=config)
        return self.result


def test_run_turn_loads_plan_resets_turn_state_and_gates_requirements(
    tmp_path, monkeypatch
):
    repo = PlanRepository(str(tmp_path / "plans.sqlite"))
    plan = _plan()
    requirements = TripRequirements(destination="Luxor", duration_days=3)
    repo.save_active("user:a", plan, requirements)
    monkeypatch.setattr(runner, "PlanRepository", lambda: repo)
    config = {"configurable": {"thread_id": "turn-1"}}
    result = {"current_plan": plan, "trip_requirements": requirements}

    first_graph = RecordingGraph(result)
    runner.run_turn(
        first_graph,
        "remove Karnak",
        owner_key="user:a",
        config=config,
    )
    assert first_graph.state["messages"][0].content == "remove Karnak"
    assert first_graph.state["current_plan"] == plan
    assert "trip_requirements" not in first_graph.state
    assert first_graph.state["completed_steps"] == []
    assert first_graph.state["handoff_count"] == 0
    assert first_graph.state["repair_attempts"] == 0
    assert first_graph.state["advanced_repair_attempts"] == 0
    assert first_graph.state["booking_attempts"] == 0

    second_graph = RecordingGraph(result)
    runner.run_turn(
        second_graph,
        "continue",
        owner_key="user:a",
        config=config,
        inject_requirements=True,
    )
    assert second_graph.state["trip_requirements"] == requirements
    assert first_graph.state["completed_steps"] is not second_graph.state["completed_steps"]


def test_resume_turn_persists_without_turn_resets(tmp_path, monkeypatch):
    repo = PlanRepository(str(tmp_path / "plans.sqlite"))
    repo.save_active("user:a", _plan())
    approved_plan = _plan(status="approved")
    monkeypatch.setattr(runner, "PlanRepository", lambda: repo)
    graph = RecordingGraph({"current_plan": approved_plan})
    config = {"configurable": {"thread_id": "turn-1"}}

    runner.resume_turn(
        graph,
        {"approved": True},
        owner_key="user:a",
        config=config,
    )

    assert isinstance(graph.state, Command)
    assert graph.state.resume == {"approved": True}
    assert not hasattr(graph.state, "completed_steps")
    assert repo.load_active("user:a")[0].status == "approved"


@pytest.fixture
def offline(monkeypatch, tmp_path):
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


def test_rejected_plan_is_loaded_on_a_different_thread(
    offline, tmp_path, monkeypatch
):
    repo = PlanRepository(str(tmp_path / "plans.sqlite"))
    monkeypatch.setattr(runner, "PlanRepository", lambda: repo)
    graph = create_supervisor_graph(checkpointer=MemorySaver())
    owner_key = "guest:scenario-session"

    first_config = {"configurable": {"thread_id": "scenario-plan"}}
    planned = runner.run_turn(
        graph,
        "Plan 3 days in Luxor, budget $400",
        owner_key=owner_key,
        config=first_config,
        extra={"user_id": "scenario-user", "current_intent": "unclassified"},
    )
    assert planned.get("__interrupt__")
    assert repo.load_active(owner_key)[0] is not None

    rejected = runner.resume_turn(
        graph,
        {"approved": False},
        owner_key=owner_key,
        config=first_config,
    )
    assert rejected.get("current_plan") is not None

    recording_graph = RecordingGraph(graph=graph)
    second_config = {"configurable": {"thread_id": "scenario-followup"}}
    result = runner.run_turn(
        recording_graph,
        "remove the Karnak visit",
        owner_key=owner_key,
        config=second_config,
        extra={"user_id": "scenario-user", "current_intent": "unclassified"},
    )
    assert recording_graph.state["current_plan"] is not None
    assert "no active itinerary" not in str(result.get("response", "")).lower()

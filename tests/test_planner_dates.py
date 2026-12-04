import pytest
from pydantic import ValidationError

from src.agents.planner import draft_generator
from src.agents.planner.repairs import repair_budget_violations
from src.api import planner as planner_api
from src.api.models import PlannerRequest
from src.state.schema import GeneratedPlan, ItineraryDay, TripRequirements


def _use_offline_planner(monkeypatch):
    monkeypatch.setattr(draft_generator, "_get_planner_llm", lambda: None)
    monkeypatch.setattr(draft_generator, "get_weather_forecast", lambda _city: {})
    monkeypatch.setattr(draft_generator, "_safe_search_places", lambda **_kwargs: [])


def test_date_range_overrides_duration_and_dates_every_day(monkeypatch):
    _use_offline_planner(monkeypatch)
    requirements = TripRequirements(
        destination="Cairo",
        duration_days=1,
        start_date="2026-12-01",
        end_date="2026-12-03",
        total_budget=500.0,
    )

    result = draft_generator.draft_generator_node(
        {"trip_requirements": requirements, "messages": []}
    )
    plan = result["current_plan"]

    assert result["trip_requirements"].duration_days == 3
    assert plan.start_date == "2026-12-01"
    assert plan.end_date == "2026-12-03"
    assert [day.date for day in plan.days] == [
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
    ]
    assert all(
        activity["date"] == day.date
        for day in plan.days
        for activity in day.activities
    )


def test_same_start_and_end_date_is_one_itinerary_day():
    requirements = TripRequirements(
        destination="Cairo",
        start_date="2026-12-01",
        end_date="2026-12-01",
        total_budget=500.0,
    )

    days_count, start_date, end_date = draft_generator._resolve_trip_schedule(
        requirements
    )

    assert days_count == 1
    assert start_date is not None
    assert end_date is not None
    assert start_date == end_date
    assert start_date.isoformat() == "2026-12-01"


def test_llm_generated_plan_receives_per_day_dates(monkeypatch):
    activities = [
        draft_generator._LLMActivity(
            time_slot="morning",
            name="Museum",
            cost_usd=10.0,
        ),
        draft_generator._LLMActivity(
            time_slot="evening",
            name="Dinner",
            category="dining",
            cost_usd=10.0,
        ),
    ]
    llm_draft = draft_generator._LLMDraftPlan(
        title="Dated Cairo trip",
        days=[
            draft_generator._LLMDay(day_number=day_number, activities=activities)
            for day_number in (1, 2)
        ],
    )

    class FakeStructuredLLM:
        def invoke(self, _messages):
            return llm_draft

    class FakeLLM:
        def with_structured_output(self, _schema):
            return FakeStructuredLLM()

    monkeypatch.setattr(draft_generator, "_get_planner_llm", lambda: FakeLLM())
    monkeypatch.setattr(draft_generator, "get_weather_forecast", lambda _city: {})
    monkeypatch.setattr(draft_generator, "_safe_search_places", lambda **_kwargs: [])
    plan = draft_generator.build_draft_itinerary(
        TripRequirements(
            destination="Cairo",
            duration_days=2,
            start_date="2026-12-01",
            end_date="2026-12-02",
            total_budget=500.0,
        )
    )

    assert [day.date for day in plan.days] == ["2026-12-01", "2026-12-02"]
    assert [
        activity["date"]
        for day in plan.days
        for activity in day.activities
    ] == ["2026-12-01", "2026-12-01", "2026-12-02", "2026-12-02"]


@pytest.mark.parametrize(
    ("start_date", "end_date", "message"),
    [
        ("2026-12-01", None, "Both start_date and end_date"),
        ("2026-12-02", "2026-12-01", "on or after"),
        ("2026-12-01", "2026-12-15", "limited to 14 days"),
        ("12/01/2026", "2026-12-03", "YYYY-MM-DD"),
    ],
)
def test_invalid_date_ranges_are_rejected(start_date, end_date, message):
    requirements = TripRequirements(
        destination="Cairo",
        duration_days=3,
        start_date=start_date,
        end_date=end_date,
        total_budget=500.0,
    )

    with pytest.raises(ValueError, match=message):
        draft_generator._resolve_trip_schedule(requirements)


def test_repaired_plan_keeps_trip_dates():
    plan = GeneratedPlan(
        plan_id="dated-repair",
        start_date="2026-12-01",
        end_date="2026-12-02",
        days=[
            ItineraryDay(
                day_number=1,
                date="2026-12-01",
                activities=[{
                    "name": "Expensive Tour",
                    "time_slot": "morning",
                    "cost_usd": 80.0,
                    "transit_cost_usd": 10.0,
                }],
            )
        ],
    )

    repaired = repair_budget_violations(
        plan, target_budget=20.0, overage=70.0, destination="Cairo"
    )

    assert repaired.start_date == plan.start_date
    assert repaired.end_date == plan.end_date
    assert repaired.days[0].date == plan.days[0].date


def test_planner_api_passes_dates_and_derived_duration(monkeypatch):
    captured = {}

    class FakePlanner:
        def invoke(self, graph_input, config):
            captured.update(graph_input)
            return {}

    monkeypatch.setattr(planner_api, "planner_app", FakePlanner())
    planner_api.create_plan(
        PlannerRequest(
            destination="Cairo",
            duration_days=1,
            start_date="2026-12-01",
            end_date="2026-12-03",
        )
    )

    requirements = captured["trip_requirements"]
    assert requirements.duration_days == 3
    assert requirements.start_date == "2026-12-01"
    assert requirements.end_date == "2026-12-03"


@pytest.mark.parametrize(
    ("start_date", "end_date"),
    [
        ("2026-12-01", None),
        ("2026-12-02", "2026-12-01"),
        ("2026-12-01", "2026-12-15"),
    ],
)
def test_planner_api_rejects_invalid_date_ranges(start_date, end_date):
    with pytest.raises(ValidationError):
        PlannerRequest(
            destination="Cairo",
            start_date=start_date,
            end_date=end_date,
        )

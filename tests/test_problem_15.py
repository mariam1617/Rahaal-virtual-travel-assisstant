import pytest
from langchain_core.messages import HumanMessage
from src.state.schema import (
    GeneratedPlan,
    ItineraryDay,
    TripRequirements,
    UserPreferences,
)
from src.agents.feedback.itinerary_update import (
    parse_modification_request,
    apply_modification_to_plan,
    itinerary_modifier_node,
)


def _sample_multi_day_plan() -> GeneratedPlan:
    return GeneratedPlan(
        plan_id="test_plan_2days",
        title="2-Day Cairo Test Plan",
        days=[
            ItineraryDay(
                day_number=1,
                activities=[
                    {
                        "time_slot": "morning",
                        "name": "Giza Pyramids",
                        "category": "historical",
                        "cost_usd": 20.0,
                        "start_time": "09:00",
                        "end_time": "12:00",
                        "opening_time": "08:00",
                        "closing_time": "17:00",
                        "accessibility": ["wheelchair access"],
                    },
                    {
                        "time_slot": "evening",
                        "name": "Local Koshary Spot",
                        "category": "dining",
                        "cost_usd": 5.0,
                        "start_time": "19:00",
                        "end_time": "20:30",
                        "opening_time": "10:00",
                        "closing_time": "23:00",
                        "accessibility": ["wheelchair access"],
                    },
                ],
                estimated_cost=25.0,
            ),
            ItineraryDay(
                day_number=2,
                activities=[
                    {
                        "time_slot": "morning",
                        "name": "Egyptian Museum",
                        "category": "cultural",
                        "cost_usd": 15.0,
                        "start_time": "09:30",
                        "end_time": "12:00",
                        "opening_time": "09:00",
                        "closing_time": "17:00",
                        "accessibility": ["wheelchair access"],
                    },
                ],
                estimated_cost=15.0,
            ),
        ],
        status="validated",
    )


def test_15_1_missing_day_on_multiday_plan_asks_clarification():
    """Should NOT silently default to Day 1 when plan has >1 days and user omits day."""
    plan = _sample_multi_day_plan()
    state = {
        "current_plan": plan,
        "messages": [HumanMessage(content="Change dinner to Italian")],
    }
    result = itinerary_modifier_node(state)

    assert result["plan_modification"]["needs_clarification"] is True
    assert "which day" in result["response"].lower()
    # Original plan must remain untouched
    assert result["current_plan"].days[0].activities[1]["name"] == "Local Koshary Spot"


def test_15_2_unknown_place_does_not_fabricate_custom_entry():
    """Should NOT invent 'Custom: ...' with hardcoded $15 and accessibility tags."""
    plan = _sample_multi_day_plan()
    mod = parse_modification_request("Change dinner on day 1 to a secret rooftop spot", plan)

    assert mod.needs_clarification is True
    assert mod.replacement_name is None
    assert mod.estimated_cost_usd is None


def test_15_3_missing_target_does_not_overwrite_last_activity():
    """Should NOT overwrite the last activity when target activity does not exist on that day."""
    plan = _sample_multi_day_plan()
    state = {
        "current_plan": plan,
        "messages": [HumanMessage(content="Replace scuba diving on day 2 with felucca")],
    }
    result = itinerary_modifier_node(state)

    assert "could not find a matching activity" in result["response"].lower()
    # Day 2 only activity (Egyptian Museum) must NOT be overwritten
    assert result["current_plan"].days[1].activities[0]["name"] == "Egyptian Museum"


def test_15_4_valid_modification_runs_full_repair_and_validation_loops():
    """Valid modification should update the plan and pass budget/temporal/accessibility checks."""
    plan = _sample_multi_day_plan()
    state = {
        "current_plan": plan,
        "trip_requirements": TripRequirements(destination="Cairo", total_budget=200.0),
        "user_preferences": UserPreferences(
            user_id="user_test_1",
            name="Test User",
            accessibility_needs=["wheelchair access"],
        ),
        "messages": [HumanMessage(content="Change dinner on day 1 to Italian")],
    }
    result = itinerary_modifier_node(state)

    assert result["plan_modification"]["needs_clarification"] is False
    assert result["is_executable"] is True
    assert result["current_plan"].days[0].activities[1]["name"] == "Bella Italian Trattoria (Zamalek)"
    assert "✅" in result["response"]
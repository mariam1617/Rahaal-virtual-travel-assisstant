from src.agents.execution.booking import MAX_BOOKING_RETRIES
from src.agents.execution.graph import execution_app
from src.state.schema import GeneratedPlan, ItineraryDay, TripRequirements


def _state(booking_type="activity", **overrides):
    state = {
        "approval_status": "approved",
        "booking_attempts": 0,
        "current_plan": GeneratedPlan(
            plan_id="retry-test",
            days=[ItineraryDay(
                day_number=1,
                activities=[{
                    "name": "Museum ticket",
                    "booking_type": booking_type,
                    "date": "2026-12-01",
                }],
            )],
        ),
        "trip_requirements": TripRequirements(destination="Cairo"),
    }
    state.update(overrides)
    return state


def test_unsupported_booking_type_goes_to_fallback_after_one_attempt():
    result = execution_app.invoke(
        _state("train"),
        config={"recursion_limit": 25},
    )

    assert result["booking_status"] == "failed"
    assert result["booking_attempts"] == 1
    assert result["next_agent"] == "booking_failed"
    assert "No further booking actions" in result["response"]


def test_retryable_failure_uses_existing_attempt_limit():
    result = execution_app.invoke(
        _state(mock_booking_failure=True),
        config={"recursion_limit": 25},
    )

    assert result["booking_attempts"] == MAX_BOOKING_RETRIES
    assert result["booking_status"] == "failed"
    assert result["next_agent"] == "booking_failed"


def test_success_still_confirms_booking_and_syncs_calendar():
    result = execution_app.invoke(
        _state(),
        config={"recursion_limit": 25},
    )

    assert result["booking_status"] == "confirmed"
    assert result["calendar_status"] == "synced"
    assert result["next_agent"] == "end_execution"

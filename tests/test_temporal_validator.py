from src.agents.planner.temporal_validator import validate_temporal
from src.state.schema import GeneratedPlan, ItineraryDay


def _plan(*activities):
    return GeneratedPlan(
        days=[ItineraryDay(day_number=1, activities=list(activities))]
    )


def test_missing_start_and_end_times_return_error_without_raising():
    valid, errors = validate_temporal(_plan({
        "name": "Museum",
        "time_slot": "morning",
        "opening_time": "08:00",
        "closing_time": "18:00",
    }))

    assert valid is False
    assert errors == ["Day 1 activity 'Museum' is missing start_time or end_time."]


def test_missing_end_time_returns_error_without_raising():
    valid, errors = validate_temporal(_plan({
        "name": "Museum",
        "time_slot": "morning",
        "start_time": "09:00",
        "opening_time": "08:00",
        "closing_time": "18:00",
    }))

    assert valid is False
    assert errors == ["Day 1 activity 'Museum' is missing start_time or end_time."]


def test_missing_start_time_does_not_create_overlap_for_next_activity():
    valid, errors = validate_temporal(
        _plan(
            {
                "name": "Unscheduled",
                "end_time": "12:00",
                "opening_time": "08:00",
                "closing_time": "18:00",
            },
            {
                "name": "Museum",
                "start_time": "09:00",
                "end_time": "10:00",
                "opening_time": "08:00",
                "closing_time": "18:00",
            },
        )
    )

    assert valid is False
    assert errors == [
        "Day 1 activity 'Unscheduled' is missing start_time or end_time."
    ]


def test_fully_valid_activity_passes():
    assert validate_temporal(_plan({
        "name": "Museum",
        "time_slot": "morning",
        "start_time": "09:00",
        "end_time": "10:00",
        "opening_time": "08:00",
        "closing_time": "18:00",
    })) == (True, [])


def test_overlapping_activities_are_reported():
    valid, errors = validate_temporal(
        _plan(
            {
                "name": "First",
                "time_slot": "morning",
                "start_time": "09:00",
                "end_time": "11:00",
                "opening_time": "08:00",
                "closing_time": "18:00",
            },
            {
                "name": "Second",
                "time_slot": "morning",
                "start_time": "10:00",
                "end_time": "12:00",
                "opening_time": "08:00",
                "closing_time": "18:00",
            },
        )
    )

    assert valid is False
    assert "Day 1 contains overlapping activities." in errors


def test_activity_outside_opening_hours_is_reported():
    valid, errors = validate_temporal(_plan({
        "name": "Museum",
        "time_slot": "morning",
        "start_time": "09:00",
        "end_time": "10:00",
        "opening_time": "10:00",
        "closing_time": "18:00",
    }))

    assert valid is False
    assert errors == [
        "Day 1 activity 'Museum' is scheduled outside its opening hours."
    ]

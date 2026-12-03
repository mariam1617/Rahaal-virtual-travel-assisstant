import json

from src.agents.tourist_help import intent_resolver
from src.services.location import LocationResponse


def test_extract_coordinates_preserves_zero_latitude():
    assert intent_resolver.extract_coordinates(
        {"raw_coordinates": {"lat": 0, "lon": 31.2}}
    ) == (0.0, 31.2)


def test_paris_geocode_does_not_set_current_location(monkeypatch):
    monkeypatch.setattr(
        intent_resolver,
        "reverse_geocode",
        lambda **kwargs: LocationResponse(
            country="France",
            country_code="fr",
            formatted_address="Paris, France",
            lat=kwargs["lat"],
            lon=kwargs["lon"],
        ),
    )
    state = {
        "raw_coordinates": {"lat": 48.8566, "lon": 2.3522},
        "current_location": "Old Egypt label",
    }

    result = intent_resolver.resolve_location_node(state)

    assert "current_location" not in result
    assert result["raw_coordinates"] is None
    assert result["location_details"]["status"] == "outside_egypt"


def test_cairo_geocode_keeps_success_behavior(monkeypatch):
    monkeypatch.setattr(
        intent_resolver,
        "reverse_geocode",
        lambda **kwargs: LocationResponse(
            city="Cairo",
            neighborhood="Zamalek",
            country="Egypt",
            country_code="eg",
            lat=kwargs["lat"],
            lon=kwargs["lon"],
        ),
    )
    result = intent_resolver.resolve_location_node(
        {"raw_coordinates": {"lat": 30.0444, "lon": 31.2357}}
    )

    assert result["current_location"] == "Zamalek, Cairo"
    assert result["raw_coordinates"] is None
    assert result["location_details"]["status"] == "ok"


def test_failed_geocode_does_not_leak_unavailable_label(monkeypatch):
    monkeypatch.setattr(
        intent_resolver,
        "reverse_geocode",
        lambda **kwargs: LocationResponse(
            error="timeout", lat=kwargs["lat"], lon=kwargs["lon"]
        ),
    )

    result = intent_resolver.resolve_location_node(
        {"raw_coordinates": {"lat": 30.0444, "lon": 31.2357}}
    )

    assert "Location unavailable" not in json.dumps(result, default=str)

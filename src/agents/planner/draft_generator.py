"""
Planner Draft Generator Node (Story 3.1)
Synthesizes base tools (places search, travel times, weather forecast) into structured
candidate itineraries conforming to GeneratedPlan and ItineraryDay schemas.
Module: src/agents/planner/draft_generator.py
"""

import logging
import os
import re
import uuid
from datetime import date, timedelta
from typing import Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.agents.feedback.profiling import extract_constraints_from_text
from src.state.schema import (
    GeneratedPlan,
    ItineraryDay,
    TripRequirements,
    UserPreferences,
)
from src.tools.maps import calculate_travel_time, search_local_places
from src.tools.weather import get_weather_forecast

logger = logging.getLogger(__name__)


class _LLMActivity(BaseModel):
    time_slot: Literal["morning", "afternoon", "evening"]
    name: str
    category: str = "sightseeing"
    cost_usd: float = Field(ge=0.0)
    duration_hours: float = Field(default=2.0, gt=0.0)
    travel_from_prev_mins: int = Field(default=20, ge=0)
    transit_cost_usd: float = Field(default=4.0, ge=0.0)
    description: str = ""


class _LLMDay(BaseModel):
    day_number: int = Field(ge=1)
    activities: list[_LLMActivity] = Field(min_length=2, max_length=4)


class _LLMDraftPlan(BaseModel):
    title: str
    days: list[_LLMDay] = Field(min_length=1)


def _unwrap_pref_values(val: Any) -> list[str]:
    if isinstance(val, list):
        out: list[str] = []
        for x in val:
            raw = getattr(x, "value", x)
            s = str(raw).lower().strip()
            if s and s != "none":
                out.append(s)
        return out
    if isinstance(val, str) and val.strip() and val.strip().lower() != "none":
        return [val.lower().strip()]
    return []


def _extract_preference_terms(preferences: UserPreferences | None) -> list[str]:
    if not preferences:
        return []
    raw_items: list[str] = []
    keys = ("interests", "liked_interests", "dietary", "dietary_preferences", "travel_habits", "budget_level", "preferences")
    for key in keys:
        val = preferences.get(key) if isinstance(preferences, dict) else getattr(preferences, key, None)
        raw_items.extend(_unwrap_pref_values(val))
    return list(dict.fromkeys(raw_items))


def _extract_avoided_terms(preferences: UserPreferences | None) -> list[str]:
    if not preferences:
        return []
    val = preferences.get("avoided_interests") if isinstance(preferences, dict) else getattr(preferences, "avoided_interests", None)
    return list(dict.fromkeys(_unwrap_pref_values(val)))


def _rank_places_for_preferences(
    places: list[dict[str, Any]],
    pref_terms: list[str],
    avoided_terms: list[str] | None = None,
) -> list[dict[str, Any]]:
    avoided = avoided_terms or []
    if (not pref_terms and not avoided) or not places:
        return list(places)

    def _score(place: dict[str, Any]) -> int:
        haystack = " ".join(
            str(place.get(k, "")).lower()
            for k in ("name", "category", "description", "city")
        )
        pos = sum(1 for term in pref_terms if term in haystack)
        neg = sum(2 for term in avoided if term in haystack)
        return pos - neg

    return sorted(places, key=_score, reverse=True)


def _safe_search_places(
    destination: str,
    category: str | None = None,
    limit: int = 20,
    allow_cairo_fallback: bool = False,
) -> list[dict[str, Any]]:
    try:
        return search_local_places(
            destination=destination,
            category=category,
            limit=limit,
            allow_cairo_fallback=allow_cairo_fallback,
        )
    except TypeError:
        return search_local_places(
            destination=destination,
            category=category,
            limit=limit,
        )


def _split_destinations(destination: str) -> list[str]:
    """Split a multi-city destination string (e.g. 'Luxor & Aswan') into individual cities."""
    parts = [p.strip() for p in re.split(r"\s*(?:&|,|\band\b)\s*", destination, flags=re.IGNORECASE) if p.strip()]
    return parts or [destination.strip() or "Cairo"]


def _allocate_days_to_cities(cities: list[str], days_count: int) -> list[str]:
    """Assign each day (1..days_count) to a city, splitting evenly across multi-city trips."""
    if len(cities) <= 1 or days_count <= 1:
        return [cities[0]] * days_count
    active_cities = cities[:days_count]
    base, extra = divmod(days_count, len(active_cities))
    schedule: list[str] = []
    for idx, city in enumerate(active_cities):
        count = base + (1 if idx < extra else 0)
        schedule.extend([city] * count)
    return schedule


def _resolve_trip_schedule(
    requirements: TripRequirements,
) -> tuple[int, date | None, date | None]:
    """Resolve the effective duration and validate any explicitly supplied dates."""
    raw_start = requirements.start_date
    raw_end = requirements.end_date
    if (raw_start is None) != (raw_end is None):
        raise ValueError(
            "Both start_date and end_date are required when travel dates are supplied."
        )

    if raw_start is not None and raw_end is not None:
        start_value = raw_start.strip()
        end_value = raw_end.strip()
        if not start_value or not end_value:
            raise ValueError(
                "Both start_date and end_date are required when travel dates are supplied."
            )
        try:
            start_date = date.fromisoformat(start_value)
            end_date = date.fromisoformat(end_value)
        except ValueError as exc:
            raise ValueError("Travel dates must use the YYYY-MM-DD format.") from exc
        if start_date.isoformat() != start_value or end_date.isoformat() != end_value:
            raise ValueError("Travel dates must use the YYYY-MM-DD format.")
        if end_date < start_date:
            raise ValueError("The trip end date must be on or after the start date.")

        days_count = (end_date - start_date).days + 1
        if days_count > 14:
            raise ValueError("Trips are limited to 14 days.")
        return days_count, start_date, end_date

    days_count = requirements.duration_days or 3
    return max(1, min(int(days_count), 14)), None, None


def _get_planner_llm():
    """Instantiate an LLM for varied itinerary synthesis when an API key is configured."""
    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")
    default_model = os.getenv("DEFAULT_MODEL", "gemini-2.5-flash")

    if gemini_key:
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=default_model, google_api_key=gemini_key, temperature=0.4)
    if openai_key:
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model="gpt-4o-mini", api_key=openai_key, temperature=0.5)
    if groq_key:
        from langchain_groq import ChatGroq
        return ChatGroq(model="llama-3.3-70b-versatile", api_key=groq_key, temperature=0.6)
    return None


def _synthesize_plan_with_llm(
    *,
    destination: str,
    day_cities: list[str],
    days_count: int,
    start_date: date | None,
    total_budget: float | None,
    pref_terms: list[str],
    avoided_terms: list[str] | None = None,
    catalog_by_city: dict[str, list[dict[str, Any]]],
    weather: Any,
    user_query: str,
) -> GeneratedPlan | None:
    """Use the configured LLM to synthesize a varied, destination-grounded itinerary."""
    llm = _get_planner_llm()
    if llm is None:
        return None

    try:
        structured_llm = llm.with_structured_output(_LLMDraftPlan)
        catalog_lines: list[str] = []
        for city, items in catalog_by_city.items():
            if items:
                formatted = "; ".join(
                    f"{p.get('name')} ({p.get('category')}, ${p.get('estimated_cost_usd', 0):.0f}, {p.get('recommended_duration_hours', 2)}h)"
                    for p in items[:15]
                )
                catalog_lines.append(f"- {city}: {formatted}")
            else:
                catalog_lines.append(f"- {city}: (no pre-indexed places; propose authentic, real-world attractions & dining in {city}, Egypt)")

        day_plan_entries = []
        for i, city in enumerate(day_cities):
            date_hint = (
                f" ({start_date + timedelta(days=i):%Y-%m-%d})"
                if start_date
                else ""
            )
            day_plan_entries.append(f"Day {i + 1}{date_hint}: {city}")
        day_plan_hint = ", ".join(day_plan_entries)
        budget_hint = f"${total_budget:.0f} USD total" if total_budget else "moderate budget"
        pref_hint = ", ".join(pref_terms) if pref_terms else "balanced sightseeing, culture, and local food"
        avoid_hint = ", ".join(avoided_terms) if avoided_terms else "none"

        sys_prompt = (
            "You are Ra7al, an expert Egypt travel planner. Create a varied, realistic day-by-day itinerary "
            "strictly for the requested Egyptian destination(s). Never substitute Cairo places for other cities. "
            "Each day must have 3 activities with time_slot values 'morning', 'afternoon', and 'evening' (dining). "
            "Prefer places from the provided catalog when available, vary the selection and ordering naturally, "
            "respect dietary/accessibility/avoided preferences, and keep total costs within the user's budget."
        )
        human_prompt = (
            f"User request: {user_query or f'Plan a {days_count}-day trip to {destination}'}\n"
            f"Destination(s): {destination}\n"
            f"Duration: {days_count} days ({day_plan_hint})\n"
            f"Travel dates: {start_date.isoformat() if start_date else 'not specified'}\n"
            f"Budget: {budget_hint}\n"
            f"Preferences: {pref_hint}\n"
            f"Avoid: {avoid_hint}\n"
            f"Weather: {weather}\n"
            f"Available catalog places:\n" + "\n".join(catalog_lines)
        )
        draft: _LLMDraftPlan = structured_llm.invoke([
            SystemMessage(content=sys_prompt),
            HumanMessage(content=human_prompt),
        ])

        if not draft or not draft.days:
            return None

        # Lookup known place_ids from catalog so downstream tools/ratings can match them
        name_to_id: dict[str, str] = {}
        for items in catalog_by_city.values():
            for p in items:
                if p.get("name") and p.get("id"):
                    name_to_id[str(p["name"]).lower().strip()] = str(p["id"])

        days: list[ItineraryDay] = []
        for idx, d in enumerate(draft.days[:days_count], start=1):
            acts: list[dict[str, Any]] = []
            day_cost = 0.0
            day_date = (
                (start_date + timedelta(days=idx - 1)).isoformat()
                if start_date
                else None
            )
            for act in d.activities:
                act_dict = act.model_dump()
                act_dict["place_id"] = name_to_id.get(act.name.lower().strip())
                if day_date:
                    act_dict["date"] = day_date
                day_cost += float(act_dict["cost_usd"]) + float(act_dict["transit_cost_usd"])
                acts.append(act_dict)
            days.append(
                ItineraryDay(
                    day_number=idx,
                    activities=acts,
                    estimated_cost=round(day_cost, 2),
                    date=day_date,
                )
            )

        if len(days) != days_count:
            return None

        plan = GeneratedPlan(
            plan_id=f"plan_{uuid.uuid4().hex[:8]}",
            title=draft.title or f"{days_count}-Day Authentic Journey in {destination}",
            days=days,
            status="draft",
            start_date=start_date.isoformat() if start_date else None,
            end_date=(start_date + timedelta(days=days_count - 1)).isoformat()
            if start_date
            else None,
        )
        setattr(plan, "_weather_summary", weather)
        return plan
    except Exception as exc:
        logger.warning("LLM itinerary synthesis failed (%s); falling back to deterministic builder.", exc)
        return None


def build_draft_itinerary(
    requirements: TripRequirements,
    preferences: UserPreferences | None = None,
    user_query: str = "",
) -> GeneratedPlan:
    """
    Synthesizes tool outputs into a day-by-day candidate itinerary grounded in
    the requested destination, user preferences, and weather context.
    """
    destination = (requirements.destination or "").strip() or "Cairo"
    days_count, start_date, end_date = _resolve_trip_schedule(requirements)

    cities = _split_destinations(destination)
    day_cities = _allocate_days_to_cities(cities, days_count)

    # 1. Fetch destination weather insights & preference terms
    weather = get_weather_forecast(cities[0])
    pref_terms = _extract_preference_terms(preferences)
    avoided_terms = _extract_avoided_terms(preferences)

    # 2. Fetch candidate places per city without silent Cairo replacement
    catalog_by_city: dict[str, list[dict[str, Any]]] = {}
    attractions_by_city: dict[str, list[dict[str, Any]]] = {}
    restaurants_by_city: dict[str, list[dict[str, Any]]] = {}

    for city in dict.fromkeys(day_cities):
        places = _safe_search_places(
            destination=city,
            limit=20,
            allow_cairo_fallback=False,
        )
        catalog_by_city[city] = places
        attractions_by_city[city] = _rank_places_for_preferences(
            [p for p in places if p.get("category") != "dining"],
            pref_terms,
            avoided_terms,
        )
        restaurants_by_city[city] = _rank_places_for_preferences(
            [p for p in places if p.get("category") == "dining"],
            pref_terms,
            avoided_terms,
        )

    # 3. Prefer LLM synthesis for varied, destination-aware plans when configured
    llm_plan = _synthesize_plan_with_llm(
        destination=destination,
        day_cities=day_cities,
        days_count=days_count,
        start_date=start_date,
        total_budget=getattr(requirements, "total_budget", None),
        pref_terms=pref_terms,
        avoided_terms=avoided_terms,
        catalog_by_city=catalog_by_city,
        weather=weather,
        user_query=user_query,
    )
    if llm_plan is not None:
        return llm_plan

    # 4. Deterministic fallback (offline / tests / LLM unavailable) — strictly destination-scoped
    days: list[ItineraryDay] = []
    attr_idx_by_city: dict[str, int] = {c: 0 for c in dict.fromkeys(day_cities)}
    rest_idx_by_city: dict[str, int] = {c: 0 for c in dict.fromkeys(day_cities)}

    for day_num, day_city in enumerate(day_cities, start=1):
        day_activities: list[dict[str, Any]] = []
        day_cost = 0.0
        day_date = (
            (start_date + timedelta(days=day_num - 1)).isoformat()
            if start_date
            else None
        )
        prev_place_name = f"{day_city} Hotel"
        attractions = attractions_by_city.get(day_city, [])
        restaurants = restaurants_by_city.get(day_city, [])

        # Morning Activity
        if attractions:
            idx = attr_idx_by_city[day_city]
            morning_attr = attractions[idx % len(attractions)]
            attr_idx_by_city[day_city] = idx + 1
            travel = calculate_travel_time(prev_place_name, morning_attr["name"])

            act_cost = morning_attr.get("estimated_cost_usd", 15.0)
            transit_cost = travel.get("estimated_transit_cost_usd", 5.0)
            day_cost += (act_cost + transit_cost)

            day_activities.append({
                "time_slot": "morning",
                "place_id": morning_attr.get("id"),
                "name": morning_attr["name"],
                "category": morning_attr.get("category", "sightseeing"),
                "cost_usd": act_cost,
                "duration_hours": morning_attr.get("recommended_duration_hours", 2.5),
                "travel_from_prev_mins": travel.get("duration_minutes", 20),
                "transit_cost_usd": transit_cost,
                "description": morning_attr.get("description", ""),
            })
            prev_place_name = morning_attr["name"]
        else:
            day_activities.append({
                "time_slot": "morning",
                "place_id": None,
                "name": f"{day_city} Heritage & Landmarks Exploration (Day {day_num})",
                "category": "sightseeing",
                "cost_usd": 15.0,
                "duration_hours": 3.0,
                "travel_from_prev_mins": 15,
                "transit_cost_usd": 4.0,
                "description": f"Guided morning visit to top landmarks and scenic spots in {day_city}.",
            })
            day_cost += 19.0
            prev_place_name = f"{day_city} Center"

        # Afternoon Activity (offset by 1 when >= 2 attractions exist so day 1 doesn't always repeat)
        if attractions:
            idx = attr_idx_by_city[day_city]
            if len(attractions) >= 2 and idx % len(attractions) == (idx - 1) % len(attractions):
                idx += 1
            afternoon_attr = attractions[idx % len(attractions)]
            attr_idx_by_city[day_city] = idx + 1
            travel = calculate_travel_time(prev_place_name, afternoon_attr["name"])

            act_cost = afternoon_attr.get("estimated_cost_usd", 15.0)
            transit_cost = travel.get("estimated_transit_cost_usd", 4.0)
            day_cost += (act_cost + transit_cost)

            day_activities.append({
                "time_slot": "afternoon",
                "place_id": afternoon_attr.get("id"),
                "name": afternoon_attr["name"],
                "category": afternoon_attr.get("category", "sightseeing"),
                "cost_usd": act_cost,
                "duration_hours": afternoon_attr.get("recommended_duration_hours", 2.0),
                "travel_from_prev_mins": travel.get("duration_minutes", 20),
                "transit_cost_usd": transit_cost,
                "description": afternoon_attr.get("description", ""),
            })
            prev_place_name = afternoon_attr["name"]
        else:
            day_activities.append({
                "time_slot": "afternoon",
                "place_id": None,
                "name": f"{day_city} Local Bazaar & Waterfront Walk (Day {day_num})",
                "category": "cultural",
                "cost_usd": 5.0,
                "duration_hours": 2.5,
                "travel_from_prev_mins": 15,
                "transit_cost_usd": 3.0,
                "description": f"Explore local markets, artisan shops, and scenic walkways in {day_city}.",
            })
            day_cost += 8.0
            prev_place_name = f"{day_city} Bazaar"

        # Evening Activity (dining) — never silently substitute Cairo dining
        if restaurants:
            r_idx = rest_idx_by_city[day_city]
            dining = restaurants[r_idx % len(restaurants)]
            rest_idx_by_city[day_city] = r_idx + 1
            travel = calculate_travel_time(prev_place_name, dining["name"])

            act_cost = dining.get("estimated_cost_usd", 10.0)
            transit_cost = travel.get("estimated_transit_cost_usd", 4.0)
            day_cost += (act_cost + transit_cost)

            day_activities.append({
                "time_slot": "evening",
                "place_id": dining.get("id"),
                "name": dining["name"],
                "category": "dining",
                "cost_usd": act_cost,
                "duration_hours": dining.get("recommended_duration_hours", 1.5),
                "travel_from_prev_mins": travel.get("duration_minutes", 15),
                "transit_cost_usd": transit_cost,
                "description": dining.get("description", ""),
            })
        else:
            day_activities.append({
                "time_slot": "evening",
                "place_id": None,
                "name": f"Local Egyptian Dinner in {day_city}",
                "category": "dining",
                "cost_usd": 12.0,
                "duration_hours": 1.5,
                "travel_from_prev_mins": 15,
                "transit_cost_usd": 3.0,
                "description": f"Authentic local dining experience in {day_city}.",
            })
            day_cost += 15.0

        if day_date:
            for activity in day_activities:
                activity["date"] = day_date

        days.append(
            ItineraryDay(
                day_number=day_num,
                activities=day_activities,
                estimated_cost=round(day_cost, 2),
                date=day_date,
            )
        )

    plan_id = f"plan_{uuid.uuid4().hex[:8]}"
    title = f"{days_count}-Day Authentic Journey in {destination}"

    plan = GeneratedPlan(
        plan_id=plan_id,
        title=title,
        days=days,
        status="draft",
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
    )
    # Attach non-schema weather note via attribute if needed by summary formatter
    setattr(plan, "_weather_summary", weather)
    return plan


def _extract_last_user_text(state: dict[str, Any]) -> str:
    """Return the most recent user message text from state."""
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, tuple) and len(msg) >= 2 and str(msg[0]).lower() in ("user", "human"):
            return str(msg[1])
        if hasattr(msg, "type") and msg.type == "human":
            return str(msg.content)
        if hasattr(msg, "role") and msg.role == "user":
            return str(msg.content)
    return ""


def _extract_requirements_from_messages(state: dict[str, Any]) -> TripRequirements:
    """
    Parse TripRequirements from recent user messages when trip_requirements
    is not explicitly set or incomplete in state.
    """
    destination: str | None = None
    duration_days: int | None = None
    total_budget: float | None = None

    for msg in reversed(state.get("messages", [])):
        text = ""
        if isinstance(msg, tuple) and len(msg) >= 2 and str(msg[0]).lower() in ("user", "human"):
            text = str(msg[1])
        elif hasattr(msg, "type") and msg.type == "human":
            text = str(msg.content)
        elif hasattr(msg, "role") and msg.role == "user":
            text = str(msg.content)
        if not text.strip():
            continue

        parsed = extract_constraints_from_text(text)
        if destination is None and parsed.get("destination"):
            destination = parsed["destination"]
        if duration_days is None and parsed.get("duration_days"):
            duration_days = parsed["duration_days"]
        if total_budget is None and parsed.get("total_budget"):
            total_budget = parsed["total_budget"]

        if destination and duration_days and total_budget:
            break

    final_days = max(1, min(int(duration_days or 3), 14))
    return TripRequirements(
        destination=destination or "Cairo",
        duration_days=final_days,
        total_budget=float(total_budget or 350.0),
    )


def draft_generator_node(state: dict[str, Any]) -> dict[str, Any]:
    """
    LangGraph Node for Story 3.1:
    Builds the draft itinerary and stores it into `current_plan`.
    """
    user_query = _extract_last_user_text(state)
    parsed_from_query = extract_constraints_from_text(user_query) if user_query else {}

    raw_reqs = state.get("trip_requirements")
    if isinstance(raw_reqs, TripRequirements):
        requirements = raw_reqs
    elif isinstance(raw_reqs, dict):
        requirements = TripRequirements.model_validate(raw_reqs)
    else:
        requirements = _extract_requirements_from_messages(state)

    # If the latest user message explicitly names a new destination/duration/budget,
    # never let stale session/DB requirements override what the user just asked for.
    overrides: dict[str, Any] = {}
    if parsed_from_query.get("destination"):
        overrides["destination"] = parsed_from_query["destination"]
    if parsed_from_query.get("duration_days"):
        overrides["duration_days"] = max(1, min(int(parsed_from_query["duration_days"]), 14))
        # Clear stale start/end dates if the user changed the duration via text
        if not (requirements.start_date and requirements.end_date and requirements.duration_days == overrides["duration_days"]):
            overrides["start_date"] = None
            overrides["end_date"] = None
    if parsed_from_query.get("total_budget"):
        overrides["total_budget"] = float(parsed_from_query["total_budget"])
    if overrides:
        requirements = requirements.model_copy(update=overrides)

    has_complete_dates = bool(requirements.start_date and requirements.end_date)
    if not requirements.destination or (
        not requirements.duration_days and not has_complete_dates
    ):
        fallback_reqs = _extract_requirements_from_messages(state)
        requirements = requirements.model_copy(
            update={
                "destination": requirements.destination or fallback_reqs.destination,
                "duration_days": requirements.duration_days or fallback_reqs.duration_days,
                "total_budget": requirements.total_budget or fallback_reqs.total_budget,
            }
        )

    days_count, start_date, end_date = _resolve_trip_schedule(requirements)
    requirements = requirements.model_copy(
        update={
            "duration_days": days_count,
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
        }
    )

    preferences = state.get("user_preferences")
    plan = build_draft_itinerary(requirements, preferences, user_query=user_query)
    weather = getattr(plan, "_weather_summary", None)

    total_est_cost = sum(d.estimated_cost for d in plan.days)
    summary_lines = [
        f"**Draft Itinerary: {plan.title}**",
        f"• Total Days: {len(plan.days)}",
        f"• Total Estimated Cost: ${total_est_cost:.2f} USD",
    ]
    if isinstance(weather, dict):
        summary_lines.append(
            f"• Weather Context ({requirements.destination or 'Cairo'}): "
            f"{weather.get('summary') or weather.get('condition') or 'Seasonal climate estimate'}"
        )
    elif isinstance(weather, str) and weather.strip():
        summary_lines.append(f"• Weather Context: {weather.strip()}")
    summary_lines.append("")

    for d in plan.days:
        date_label = f" ({d.date})" if d.date else ""
        summary_lines.append(
            f"**Day {d.day_number}{date_label}** (Est: ${d.estimated_cost:.2f}):"
        )
        for act in d.activities:
            summary_lines.append(f"  - [{act['time_slot'].title()}] {act['name']} (${act['cost_usd']:.2f})")

    summary_text = "\n".join(summary_lines)
    ai_msg = AIMessage(content=summary_text)

    return {
        "trip_requirements": requirements,
        "current_plan": plan,
        "response": summary_text,
        "messages": [ai_msg],
        "next_agent": "constraint_validator",
    }


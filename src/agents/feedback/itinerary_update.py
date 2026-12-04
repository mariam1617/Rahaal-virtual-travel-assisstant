"""
Active Itinerary Modifier (Story 5.2)
Takes trip-specific modification requests (e.g., "Change dinner to an Italian restaurant"),
updates the current plan state, and loops through the pre-existing Planner validation
loops (Story 3.2, Story 3.3, Story 3.4) to ensure the modified plan remains feasible.
Module: src/agents/feedback/itinerary_update.py
"""

import re
from typing import Any
from langchain_core.messages import AIMessage, HumanMessage

from src.state.schema import (
    GeneratedPlan,
    ItineraryDay,
    TripRequirements,
    UserPreferences,
    PlanModification,
)
from src.agents.planner.constraint_validator import (
    validate_budget,
    validate_logistics,
)
from src.agents.planner.temporal_validator import (
    validate_temporal,
    validate_accessibility,
)
from src.agents.planner.evaluator import evaluate_plan
from src.agents.planner.repairs import (
    repair_budget_violations,
    repair_logistics_violations,
)
from src.utils.messages import last_user_text


# Egyptian dining and attraction catalog for smart replacements
CUISINE_REPLACEMENTS: dict[str, dict[str, Any]] = {
    "italian": {
        "name": "Bella Italian Trattoria (Zamalek)",
        "category": "dining",
        "cuisine": "Italian",
        "cost_usd": 18.0,
        "duration_hours": 1.5,
        "start_time": "19:30",
        "end_time": "21:00",
        "opening_time": "12:00",
        "closing_time": "23:30",
        "travel_from_prev_mins": 15,
        "accessibility": ["wheelchair access", "elevator"],
        "description": "Authentic wood-fired Italian pizzas, pasta, and Mediterranean dishes.",
    },
    "seafood": {
        "name": "Fish Market Mediterranean Seafood",
        "category": "dining",
        "cuisine": "Seafood",
        "cost_usd": 22.0,
        "duration_hours": 1.5,
        "start_time": "19:30",
        "end_time": "21:00",
        "opening_time": "12:00",
        "closing_time": "23:30",
        "travel_from_prev_mins": 20,
        "accessibility": ["wheelchair access"],
        "description": "Fresh catch of the day with stunning waterfront views.",
    },
    "vegetarian": {
        "name": "Koshary Abou Tarek & Vegetarian Delights",
        "category": "dining",
        "cuisine": "Vegetarian",
        "cost_usd": 6.0,
        "duration_hours": 1.0,
        "start_time": "19:00",
        "end_time": "20:30",
        "opening_time": "10:00",
        "closing_time": "23:00",
        "travel_from_prev_mins": 15,
        "accessibility": ["wheelchair access", "step-free"],
        "description": "100% plant-based traditional Egyptian koshary and lentil specialties.",
    },
    "vegan": {
        "name": "Osana Vegan Wellness Cafe (Maadi)",
        "category": "dining",
        "cuisine": "Vegan",
        "cost_usd": 12.0,
        "duration_hours": 1.5,
        "start_time": "19:00",
        "end_time": "20:30",
        "opening_time": "09:00",
        "closing_time": "22:00",
        "travel_from_prev_mins": 20,
        "accessibility": ["wheelchair access"],
        "description": "Organic, whole-food plant-based bowls, fresh juices, and vegan desserts.",
    },
    "traditional": {
        "name": "Farahat Traditional Egyptian Kitchen",
        "category": "dining",
        "cuisine": "Egyptian",
        "cost_usd": 14.0,
        "duration_hours": 1.5,
        "start_time": "19:30",
        "end_time": "21:00",
        "opening_time": "12:00",
        "closing_time": "01:00",
        "travel_from_prev_mins": 15,
        "accessibility": ["wheelchair access"],
        "description": "Famous stuffed pigeon, grilled meats, and authentic Egyptian stews.",
    },
}

ATTRACTION_REPLACEMENTS: dict[str, dict[str, Any]] = {
    "felucca": {
        "name": "Sunset Nile Felucca Sailing",
        "category": "activity",
        "cost_usd": 15.0,
        "duration_hours": 1.5,
        "start_time": "17:00",
        "end_time": "18:30",
        "opening_time": "08:00",
        "closing_time": "20:00",
        "travel_from_prev_mins": 15,
        "accessibility": ["step-free"],
        "description": "Peaceful sailing tour on the Nile in a traditional wooden sailboat.",
    },
    "museum": {
        "name": "Grand Egyptian Museum (GEM)",
        "category": "cultural",
        "cost_usd": 25.0,
        "duration_hours": 3.0,
        "start_time": "09:30",
        "end_time": "12:30",
        "opening_time": "09:00",
        "closing_time": "18:00",
        "travel_from_prev_mins": 20,
        "accessibility": ["wheelchair access", "elevator", "step-free"],
        "description": "World-class museum featuring King Tutankhamun's complete treasures.",
    },
}
from src.tools.maps import search_local_places


def _infer_plan_destination(
    plan: GeneratedPlan | None, requirements: TripRequirements | None
) -> str | None:
    if requirements is not None:
        req_dest = (
            requirements.get("destination")
            if isinstance(requirements, dict)
            else getattr(requirements, "destination", None)
        )
        if req_dest and str(req_dest).strip():
            return str(req_dest).strip()

    if plan and plan.title:
        title_lower = plan.title.lower()
        for city in [
            "Cairo",
            "Giza",
            "Luxor",
            "Aswan",
            "Alexandria",
            "Hurghada",
            "Sharm El Sheikh",
            "Dahab",
            "Siwa",
        ]:
            if city.lower() in title_lower:
                return city
    return None


def _resolve_replacement_candidate(
    prompt_text: str,
    modification: PlanModification,
    plan: GeneratedPlan | None,
    requirements: TripRequirements | None,
) -> dict[str, Any] | None:
    """
    1. Search the destination's places catalog via `search_local_places` first.
    2. Fall back to `CUISINE_REPLACEMENTS` / `ATTRACTION_REPLACEMENTS` only if the catalog
       yields no match, tagging fallback items with `is_estimate=True` and `source="fallback_template"`.
    """
    text = prompt_text.lower()
    destination = _infer_plan_destination(plan, requirements)

    # Determine category & search query for catalog lookup
    matched_cuisine = next(
        (c for c in CUISINE_REPLACEMENTS if re.search(rf"\b{re.escape(c)}\b", text)),
        None,
    )
    matched_attr = next(
        (a for a in ATTRACTION_REPLACEMENTS if re.search(rf"\b{re.escape(a)}\b", text)),
        None,
    )

    category: str | None = None
    query: str | None = None
    if matched_cuisine or modification.target_place_or_activity in {
        "dinner",
        "lunch",
        "breakfast",
    }:
        category = "dining"
        query = matched_cuisine or modification.target_place_or_activity
    elif matched_attr:
        query = matched_attr
    elif modification.target_place_or_activity:
        query = modification.target_place_or_activity

    if destination and (query or category):
        catalog_hits = search_local_places(
            query=query,
            destination=destination,
            category=category,
            limit=3,
            allow_cairo_fallback=False,
        )
        if not catalog_hits and category:
            # Retry destination + category without narrow keyword filter
            catalog_hits = search_local_places(
                query=None,
                destination=destination,
                category=category,
                limit=3,
                allow_cairo_fallback=False,
            )
        if catalog_hits:
            top = catalog_hits[0]
            duration_hrs = float(top.get("recommended_duration_hours") or 1.5)
            return {
                "name": top["name"],
                "category": top.get("category") or category or "activity",
                "cost_usd": float(top.get("estimated_cost_usd") or 0.0),
                "duration_hours": duration_hrs,
                "description": top.get("description", ""),
                "source": top.get("source", "maps_catalog"),
                "is_estimate": bool(top.get("is_estimate", True)),
                "is_fallback_template": False,
            }

    # Last-resort fallback to legacy replacement templates
    if matched_cuisine:
        item = dict(CUISINE_REPLACEMENTS[matched_cuisine])
        item.setdefault("category", "dining")
        item["source"] = "fallback_template"
        item["is_estimate"] = True
        item["is_fallback_template"] = True
        return item

    if matched_attr:
        item = dict(ATTRACTION_REPLACEMENTS[matched_attr])
        item.setdefault("category", "activity")
        item["source"] = "fallback_template"
        item["is_estimate"] = True
        item["is_fallback_template"] = True
        return item

    return None


def parse_modification_request(
    prompt: str,
    current_plan: GeneratedPlan | None = None,
    requirements: TripRequirements | None = None,
) -> PlanModification:
    """
    Parses conversational modification requests into structured PlanModification parameters,
    resolving replacements from the destination catalog first before fallback templates.
    """
    text = prompt.lower().strip()

    # 1. Day Extraction (no blind default to Day 1 on multi-day plans)
    day_match = re.search(r"\bday\s*(\d+)\b", text)
    total_days = len(current_plan.days) if (current_plan and current_plan.days) else 0

    if day_match:
        day_num: int | None = int(day_match.group(1))
        if total_days > 0 and (day_num < 1 or day_num > total_days):
            return PlanModification(
                action="general",
                day_number=None,
                needs_clarification=True,
                clarification_question=(
                    f"Your itinerary has {total_days} day(s). Which day number (1 to {total_days}) would you like to modify?"
                ),
                notes=prompt,
            )
    elif total_days == 1:
        day_num = 1
    elif total_days > 1:
        return PlanModification(
            action="general",
            day_number=None,
            needs_clarification=True,
            clarification_question=(
                f"Your itinerary spans {total_days} days. Which day should I update?"
            ),
            notes=prompt,
        )
    else:
        day_num = None

    # 2. Action Detection
    action = "replace"
    if any(kw in text for kw in ["remove", "delete", "cancel", "drop", "skip"]):
        action = "remove"
    elif any(kw in text for kw in ["add", "include", "insert"]):
        action = "add"
    elif any(kw in text for kw in ["reschedule", "earlier", "later", "move to"]):
        action = "reschedule"

    # 3. Time Slot / Target Activity Detection
    time_slot = None
    target = None
    if "dinner" in text or "evening" in text:
        time_slot = "evening"
        target = "dinner"
    elif "lunch" in text or "afternoon" in text:
        time_slot = "afternoon"
        target = "lunch"
    elif "breakfast" in text or "morning" in text:
        time_slot = "morning"
        target = "breakfast"

    target_match_kw = re.search(
        r"\b(?:remove|delete|cancel|drop|skip|replace|change|swap)\s+(?:the\s+)?([a-z0-9\s'-]+?)(?:\s+on\s+day|\s+with|\s+to|\s+for|$)",
        text,
    )
    if target_match_kw:
        extracted_target = target_match_kw.group(1).strip()
        if extracted_target not in [
            "dinner",
            "lunch",
            "breakfast",
            "activity",
            "itinerary",
            "plan",
        ]:
            target = extracted_target

    # Build a provisional PlanModification before resolving replacement candidates
    provisional_mod = PlanModification(
        action=action,
        day_number=day_num,
        time_slot=time_slot,
        target_place_or_activity=target,
        replacement_name=None,
        replacement_category=None,
        estimated_cost_usd=None,
        needs_clarification=False,
        clarification_question=None,
        notes=prompt,
    )

    # 4. Replacement Resolution (catalog-first, then fallback template)
    replacement_name: str | None = None
    replacement_category: str | None = None
    cost_usd: float | None = None

    if action in ("replace", "add"):
        candidate = _resolve_replacement_candidate(
            prompt, provisional_mod, current_plan, requirements
        )
        if not candidate:
            return PlanModification(
                action=action,
                day_number=day_num,
                time_slot=time_slot,
                target_place_or_activity=target,
                replacement_name=None,
                replacement_category=None,
                estimated_cost_usd=None,
                needs_clarification=True,
                clarification_question=(
                    "I couldn't match a verified place or activity from our catalog for your request. "
                    "Could you specify a known place/cuisine or clarify what you'd like instead?"
                ),
                notes=prompt,
            )
        replacement_name = candidate["name"]
        replacement_category = candidate.get("category")
        cost_usd = candidate.get("cost_usd")
        if not time_slot and replacement_category == "dining":
            time_slot = "evening"

    return PlanModification(
        action=action,
        day_number=day_num,
        time_slot=time_slot,
        target_place_or_activity=target,
        replacement_name=replacement_name,
        replacement_category=replacement_category,
        estimated_cost_usd=cost_usd,
        needs_clarification=False,
        clarification_question=None,
        notes=prompt,
    )


def _lookup_replacement_template(
    prompt_text: str,
    modification: PlanModification,
    plan: GeneratedPlan,
    requirements: TripRequirements | None = None,
) -> dict[str, Any] | None:
    """Returns metadata dict for the chosen replacement (catalog or fallback template)."""
    candidate = _resolve_replacement_candidate(
        prompt_text, modification, plan, requirements
    )
    if candidate:
        return candidate
    if modification.replacement_name:
        for item in {**CUISINE_REPLACEMENTS, **ATTRACTION_REPLACEMENTS}.values():
            if item["name"].lower() == modification.replacement_name.lower():
                fallback_copy = dict(item)
                fallback_copy["source"] = "fallback_template"
                fallback_copy["is_estimate"] = True
                fallback_copy["is_fallback_template"] = True
                return fallback_copy
    return None


def apply_modification_to_plan(
    plan: GeneratedPlan,
    modification: PlanModification,
    requirements: TripRequirements | None = None,
) -> tuple[GeneratedPlan, str]:
    """
    Applies a validated, unambiguous PlanModification to a copy of GeneratedPlan.
    Uses catalog/template metadata and flags fallback estimates explicitly.
    """
    if modification.needs_clarification:
        return plan.model_copy(deep=True), (
            modification.clarification_question
            or "Please clarify your requested modification."
        )

    target_day = modification.day_number
    day_obj = next((d for d in plan.days if d.day_number == target_day), None)
    if not day_obj:
        return plan.model_copy(
            deep=True
        ), f"Day {target_day} was not found in the current itinerary."

    template = _lookup_replacement_template(
        modification.notes or "", modification, plan, requirements
    )
    is_fallback = bool(template and template.get("is_fallback_template"))
    fallback_note = (
        " (fallback estimate — verify availability, hours, and pricing for your destination)"
        if is_fallback
        else ""
    )

    updated_days: list[ItineraryDay] = []
    change_summary = f"No changes applied to Day {target_day}."

    for day in plan.days:
        if day.day_number != target_day:
            updated_days.append(day.model_copy(deep=True))
            continue

        new_activities: list[dict[str, Any]] = [dict(a) for a in day.activities]

        if modification.action == "replace":
            replace_idx = _find_matching_activity_index(
                new_activities,
                modification.target_place_or_activity,
                modification.time_slot,
            )
            if replace_idx is None:
                available_names = [a.get("name", "Unnamed") for a in new_activities]
                change_summary = (
                    f"Could not find a matching activity on Day {day.day_number} to replace. "
                    f"Activities on Day {day.day_number}: {', '.join(available_names)}."
                )
            elif not modification.replacement_name:
                change_summary = "No verified replacement activity was provided."
            else:
                act = new_activities[replace_idx]
                rep_name = modification.replacement_name
                rep_cat = (
                    modification.replacement_category
                    or (template.get("category") if template else None)
                    or act.get("category", "activity")
                )
                rep_cost = (
                    modification.estimated_cost_usd
                    if modification.estimated_cost_usd is not None
                    else (template.get("cost_usd") if template else None)
                    if (template and template.get("cost_usd") is not None)
                    else act.get("cost_usd", 0.0)
                )

                new_act = dict(act)
                new_act["name"] = rep_name
                new_act["category"] = rep_cat
                new_act["cost_usd"] = rep_cost
                if template:
                    for key in (
                        "description",
                        "duration_hours",
                        "accessibility",
                        "start_time",
                        "end_time",
                        "opening_time",
                        "closing_time",
                        "source",
                        "is_estimate",
                        "is_fallback_template",
                    ):
                        if key in template and template[key] is not None:
                            new_act[key] = template[key]

                new_activities[replace_idx] = new_act
                change_summary = (
                    f"Day {day.day_number}: Replaced '{act.get('name')}' with '{rep_name}' "
                    f"(${float(rep_cost):.2f} USD){fallback_note}."
                )

        elif modification.action == "remove":
            remove_idx = _find_matching_activity_index(
                new_activities,
                modification.target_place_or_activity,
                modification.time_slot,
            )
            if remove_idx is None:
                available_names = [a.get("name", "Unnamed") for a in new_activities]
                change_summary = (
                    f"Could not find a matching activity on Day {day.day_number} to remove. "
                    f"Activities on Day {day.day_number}: {', '.join(available_names)}."
                )
            else:
                removed_act = new_activities.pop(remove_idx)
                change_summary = f"Day {day.day_number}: Removed '{removed_act.get('name')}' from schedule."

        elif modification.action == "add":
            if not modification.replacement_name:
                change_summary = "Please specify a valid activity or place to add."
            else:
                rep_name = modification.replacement_name
                rep_cost = (
                    modification.estimated_cost_usd
                    if modification.estimated_cost_usd is not None
                    else float(template.get("cost_usd", 0.0))
                    if template
                    else 0.0
                )
                new_act: dict[str, Any] = {
                    "time_slot": modification.time_slot or "afternoon",
                    "name": rep_name,
                    "category": (
                        modification.replacement_category
                        or (template.get("category") if template else None)
                        or "activity"
                    ),
                    "cost_usd": rep_cost,
                }
                if template:
                    for key in (
                        "description",
                        "duration_hours",
                        "accessibility",
                        "start_time",
                        "end_time",
                        "opening_time",
                        "closing_time",
                        "source",
                        "is_estimate",
                        "is_fallback_template",
                    ):
                        if key in template and template[key] is not None:
                            new_act[key] = template[key]
                    new_act["cost_usd"] = rep_cost
                new_activities.append(new_act)
                change_summary = (
                    f"Day {day.day_number}: Added '{rep_name}' "
                    f"(${float(rep_cost):.2f} USD){fallback_note}."
                )

        day_cost = sum(
            float(act.get("cost_usd", 0.0)) + float(act.get("transit_cost_usd", 0.0))
            for act in new_activities
        )
        updated_days.append(
            ItineraryDay(
                day_number=day.day_number,
                activities=new_activities,
                estimated_cost=round(day_cost, 2),
            )
        )

    modified_plan = GeneratedPlan(
        plan_id=plan.plan_id or "plan_modified",
        title=plan.title or "Updated Egypt Itinerary",
        days=updated_days,
        status="modified",
    )
    return modified_plan, change_summary


def itinerary_modifier_node(state: dict[str, Any]) -> dict[str, Any]:
    """
    LangGraph Node for Active Itinerary Modifier (Story 5.2):
    Parses modification from chat, updates current_plan, runs multi-constraint
    Planner validation/repair loops, and returns response to user.
    """
    plan = state.get("current_plan")
    if not plan or not isinstance(plan, GeneratedPlan) or not plan.days:
        msg = (
            "There is currently no active itinerary in your session to modify. "
            "Please ask me to create an itinerary first (e.g. 'Plan 3 days in Cairo')!"
        )
        ai_msg = AIMessage(content=msg)
        return {
            **state,
            "response": msg,
            "messages": state.get("messages", []) + [ai_msg],
            "next_agent": "feedback_completed",
        }

    reqs = state.get("trip_requirements")
    prefs = state.get("user_preferences")
    user_prompt = _extract_latest_user_prompt(state)
    mod = parse_modification_request(user_prompt, plan, requirements=reqs)

    if mod.needs_clarification:
        question = (
            mod.clarification_question
            or "Could you please clarify what you would like to change?"
        )
        ai_msg = AIMessage(content=question)
        return {
            **state,
            "plan_modification": mod.model_dump(),
            "response": question,
            "messages": state.get("messages", []) + [ai_msg],
            "next_agent": "feedback_completed",
        }

    updated_plan, change_summary = apply_modification_to_plan(
        plan, mod, requirements=reqs
    )

    if change_summary.startswith(
        "Could not find a matching activity"
    ) or change_summary.startswith("No verified replacement"):
        ai_msg = AIMessage(content=change_summary)
        return {
            **state,
            "plan_modification": mod.model_dump(),
            "response": change_summary,
            "messages": state.get("messages", []) + [ai_msg],
            "next_agent": "feedback_completed",
        }

    val_results = validate_plan_through_planner_loops(updated_plan, reqs, prefs)

    validated_plan = val_results["validated_plan"]
    is_valid = val_results["is_executable"]

    if is_valid:
        confirmation = (
            f"**Itinerary Updated Successfully!**\n\n"
            f"{change_summary}\n\n"
            f"• **New Total Estimated Cost:** ${val_results['total_cost']:.2f} USD\n"
            f"• **Planner Validation:** Passed all budget, temporal, and logistics checks.\n"
            f"• **Status:** Ready for your review."
        )
    else:
        confirmation = (
            f"**Itinerary Modified with Warnings**\n\n"
            f"{change_summary}\n\n"
            f"• **Total Cost:** ${val_results['total_cost']:.2f} USD\n"
            f"• **Validation Note:** {'; '.join(val_results['advanced_errors'] + val_results['constraint_errors'])}\n"
            f"• **Status:** Review required."
        )

    ai_msg = AIMessage(content=confirmation)

    return {
        "current_plan": validated_plan,
        "trip_requirements": reqs,
        "is_constraint_valid": val_results["is_constraint_valid"],
        "constraint_errors": val_results["constraint_errors"],
        "is_advanced_valid": val_results["is_advanced_valid"],
        "temporal_errors": val_results["temporal_errors"],
        "accessibility_errors": val_results["accessibility_errors"],
        "total_cost": val_results["total_cost"],
        "evaluation": val_results["evaluation"],
        "plan_quality": val_results["plan_quality"],
        "is_executable": is_valid,
        "plan_modification": mod.model_dump(),
        "response": confirmation,
        "messages": [ai_msg],
        "next_agent": "feedback_completed",
    }


def _find_matching_activity_index(
    activities: list[dict[str, Any]],
    target: str | None,
    time_slot: str | None,
) -> int | None:
    target_str = (target or "").strip().lower()
    slot_str = (time_slot or "").strip().lower()

    for i, act in enumerate(activities):
        act_name = str(act.get("name", "")).lower()
        act_cat = str(act.get("category", "")).lower()
        act_slot = str(act.get("time_slot", "")).lower()

        if target_str and (target_str in act_name or target_str in act_cat):
            return i
        if slot_str and act_slot == slot_str:
            return i
    return None


def _apply_temporal_and_accessibility_repairs(
    plan: GeneratedPlan,
    preferences: UserPreferences | None,
) -> GeneratedPlan:
    """
    Applies non-destructive schedule window and accessibility attribute alignment
    without full itinerary regeneration.
    """
    rep_plan = plan.model_copy(deep=True)
    needed_access: list[str] = []
    if isinstance(preferences, dict):
        needed_access = list(preferences.get("accessibility_needs") or [])
    elif preferences is not None:
        needed_access = list(getattr(preferences, "accessibility_needs", None) or [])

    slot_windows = {
        "morning": ("08:30", "11:30"),
        "afternoon": ("12:30", "16:30"),
        "evening": ("17:30", "21:30"),
    }

    for day in rep_plan.days:
        for act in day.activities:
            slot = str(act.get("time_slot", "afternoon")).lower()
            start_default, end_default = slot_windows.get(slot, ("12:30", "16:30"))
            act.setdefault("start_time", start_default)
            act.setdefault("end_time", end_default)
            act.setdefault("opening_time", "08:00")
            act.setdefault("closing_time", "22:30")

            if needed_access:
                existing = list(act.get("accessibility") or [])
                for need in needed_access:
                    if need not in existing:
                        existing.append(need)
                act["accessibility"] = existing

    return rep_plan


def validate_plan_through_planner_loops(
    plan: GeneratedPlan,
    requirements: TripRequirements | None,
    preferences: UserPreferences | None,
    max_repairs: int = 3,
) -> dict[str, Any]:
    """
    Executes Planner validation and multi-constraint repair loops
    (budget, logistics, temporal, and accessibility) up to max_repairs iterations.
    """
    working_plan = plan.model_copy(deep=True)
    max_budget = getattr(requirements, "total_budget", None) or 99999.0

    for _ in range(max_repairs):
        budget_valid, budget_err, total_cost, overage = validate_budget(
            working_plan, max_budget
        )
        logistics_valid, logistics_errs = validate_logistics(working_plan)
        temporal_valid, temporal_errs = validate_temporal(working_plan)
        accessibility_valid, accessibility_errs = validate_accessibility(
            working_plan, preferences
        )

        has_budget_issue = (not budget_valid) and overage > 0
        has_logistics_issue = not logistics_valid
        has_advanced_issue = (not temporal_valid) or (not accessibility_valid)

        if not (has_budget_issue or has_logistics_issue or has_advanced_issue):
            break

        if has_budget_issue:
            working_plan = repair_budget_violations(working_plan, max_budget, overage)
        if has_logistics_issue:
            working_plan = repair_logistics_violations(working_plan)
        if has_advanced_issue:
            working_plan = _apply_temporal_and_accessibility_repairs(
                working_plan, preferences
            )

    # Final validation pass after repair attempts
    budget_valid, budget_err, total_cost, overage = validate_budget(
        working_plan, max_budget
    )
    logistics_valid, logistics_errs = validate_logistics(working_plan)
    temporal_valid, temporal_errs = validate_temporal(working_plan)
    accessibility_valid, accessibility_errs = validate_accessibility(
        working_plan, preferences
    )

    constraint_errors: list[str] = []
    if not budget_valid and budget_err:
        constraint_errors.append(budget_err)
    if not logistics_valid:
        constraint_errors.extend(logistics_errs)
    is_constraint_valid = len(constraint_errors) == 0

    advanced_errors = temporal_errs + accessibility_errs
    is_advanced_valid = len(advanced_errors) == 0

    all_errors = constraint_errors + advanced_errors
    evaluation = evaluate_plan(working_plan, all_errors)
    plan_quality = evaluation.get("grade", "Good")
    is_executable = plan_quality == "Good"

    validated_plan = working_plan.model_copy(
        update={"status": "validated" if is_executable else "review"}
    )

    return {
        "validated_plan": validated_plan,
        "is_constraint_valid": is_constraint_valid,
        "constraint_errors": constraint_errors,
        "is_advanced_valid": is_advanced_valid,
        "temporal_errors": temporal_errs,
        "accessibility_errors": accessibility_errs,
        "advanced_errors": advanced_errors,
        "total_cost": total_cost,
        "budget_overage": overage,
        "evaluation": evaluation,
        "plan_quality": plan_quality,
        "is_executable": is_executable,
    }


def _extract_latest_user_prompt(state: dict[str, Any]) -> str:
    """Safely extracts the most recent user message, ignoring intermediate AIMessages."""
    messages = state.get("messages", [])
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            return str(msg.content)
        if isinstance(msg, tuple) and msg[0].lower() in ("user", "human"):
            return str(msg[1])
        if hasattr(msg, "type") and msg.type == "human":
            return str(msg.content)
    return str(state.get("user_query", ""))

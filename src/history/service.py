"""Business logic: record approved plans, gate + store ratings, derive preference suggestions."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from .eligibility import CAIRO, parse_date, rate_status, scheduled_end
from .questions import category_group, overall_score, questions_for, recommend_flag, validate_answers
from .ranking import place_key
from .repo import HistoryRepository

log = logging.getLogger(__name__)

INTEREST_LABEL = {"historical": "historical sites", "museum": "museums", "cultural": "cultural sites",
                  "dining": "local food", "sightseeing": "sightseeing", "nature": "nature", "activity": "outdoor activities"}


class RatingError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def _to_dict(obj: Any) -> Dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "dict"):
        return obj.dict()
    return dict(vars(obj))


def _fingerprint(plan: Dict[str, Any]) -> str:
    try:
        from src.state.plan_version import plan_version  # Batch 1 helper
        from types import SimpleNamespace
        days = [SimpleNamespace(day_number=d.get("day_number"), activities=d.get("activities", []))
                for d in plan.get("days", [])]
        return plan_version(SimpleNamespace(days=days))
    except Exception:
        days = [{"day": d.get("day_number"), "activities": d.get("activities", [])} for d in plan.get("days", [])]
        return hashlib.sha256(json.dumps(days, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()[:12]


class HistoryService:
    def __init__(self, repo: Optional[HistoryRepository] = None):
        self.repo = repo or HistoryRepository()

    # ---- recording ---------------------------------------------------------
    def record_approved(self, user_id: str, plan: Any, requirements: Any = None, status: str = "approved") -> str:
        p, req = _to_dict(plan), _to_dict(requirements)
        if not p.get("plan_id") or not p.get("days"):
            raise ValueError("plan has no plan_id/days")
        p["days"] = [_to_dict(d) for d in p["days"]]
        sd = req.get("start_date") or p.get("start_date")
        d = parse_date(sd)
        return self.repo.upsert_history(user_id, str(p["plan_id"]), _fingerprint(p), p.get("title") or "Trip",
                                        d.isoformat() if d else None, p, req or None,
                                        "booked" if status == "booked" else "approved")

    # ---- reading -----------------------------------------------------------
    def list_history(self, user_id: str) -> List[Dict[str, Any]]:
        return self.repo.list_history(user_id)

    def get_history(self, user_id: str, history_id: str, now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
        h = self.repo.get_history(user_id, history_id)
        if not h:
            return None
        ratings = {(r["day_number"], r["activity_idx"]): r for r in self.repo.list_ratings(user_id, history_id)}
        places = []
        for day in h["plan"].get("days", []):
            dn = day.get("day_number")
            for idx, act in enumerate(day.get("activities", [])):
                ok, reason = rate_status(h["start_date"], dn, act, now)
                end = scheduled_end(h["start_date"], dn, act)
                r = ratings.get((dn, idx))
                places.append({
                    "day_number": dn, "activity_idx": idx, "place_id": act.get("place_id"),
                    "name": act.get("name"), "category": act.get("category"), "time_slot": act.get("time_slot"),
                    "ratable": ok, "reason": reason, "ratable_after": end.isoformat() if end else None,
                    "rated": bool(r), "rating": r,
                })
        h["places"] = places
        return h

    def set_start_date(self, user_id: str, history_id: str, start_date: str) -> bool:
        d = parse_date(start_date)
        if d is None:
            raise ValueError("start_date must be YYYY-MM-DD")
        return self.repo.set_start_date(user_id, history_id, d.isoformat())

    # ---- rating ------------------------------------------------------------
    def submit_rating(self, user_id: str, history_id: str, day_number: int, activity_idx: int,
                      answers: Dict[str, str], now: Optional[datetime] = None) -> Dict[str, Any]:
        h = self.repo.get_history(user_id, history_id)
        if not h:
            raise RatingError("not_found", "history entry not found")
        act = self._activity(h, day_number, activity_idx)
        if act is None:
            raise RatingError("not_found", "place not found in this plan")
        ok, reason = rate_status(h["start_date"], day_number, act, now)
        if not ok:
            raise RatingError(reason, "set the trip start date first" if reason == "no_start_date"
                              else "you can rate this place after its scheduled time")
        cat = act.get("category")
        problems = validate_answers(cat, answers)
        if problems:
            raise RatingError("invalid_answers", json.dumps(problems))
        key = place_key(act)
        rid = self.repo.upsert_rating(user_id, history_id, day_number, activity_idx, act.get("place_id"), key,
                                      act.get("name") or "", cat or "", dict(answers),
                                      overall_score(answers), recommend_flag(answers))
        created = self._derive_suggestions(user_id, rid, cat, answers, act.get("name") or "")
        return {"rating_id": rid, "suggestions": created}

    @staticmethod
    def _activity(h: Dict[str, Any], day_number: int, idx: int) -> Optional[Dict[str, Any]]:
        for d in h["plan"].get("days", []):
            if d.get("day_number") == day_number:
                acts = d.get("activities", [])
                return acts[idx] if 0 <= idx < len(acts) else None
        return None

    # ---- suggestions -------------------------------------------------------
    def _profile_lists(self, user_id: str):
        try:
            from src.services.profile_service import ProfileService
            p = ProfileService.default().get_or_init(user_id)
            low = lambda xs: {str(x).lower() for x in (xs or [])}
            return low(p.liked_interests), low(p.avoided_interests), low(p.travel_habits)
        except Exception:
            return set(), set(), set()

    def _derive_suggestions(self, user_id: str, rating_id: str, category: Optional[str],
                            a: Dict[str, str], name: str) -> List[Dict[str, Any]]:
        liked, avoided, habits = self._profile_lists(user_id)
        label = INTEREST_LABEL.get((category or "").lower())
        cands = []
        if label and a["overall"] == "great" and a["recommend"] == "yes":
            if label.lower() not in liked:
                cands.append(("interest", label, "like", f"Rated '{name}' great and would recommend it"))
        elif (label and category_group(category) != "dining" and overall_score(a) <= 2 and a["recommend"] == "no"
              and a["crowds"] not in ("busy", "overcrowded")):
            if label.lower() not in avoided:
                cands.append(("interest", label, "avoid", f"Rated '{name}' poorly and would not recommend it"))
        if a["crowds"] == "overcrowded" and overall_score(a) <= 3:
            if "prefers quieter places" not in habits:
                cands.append(("travel_habit", "prefers quieter places", "like", f"'{name}' felt overcrowded"))
        out = []
        for cat, val, pol, ev in cands:
            sid = self.repo.add_suggestion(user_id, rating_id, cat, val, pol, ev)
            if sid:
                out.append({"id": sid, "category": cat, "value": val, "polarity": pol, "evidence": ev})
        return out

    def list_suggestions(self, user_id: str) -> List[Dict[str, Any]]:
        return self.repo.list_suggestions(user_id, "pending")

    def accept_suggestion(self, user_id: str, suggestion_id: str) -> Dict[str, Any]:
        s = self.repo.get_suggestion(user_id, suggestion_id)
        if not s or s["status"] != "pending":
            raise RatingError("not_found", "suggestion not found or already handled")
        try:
            from src.services.profile_service import ProfileService
            from src.state.schema import ExtractedPreferences, PreferenceItem
            item = PreferenceItem(category=s["category"], value=s["value"], polarity=s["polarity"],
                                  scope="long_term", evidence=s["evidence"] or "")
            res = ProfileService.default().apply_extracted_with_changes(user_id, ExtractedPreferences(items=[item]))
        except Exception as e:
            log.warning("accept_suggestion failed: %s", e)
            raise RatingError("profile_unavailable", "could not update your profile right now")
        self.repo.set_suggestion_status(user_id, suggestion_id, "accepted")
        return {"accepted": True, "changes": getattr(res, "changes", None)}

    def dismiss_suggestion(self, user_id: str, suggestion_id: str) -> bool:
        return self.repo.set_suggestion_status(user_id, suggestion_id, "dismissed")

    def delete_user_data(self, user_id: str) -> None:
        self.repo.delete_user_data(user_id)


_default: Optional[HistoryService] = None


def get_default_service() -> HistoryService:
    global _default
    if _default is None:
        _default = HistoryService()
    return _default

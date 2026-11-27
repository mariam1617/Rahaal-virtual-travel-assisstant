"""Deterministic in-chat flow for history + ratings. No LLM. State lives in the DB (rating_drafts),
so it survives the new-Streamlit-thread-per-message model."""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from .eligibility import parse_date
from .questions import questions_for
from .service import HistoryService, RatingError, get_default_service

_HISTORY = re.compile(r"\b(my|past|previous|old|approved)\s+(trips?|plans?|itineraries|history)\b|\btrip history\b|\bplan history\b", re.I)
_RATE = re.compile(r"\b(rate|review)\b.*\b(trip|plan|place|places|experience|visit|itinerary)\b", re.I)
_CANCEL = re.compile(r"^\s*(cancel|stop|quit|exit|never ?mind|skip)\s*[.!]?\s*$", re.I)
_START = re.compile(r"\b(start|started|starts|began|begin|begins)\b", re.I)
_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})|(\d{1,2})/(\d{1,2})/(\d{4})")
_APPLY = re.compile(r"\b(apply|accept|save)\b.*\bpreferences?\b", re.I)
_DISMISS = re.compile(r"\b(dismiss|ignore|decline|reject)\b.*\bpreferences?\b", re.I)


def _extract_date(text: str) -> Optional[date]:
    m = _DATE.search(text)
    if not m:
        return None
    if m.group(1):
        return parse_date(m.group(1))
    try:
        return date(int(m.group(4)), int(m.group(3)), int(m.group(2)))  # D/M/YYYY
    except ValueError:
        return None


class RatingChat:
    def __init__(self, service: Optional[HistoryService] = None):
        self.svc = service or get_default_service()

    @staticmethod
    def matches(text: str) -> bool:
        t = text or ""
        return bool(_HISTORY.search(t) or _RATE.search(t) or _APPLY.search(t) or _DISMISS.search(t)
                    or (_START.search(t) and _extract_date(t) and re.search(r"\b(trip|plan)\b", t, re.I)))

    # ------------------------------------------------------------------
    def handle(self, user_id: str, text: str, now: Optional[datetime] = None) -> Optional[str]:
        text = (text or "").strip()
        draft = self.svc.repo.get_draft(user_id)
        if draft:
            if _CANCEL.match(text):
                self.svc.repo.clear_draft(user_id)
                return "Okay, I cancelled the rating. Nothing was saved."
            return self._continue(user_id, draft, text, now)
        if _APPLY.search(text):
            return self._suggestions(user_id, accept=True)
        if _DISMISS.search(text):
            return self._suggestions(user_id, accept=False)
        if _START.search(text) and _extract_date(text) and re.search(r"\b(trip|plan)\b", text, re.I):
            return self._set_start(user_id, _extract_date(text))
        if _RATE.search(text):
            return self._begin_pick(user_id, now)
        if _HISTORY.search(text):
            return self._list(user_id)
        return None

    # ------------------------------------------------------------------
    def _list(self, user_id: str) -> str:
        hist = self.svc.list_history(user_id)
        if not hist:
            return "You have no approved trips yet. Once you approve a plan it will appear here."
        lines = ["Your approved trips:"]
        for i, h in enumerate(hist, 1):
            sd = h["start_date"] or "start date not set"
            lines.append(f"{i}. {h['title']} - {sd} ({h['status']})")
        lines.append("Say \"rate my trip\" to rate places you've visited.")
        return "\n".join(lines)

    def _set_start(self, user_id: str, d: date | None) -> str:
        hist = self.svc.list_history(user_id)
        if not hist or d is None:
            return "I couldn't find an approved trip to set a date for." if not hist else "I couldn't read that date. Use YYYY-MM-DD."
        target = next((h for h in hist if not h["start_date"]), hist[0])
        self.svc.set_start_date(user_id, target["history_id"], d.isoformat())
        return f"Done - \"{target['title']}\" starts on {d.isoformat()}. You can rate each place after its scheduled time."

    def _begin_pick(self, user_id: str, now: datetime | None) -> str:
        hist = self.svc.list_history(user_id)
        if not hist:
            return "You have no approved trips yet, so there is nothing to rate."
        choices: list[list[Any]] = []
        lines = []
        locked_no_date = False
        for h in hist:
            full = self.svc.get_history(user_id, h["history_id"], now)
            for p in full["places"]:
                if p["ratable"] and not p["rated"]:
                    choices.append([h["history_id"], p["day_number"], p["activity_idx"]])
                    lines.append(f"{len(choices)}. {p['name']} ({h['title']}, day {p['day_number']})")
                elif p["reason"] == "no_start_date":
                    locked_no_date = True
        if not choices:
            msg = "No places are ready to rate yet - you can rate a place after its scheduled time has passed."
            if locked_no_date:
                msg += " Tell me when the trip started (e.g. \"my trip started 2026-12-01\") to unlock ratings."
            return msg
        first = hist[0]["history_id"]
        self.svc.repo.save_draft(user_id, first, 0, 0, {"_choices": choices[:20]}, -1)
        return "Which place would you like to rate? Reply with a number (or \"cancel\").\n" + "\n".join(lines[:20])

    def _ask(self, category: Optional[str], step: int) -> str:
        qs = questions_for(category)
        q = qs[step]
        opts = "\n".join(f"{i}. {o['label']}" for i, o in enumerate(q["options"], 1))
        return f"({step + 1}/{len(qs)}) {q['text']}\n{opts}"

    def _continue(self, user_id: str, d: Dict[str, Any], text: str, now: Optional[datetime]) -> str:
        repo = self.svc.repo
        if d["step"] == -1:
            choices = d["answers"].get("_choices", [])
            m = re.match(r"^\s*#?(\d+)\s*$", text)
            if not m or not (1 <= int(m.group(1)) <= len(choices)):
                return "Please reply with one of the numbers from the list, or \"cancel\"."
            hid, dn, idx = choices[int(m.group(1)) - 1]
            h = repo.get_history(user_id, hid)
            act = self.svc._activity(h, dn, idx)
            repo.save_draft(user_id, hid, dn, idx, {}, 0)
            return f"Rating \"{act.get('name')}\".\n" + self._ask(act.get("category"), 0)

        h = repo.get_history(user_id, d["history_id"])
        act = self.svc._activity(h, d["day_number"], d["activity_idx"]) if h else None
        if not act:
            repo.clear_draft(user_id)
            return "That place is no longer available. Say \"rate my trip\" to start again."
        cat = act.get("category")
        qs = questions_for(cat)
        step = d["step"]
        q = qs[step]
        picked = self._match_option(q, text)
        if picked is None:
            return "I didn't catch that. " + self._ask(cat, step) + "\n(or say \"cancel\")"
        answers = dict(d["answers"])
        answers[q["id"]] = picked
        if step + 1 < len(qs):
            repo.save_draft(user_id, d["history_id"], d["day_number"], d["activity_idx"], answers, step + 1)
            return self._ask(cat, step + 1)
        try:
            res = self.svc.submit_rating(user_id, d["history_id"], d["day_number"], d["activity_idx"], answers, now)
        except RatingError as e:
            repo.clear_draft(user_id)
            return f"I couldn't save that rating: {e}"
        repo.clear_draft(user_id)
        msg = f"Thanks! Your rating for \"{act.get('name')}\" is saved."
        sugg = res["suggestions"]
        if sugg:
            items = "; ".join(f"{'like' if s['polarity'] == 'like' else 'avoid'} {s['value']}" for s in sugg)
            msg += f"\nBased on this, should I update your preferences? ({items}) Say \"apply preferences\" or \"dismiss preferences\"."
        return msg

    @staticmethod
    def _match_option(q: Dict[str, Any], text: str) -> Optional[str]:
        t = text.strip().lower()
        opts = q["options"]
        m = re.match(r"^#?(\d+)[.)]?$", t)
        if m and 1 <= int(m.group(1)) <= len(opts):
            return opts[int(m.group(1)) - 1]["id"]
        for o in opts:
            if t in (o["id"].lower(), o["label"].lower(), o["id"].lower().replace("_", " ")):
                return o["id"]
        return None

    def _suggestions(self, user_id: str, accept: bool) -> str:
        pending = self.svc.list_suggestions(user_id)
        if not pending:
            return "You have no pending preference suggestions."
        n = 0
        for s in pending:
            try:
                if accept:
                    self.svc.accept_suggestion(user_id, s["id"])
                else:
                    self.svc.dismiss_suggestion(user_id, s["id"])
                n += 1
            except RatingError:
                continue
        if accept:
            return f"Updated your preferences ({n} change{'s' if n != 1 else ''})."
        return f"Okay, I dismissed {n} suggestion{'s' if n != 1 else ''}."

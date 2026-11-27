"""Two tiny entry points for src/runner.py. Both swallow errors: history must never break a turn."""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

SIGN_IN_MSG = ("Trip history and place ratings are saved to your account. Please sign in or register "
               "to keep your approved trips and rate the places you visit.")


def _get(obj: Any, key: str, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def record_if_approved(owner_key: str, result: dict[str, Any], service=None) -> str | None:
    """Call from runner._persist after the active plan is saved. Registered users only."""
    logger.debug(
        f"HIST owner={owner_key} keys={list(result.keys())} "
        f"status={getattr( _get(result, 'current_plan'), 'status', None)} "
        f"approval={_get(result, 'approval_status')}"
    )
    try:
        if not owner_key or not owner_key.startswith("user:"):
            return None
        plan = _get(result, "current_plan")
        if plan is None:
            return None
        status = _get(plan, "status")
        approved = status in ("approved", "booked") or _get(result, "approval_status") == "approved"
        if not approved:
            return None
        if service is None:
            from .service import get_default_service
            service = get_default_service()
        req = _get(result, "trip_requirements")
        return service.record_approved(owner_key.split(":", 1)[1], plan, req,
                                       "booked" if status == "booked" else "approved")
    except Exception as e:
        logger.warning("history record skipped: %s", e)
        return None


def rating_reply(owner_key: str, user_text: str, service=None, now=None) -> dict[str, Any] | None:
    """Call at the top of runner.run_turn. Returns a graph-shaped result dict, or None to continue normally."""
    try:
        if os.getenv("RATINGS_CHAT_ENABLED", "1") in ("0", "false", "False"):
            return None
        from .chat import RatingChat
        is_user = bool(owner_key) and owner_key.startswith("user:")
        if not is_user:
            return _wrap(user_text, SIGN_IN_MSG) if RatingChat.matches(user_text) else None
        chat = RatingChat(service) if service else RatingChat()
        reply = chat.handle(owner_key.split(":", 1)[1], user_text, now)
        return _wrap(user_text, reply) if reply else None
    except Exception as e:
        logger.warning("rating chat skipped: %s", e)
        return None


def _wrap(user_text: str, reply: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"response": reply, "next_agent": "ratings", "handled_by": "ratings"}
    try:
        from langchain_core.messages import AIMessage, HumanMessage
        out["messages"] = [HumanMessage(content=user_text), AIMessage(content=reply)]
    except Exception:
        out["messages"] = [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
    return out

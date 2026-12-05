"""
Shared helpers for the Tourist Help nodes.
Module: src/agents/tourist_help/utils.py
"""

from typing import Any, Dict, List, Optional


def _is_human(msg: Any) -> bool:
    if isinstance(msg, tuple) and len(msg) >= 2:
        return str(msg[0]).lower() in {"human", "user"}
    if isinstance(msg, dict):
        return str(msg.get("role") or msg.get("type") or "").lower() in {"human", "user"}
    return getattr(msg, "type", None) == "human"


def _text(msg: Any) -> str:
    if isinstance(msg, tuple) and len(msg) >= 2:
        return str(msg[1]).strip()
    if isinstance(msg, dict):
        return str(msg.get("content", "")).strip()
    return str(getattr(msg, "content", "")).strip()


def human_messages(state: Dict[str, Any]) -> List[str]:
    """All non-empty human message texts, oldest first."""
    return [t for t in (_text(m) for m in state.get("messages", []) if _is_human(m)) if t]


def get_latest_user_query(state: Dict[str, Any], default: str = "") -> str:
    """
    The question of THIS turn: the latest human message.

    `state["user_query"]` is only a fallback. It is a plain-overwrite key, so reading it first
    would re-use the previous turn's question whenever a node runs before the parser (stale-state bug).
    """
    humans = human_messages(state)
    if humans:
        return humans[-1]
    return str(state.get("user_query") or default).strip()


def get_previous_user_query(state: Dict[str, Any]) -> Optional[str]:
    humans = human_messages(state)
    return humans[-2] if len(humans) >= 2 else None

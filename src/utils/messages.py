from typing import Any, Dict


def last_user_text(state: Dict[str, Any]) -> str:
    for message in reversed(state.get("messages", [])):
        if isinstance(message, tuple) and len(message) >= 2:
            if str(message[0]).lower() in {"user", "human"}:
                return str(message[1])
        elif isinstance(message, dict):
            role = str(message.get("role") or message.get("type") or "").lower()
            if role in {"user", "human"} and "content" in message:
                return str(message["content"])
        else:
            role = str(getattr(message, "type", None) or getattr(message, "role", "")).lower()
            if role in {"user", "human"} and hasattr(message, "content"):
                return str(message.content)
    return str(state.get("user_query") or "")

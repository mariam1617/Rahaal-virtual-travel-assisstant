"""When may a place be rated? Only after its scheduled end time has passed."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

try:  # tzdata is needed on Windows: pip install tzdata
    from zoneinfo import ZoneInfo
    CAIRO = ZoneInfo("Africa/Cairo")
except Exception:  # pragma: no cover
    CAIRO = timezone(timedelta(hours=2))

SLOT_END = {"morning": time(12, 0), "afternoon": time(17, 0), "evening": time(22, 0)}
DEFAULT_END = time(22, 0)
_HHMM = re.compile(r"^\s*(\d{1,2}):(\d{2})")


def _parse_hhmm(v: Any) -> Optional[time]:
    if isinstance(v, time):
        return v
    if not isinstance(v, str):
        return None
    m = _HHMM.match(v)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h == 24 and mi == 0:
        return None
    return time(h, mi) if h < 24 and mi < 60 else None


def parse_date(v: Any) -> Optional[date]:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        try:
            return date.fromisoformat(v.strip()[:10])
        except ValueError:
            return None
    return None


def scheduled_end(start_date: Any, day_number: int, activity: Dict[str, Any], tz=CAIRO) -> Optional[datetime]:
    d0 = parse_date(start_date)
    if d0 is None:
        return None
    day = d0 + timedelta(days=max(int(day_number), 1) - 1)
    end = _parse_hhmm(activity.get("end_time"))
    start = _parse_hhmm(activity.get("start_time"))
    if end is None or (start is not None and end <= start):
        slot = str(activity.get("time_slot") or "").lower()
        end = SLOT_END.get(slot, DEFAULT_END)
    return datetime.combine(day, end, tzinfo=tz)


def rate_status(start_date: Any, day_number: int, activity: Dict[str, Any],
                now: Optional[datetime] = None, tz=CAIRO) -> Tuple[bool, str]:
    end = scheduled_end(start_date, day_number, activity, tz)
    if end is None:
        return False, "no_start_date"
    now = now or datetime.now(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    return (True, "ok") if now >= end else (False, "not_yet")

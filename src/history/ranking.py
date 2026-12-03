"""Opt-in re-ranking of candidate places by the user's own past ratings.

Never mutates inputs; no-op for guests / no ratings / any error.
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

K_PLACE, K_CATEGORY, CATEGORY_WEIGHT = 1.0, 3.0, 0.5


def _get(p: Any, *names: str) -> Any:
    for n in names:
        v = p.get(n) if isinstance(p, dict) else getattr(p, n, None)
        if v not in (None, ""):
            return v
    return None


def place_key(place: Any) -> str:
    pid = _get(place, "id", "place_id")
    if pid:
        return str(pid)
    name = _get(place, "name") or ""
    return "name:" + re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", str(name).lower())).strip()


def _combined(r: Dict[str, Any]) -> float:
    return 0.7 * (r["overall"] - 3) / 2 + 0.3 * float(r["would_recommend"])


def _shrunk(vals: List[float], k: float) -> float:
    return sum(vals) / (len(vals) + k) if vals else 0.0


def rank_places(user_id: Optional[str], places: List[Any], base_score: Optional[Callable[[Any], float]] = None,
                exclude_below: Optional[float] = None, repo=None) -> List[Any]:
    """Return a new list ordered by (base_score + rating adjustment), stable on ties.

    adjustment in [-1, 1]: place-level (shrinkage K=1) plus category-level (K=3, weight .5).
    exclude_below: drop places whose adjustment is below this value (e.g. -0.6).
    """
    out = list(places or [])
    if not user_id or str(user_id).startswith("guest:") or len(out) < 1:
        return out
    try:
        if repo is None:
            from .repo import HistoryRepository
            repo = HistoryRepository()
        rows = repo.fetch_scores(user_id)
        if not rows:
            return out
        by_place, by_cat = defaultdict(list), defaultdict(list)
        for r in rows:
            by_place[r["place_key"]].append(_combined(r))
            if r.get("category"):
                by_cat[r["category"]].append(_combined(r))

        def adj(p: Any) -> float:
            a = _shrunk(by_place.get(place_key(p), []), K_PLACE)
            cat = _get(p, "category")
            if cat:
                a += CATEGORY_WEIGHT * _shrunk(by_cat.get(str(cat), []), K_CATEGORY)
            return max(-1.0, min(1.0, a))

        scored = [(i, p, adj(p)) for i, p in enumerate(out)]
        if exclude_below is not None:
            scored = [t for t in scored if t[2] >= exclude_below]
        base = base_score or (lambda p: 0.0)
        scored.sort(key=lambda t: (-(base(t[1]) + t[2]), t[0]))
        return [t[1] for t in scored]
    except Exception as e:  # never break the caller
        log.warning("rank_places skipped: %s", e)
        return out

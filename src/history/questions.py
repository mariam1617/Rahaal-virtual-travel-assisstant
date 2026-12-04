"""Pure question catalog. No I/O, no imports from the rest of the project."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

Q = Dict[str, Any]


def _q(qid: str, text: str, options: List[tuple]) -> Q:
    return {"id": qid, "text": text, "options": [{"id": i, "label": l} for i, l in options]}


CORE: List[Q] = [
    _q("overall", "Overall, how was this place?",
       [("great", "Great"), ("good", "Good"), ("okay", "Okay"), ("poor", "Poor"), ("bad", "Bad")]),
    _q("recommend", "Would you recommend it to another traveller?",
       [("yes", "Yes"), ("maybe", "Maybe"), ("no", "No")]),
    _q("value", "How was the value for money?",
       [("great_value", "Great value"), ("fair", "Fair"), ("overpriced", "Overpriced"), ("free", "It was free")]),
    _q("crowds", "How crowded was it?",
       [("quiet", "Quiet"), ("comfortable", "Comfortable"), ("busy", "Busy"), ("overcrowded", "Overcrowded")]),
    _q("time_fit", "Was the time planned here right?",
       [("too_short", "Too short"), ("just_right", "Just right"), ("too_long", "Too long")]),
]

EXTRAS: Dict[str, List[Q]] = {
    "dining": [
        _q("food_quality", "How was the food?",
           [("excellent", "Excellent"), ("good", "Good"), ("average", "Average"), ("poor", "Poor")]),
        _q("dietary_fit", "Did it suit your dietary needs?",
           [("fully", "Fully"), ("partly", "Partly"), ("no", "No"), ("na", "No special needs")]),
        _q("service", "How was the service?",
           [("great", "Great"), ("ok", "OK"), ("poor", "Poor")]),
    ],
    "sights": [
        _q("heat_queues", "How were the heat and queues?",
           [("comfortable", "Comfortable"), ("tiring", "Tiring"), ("very_hard", "Very hard")]),
        _q("guide_info", "How was the information / guiding?",
           [("very_good", "Very good"), ("ok", "OK"), ("lacking", "Lacking")]),
        _q("accessibility", "How was access (steps, paths, facilities)?",
           [("easy", "Easy"), ("some_issues", "Some issues"), ("hard", "Hard"), ("na", "Not relevant for me")]),
    ],
    "activity": [
        _q("safety", "How safe did you feel?",
           [("very_safe", "Very safe"), ("mostly", "Mostly safe"), ("uneasy", "Uneasy")]),
        _q("organization", "How well organised was it?",
           [("smooth", "Smooth"), ("ok", "OK"), ("chaotic", "Chaotic")]),
        _q("effort", "How demanding was it physically?",
           [("easy", "Easy"), ("moderate", "Moderate"), ("too_hard", "Too hard")]),
    ],
}

OVERALL_SCORE = {"great": 5, "good": 4, "okay": 3, "poor": 2, "bad": 1}
RECOMMEND_FLAG = {"yes": 1, "maybe": 0, "no": -1}


def category_group(category: Optional[str]) -> str:
    c = (category or "").strip().lower()
    if c == "dining":
        return "dining"
    if c in {"historical", "museum", "cultural", "sightseeing"}:
        return "sights"
    return "activity"


def questions_for(category: Optional[str]) -> List[Q]:
    return [dict(q, options=[dict(o) for o in q["options"]]) for q in CORE + EXTRAS[category_group(category)]]


def validate_answers(category: Optional[str], answers: Dict[str, str]) -> Dict[str, str]:
    """Return {} if valid, else {question_id: problem}. All questions are required."""
    problems: Dict[str, str] = {}
    answers = answers or {}
    known = set()
    for q in questions_for(category):
        known.add(q["id"])
        a = answers.get(q["id"])
        if a is None:
            problems[q["id"]] = "missing"
        elif a not in {o["id"] for o in q["options"]}:
            problems[q["id"]] = f"invalid option '{a}'"
    for k in answers:
        if k not in known:
            problems[k] = "unknown question"
    return problems


def overall_score(answers: Dict[str, str]) -> int:
    return OVERALL_SCORE[answers["overall"]]


def recommend_flag(answers: Dict[str, str]) -> int:
    return RECOMMEND_FLAG[answers["recommend"]]

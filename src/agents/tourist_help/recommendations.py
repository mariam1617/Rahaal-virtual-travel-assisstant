"""
Tourist Help Recommendations Node (Story 2.4)
Provides local attractions, nature spots, and dining recommendations filtered by
the requested destination and user preferences using MapsRAG (egypt_places.json).
Module: src/agents/tourist_help/recommendations.py
"""

import logging
import os
import re
from typing import Any, Dict, List, Optional

from src.rag.maps_rag import get_maps_rag
from src.rag.tourist_rag.scope import check_scope
from src.rag.tourist_rag.text import is_arabic

logger = logging.getLogger(__name__)

# Canonical destination mapping matching src/db/maps/egypt_places.json
_DESTINATION_MAP: Dict[str, str] = {
    "cairo": "Cairo",
    "giza": "Giza",
    "luxor": "Luxor",
    "aswan": "Aswan",
    "alexandria": "Alexandria",
    "hurghada": "Hurghada",
    "el gouna": "Hurghada",
    "sharm el-sheikh": "Sharm El Sheikh",
    "sharm el sheikh": "Sharm El Sheikh",
    "sharm": "Sharm El Sheikh",
    "dahab": "Dahab",
    "sinai": "Sharm El Sheikh",
    "marsa alam": "Marsa Alam",
    "fayoum": "Fayoum",
    "faiyum": "Fayoum",
    "siwa": "Western Desert",
    "western desert": "Western Desert",
    "white desert": "Western Desert",
    "bahariya": "Western Desert",
    "farafra": "Western Desert",
    # Other recognized Egypt destinations (graceful no_answer if absent in places JSON)
    "red sea": "Hurghada",
    "abu simbel": "Aswan",
    "saint catherine": "Dahab",
    "nuweiba": "Dahab",
    "taba": "Dahab",
    "marsa matruh": "Marsa Matruh",
    "safaga": "Safaga",
    "el alamein": "El Alamein",
    "suez": "Suez",
    "ismailia": "Ismailia",
    "port said": "Port Said",
    # Arabic destination names
    "القاهرة": "Cairo",
    "القاهره": "Cairo",
    "الجيزة": "Giza",
    "الجيزه": "Giza",
    "الأقصر": "Luxor",
    "الاقصر": "Luxor",
    "أسوان": "Aswan",
    "اسوان": "Aswan",
    "الإسكندرية": "Alexandria",
    "الاسكندرية": "Alexandria",
    "الاسكندريه": "Alexandria",
    "الغردقة": "Hurghada",
    "الغردقه": "Hurghada",
    "الجونة": "Hurghada",
    "شرم الشيخ": "Sharm El Sheikh",
    "شرم": "Sharm El Sheikh",
    "دهب": "Dahab",
    "الفيوم": "Fayoum",
    "مرسى علم": "Marsa Alam",
    "سيوة": "Western Desert",
    "سيوه": "Western Desert",
    "الصحراء الغربية": "Western Desert",
}

_DESTINATION_RE = re.compile(
    r"(?<![a-z\u0600-\u06FF])("
    + "|".join(re.escape(d) for d in sorted(_DESTINATION_MAP, key=len, reverse=True))
    + r")(?![a-z])",
    re.IGNORECASE,
)

_CATEGORY_PATTERNS: List[tuple[str, re.Pattern[str]]] = [
    (
        "dining",
        re.compile(
            r"\b(?:eat|food|restaurant|restaurants|dining|koshary|cafe|cafes|lunch|dinner|breakfast)\b"
            r"|أكل|اكل|طعام|مطعم|مطاعم|كشري|كافيه",
            re.I,
        ),
    ),
    (
        "historical",
        re.compile(
            r"\b(?:historical|history|ancient|monument|monuments|temple|temples|pyramid|pyramids|citadel|pharaonic)\b"
            r"|تاريخ|تاريخي|تاريخية|أثري|أثرية|معبد|أهرامات|اهرامات",
            re.I,
        ),
    ),
    (
        "museum",
        re.compile(r"\b(?:museum|museums|antiquities)\b|متحف|متاحف", re.I),
    ),
    (
        "nature",
        re.compile(
            r"\b(?:nature|natural|quiet|peaceful|relax|relaxing|calm|park|parks|garden|gardens|oasis|desert|reef|waterfall)\b"
            r"|طبيعة|طبيعي|هادئ|هادئة|هدوء|حديقة|حدائق|واحة|صحراء",
            re.I,
        ),
    ),
    (
        "cultural",
        re.compile(r"\b(?:cultural|culture|bazaar|souq|market|old\s+town)\b|ثقافة|ثقافي|سوق|خان", re.I),
    ),
    (
        "activity",
        re.compile(
            r"\b(?:activity|activities|snorkel|snorkeling|diving|cruise|felucca|boat|safari|adventure)\b"
            r"|أنشطة|انشطة|غوص|سنوركل|فلوكة|رحلة\s+نيلية",
            re.I,
        ),
    ),
]

_FAMILY_RE = re.compile(
    r"\b(?:child|children|kid|kids|family|families)\b|أطفال|اطفال|عائلة|عائلي",
    re.I,
)


def _get_latest_user_query(state: Dict[str, Any]) -> str:
    """Extract the most recent human message from state."""
    messages = state.get("messages", [])
    for msg in reversed(messages):
        if hasattr(msg, "type") and msg.type == "human":
            return str(msg.content).strip()
        if isinstance(msg, tuple) and len(msg) >= 2 and str(msg[0]).lower() in {"human", "user"}:
            return str(msg[1]).strip()
        if isinstance(msg, dict) and str(msg.get("role") or msg.get("type") or "").lower() in {"human", "user"}:
            return str(msg.get("content", "")).strip()
    return str(state.get("user_query", "") or "").strip()


def _extract_requested_destination(query: str) -> Optional[str]:
    """Extract canonical Egypt destination explicitly mentioned in the user's query."""
    m = _DESTINATION_RE.search(query)
    if not m:
        return None
    return _DESTINATION_MAP.get(m.group(1).lower(), m.group(1).title())


def _get_user_interests(state: Dict[str, Any]) -> List[str]:
    """Extract user interests from preferences if available."""
    prefs = state.get("user_preferences")
    if prefs is None:
        return []
    if hasattr(prefs, "interests"):
        return list(prefs.interests or [])
    if isinstance(prefs, dict):
        return list(prefs.get("interests", []))
    return []


def _infer_categories(query: str, interests: List[str]) -> List[str]:
    """Infer target place categories from the query (and fallback to user interests)."""
    cats = [cat for cat, rx in _CATEGORY_PATTERNS if rx.search(query)]
    if not cats and _FAMILY_RE.search(query):
        cats = ["museum", "nature", "historical", "activity"]
    if not cats and interests:
        interest_text = " ".join(interests)
        cats = [cat for cat, rx in _CATEGORY_PATTERNS if rx.search(interest_text)]
    return cats


def _build_enriched_query(user_query: str, destination: Optional[str], interests: List[str]) -> str:
    """Build a richer query string incorporating user interests without diluting explicit intent."""
    parts = [user_query]
    q_lower = user_query.lower()
    for interest in interests[:3]:
        if interest.lower() not in q_lower:
            parts.append(interest)
    return " ".join(parts)


def _search_places(
    enriched_query: str,
    destination: Optional[str],
    categories: List[str],
    k: int = 5,
):
    """Query MapsRAGStore with category + lexical/semantic fallback so valid Egypt spots are surfaced."""
    maps_rag = get_maps_rag()
    hits = []
    seen_ids = set()

    def _add(docs):
        for doc in docs:
            doc_id = doc.metadata.get("id") or doc.page_content
            if doc_id not in seen_ids:
                seen_ids.add(doc_id)
                hits.append(doc)

    # 1. Category-guided retrieval (preserves multi-intent queries like food + sights)
    for cat in categories:
        per_cat = max(2, k // max(len(categories), 1))
        found = maps_rag.search(
            enriched_query,
            record_type="place",
            destination=destination,
            category=cat,
            k=per_cat,
        )
        if not found:
            found = maps_rag.search(
                None,
                record_type="place",
                destination=destination,
                category=cat,
                k=per_cat,
            )
        _add(found)

    # 2. General query search if no categories matched or fewer than 2 hits found
    if len(hits) < 2:
        found = maps_rag.search(
            enriched_query,
            record_type="place",
            destination=destination,
            k=k,
        )
        _add(found)

    # 3. Broad destination listing fallback if lexical tokens didn't overlap (e.g. "quiet", "children")
    if not hits:
        found = maps_rag.search(
            None,
            record_type="place",
            destination=destination,
            k=k,
        )
        _add(found)

    return hits[:k]


def _format_places_deterministically(
    hits,
    location_label: Optional[str],
    arabic: bool,
) -> str:
    """Render grounded bullet list directly from retrieved egypt_places documents."""
    if arabic:
        header = (
            f"إليك أفضل الأماكن المقترحة في {location_label} من دليل رحال:"
            if location_label
            else "إليك أفضل الأماكن المقترحة في مصر من دليل رحال:"
        )
    else:
        header = (
            f"Here are recommended places in {location_label} from the Ra7al guide:"
            if location_label
            else "Here are recommended places in Egypt from the Ra7al guide:"
        )

    lines = [header]
    for doc in hits:
        m = doc.metadata
        name = m.get("name", "Place")
        city = m.get("city") or m.get("destination") or ""
        cat = m.get("category", "")
        cost = float(m.get("estimated_cost_usd", 0.0))
        dur = m.get("recommended_duration_hours", 0.0)
        desc = m.get("description", "")
        cost_str = ("مجاني" if cost == 0 else f"~${cost:.0f} USD") if arabic else ("Free" if cost == 0 else f"~${cost:.0f} USD")
        meta_bits = [bit for bit in (city, cat, cost_str, f"{dur:g}h" if dur else "") if bit]
        lines.append(f"• **{name}** ({', '.join(meta_bits)}) — {desc}")
    return "\n".join(lines)


def _format_places_with_llm(
    user_query: str,
    hits,
    location_label: Optional[str],
    arabic: bool,
) -> Optional[str]:
    """Optionally summarize retrieved places using the configured LLM while preserving exact names."""
    if os.getenv("RAG_USE_LLM", "1").lower() in ("0", "false", "no"):
        return None
    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from src.agents.tourist_help.verification import get_verification_llm

        llm = get_verification_llm()
        if llm is None:
            return None
        context = "\n\n".join(doc.page_content for doc in hits)
        lang_hint = "Arabic" if arabic else "English"
        loc_hint = f"User area/destination: {location_label}\n" if location_label else ""
        sys_msg = SystemMessage(
            content=(
                "You are Ra7al (رحال), an Egypt travel assistant. Recommend ONLY places present in the Context below. "
                "Keep the exact place names, cities, categories, and estimated costs/durations from the Context. "
                f"Reply concisely in {lang_hint} using bullet points. Never invent places, prices, or ratings."
            )
        )
        usr_msg = HumanMessage(content=f"{loc_hint}Context:\n{context}\n\nQuestion: {user_query}")
        reply = llm.invoke([sys_msg, usr_msg])
        content = getattr(reply, "content", reply)
        if isinstance(content, list):
            content = " ".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
        text = str(content).strip()
        if location_label and location_label.lower() not in text.lower():
            text = f"{location_label}:\n{text}"
        return text or None
    except Exception as exc:
        logger.debug("[RecommendationsRAG] LLM formatting skipped (%s); using deterministic list.", exc)
        return None


def recommendations_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    LangGraph node: retrieves place recommendations from MapsRAG (egypt_places.json).

    Destination priority (highest to lowest):
      1. City/region explicitly mentioned in the user query.
      2. current_location (if no destination stated in query).
    """
    user_query = _get_latest_user_query(state)
    if not user_query:
        user_query = "places to visit in Egypt"
    arabic = is_arabic(user_query)

    # 1. Scope guard for foreign destinations (e.g. "restaurants in Paris")
    scope = check_scope(user_query)
    if not scope.in_scope:
        from src.rag.tourist_rag.answer import _out_of_scope_message

        msg = _out_of_scope_message(scope.foreign_place, arabic)
        logger.info("[RecommendationsRAG] out_of_scope for query=%r", user_query)
        return {
            "retrieved_context": "",
            "candidate_response": msg,
            "response": msg,
            "retrieval_sources": [],
            "rag_status": "out_of_scope",
            "out_of_scope": True,
            "verified_response": msg,
            "is_verified": True,
            "help_domain": "recommendations",
            "current_intent": "recommendations",
            "next_agent": "recommendations_completed",
        }

    # 2. Determine destination (query > current_location)
    explicit_dest = _extract_requested_destination(user_query)
    destination = explicit_dest
    location_label = explicit_dest

    if not destination:
        loc = state.get("current_location", "")
        if loc and not str(loc).strip().lower().endswith(" unavailable"):
            destination = str(loc).strip()
            formatted = (state.get("location_details") or {}).get("formatted_address", "")
            if formatted:
                location_label = re.sub(r",\s*Egypt\s*$", "", str(formatted), flags=re.I).strip() or destination
            else:
                location_label = destination

    # 3. Infer categories & user interests
    interests = _get_user_interests(state)
    categories = _infer_categories(user_query, interests)
    enriched_query = _build_enriched_query(user_query, destination, interests)

    logger.debug(
        "[RecommendationsRAG] query=%r destination=%r categories=%r enriched=%r",
        user_query, destination, categories, enriched_query,
    )

    try:
        hits = _search_places(enriched_query, destination, categories, k=5)
    except Exception as exc:
        logger.error("[RecommendationsRAG] MapsRAG search failed: %s", exc)
        no_data_msg = (
            f"لا تتوفر لديّ ترشيحات مفصلة للأماكن{' في ' + destination if destination else ''} حالياً. "
            "يمكنك التواصل مع الخط الساخن لهيئة تنشيط السياحة على **19654**."
            if arabic
            else (
                f"I don't have detailed attraction or restaurant listings "
                f"{'for ' + destination if destination else 'in my knowledge base'} "
                "at the moment. You can call the Egyptian Tourism Authority hotline at **19654** "
                "for up-to-date recommendations."
            )
        )
        return {
            "retrieved_context": "",
            "candidate_response": no_data_msg,
            "response": no_data_msg,
            "retrieval_sources": [],
            "rag_status": "error",
            "out_of_scope": False,
            "help_domain": "recommendations",
            "current_intent": "recommendations",
            "next_agent": "recommendations_completed",
        }

    if not hits:
        dest_label = f" في {destination}" if (arabic and destination) else (f" for {destination}" if destination else (" في مصر" if arabic else " in Egypt"))
        no_data_msg = (
            f"معنديش ترشيحات أماكن مفصلة{dest_label} في قاعدة البيانات الحالية. تقدر تتصل بالخط الساخن لهيئة تنشيط السياحة على **19654**."
            if arabic
            else (
                f"I don't have detailed place recommendations{dest_label} "
                "in my current knowledge base. For up-to-date recommendations, "
                "you can call the Egyptian Tourism Authority hotline at **19654** "
                "or check the official Egypt tourism website."
            )
        )
        logger.info("[RecommendationsRAG] no_answer for destination=%r", destination)
        return {
            "retrieved_context": "",
            "candidate_response": no_data_msg,
            "response": no_data_msg,
            "retrieval_sources": [],
            "rag_status": "no_answer",
            "out_of_scope": False,
            "help_domain": "recommendations",
            "current_intent": "recommendations",
            "next_agent": "recommendations_completed",
        }

    context = "\n\n".join(doc.page_content for doc in hits)
    sources = [
        {
            "id": str(doc.metadata.get("id", "")),
            "title": str(doc.metadata.get("name", "")),
            "section": f"{doc.metadata.get('destination', '')} - {doc.metadata.get('category', '')}".strip(" -"),
            "url": "",
        }
        for doc in hits
    ]

    answer = _format_places_with_llm(user_query, hits, location_label, arabic)
    if not answer:
        answer = _format_places_deterministically(hits, location_label, arabic)

    logger.debug("[RecommendationsRAG] answered with %d places. context_len=%d", len(hits), len(context))
    return {
        "retrieved_context": context,
        "candidate_response": answer,
        "response": answer,
        "retrieval_sources": sources,
        "rag_status": "answered",
        "out_of_scope": False,
        "help_domain": "recommendations",
        "current_intent": "recommendations",
        "next_agent": "recommendations_completed",
    }


# Backward-compatible alias
recommendations_agent_node = recommendations_node

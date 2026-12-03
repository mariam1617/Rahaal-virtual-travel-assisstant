"""
Maps & Places RAG Loader + Retriever
Module: src/rag/maps_rag.py

Indexes egypt_places.json and egypt_routes.json as one-record-per-chunk
LangChain Documents with metadata filtering and offline lexical fallback.
"""

from __future__ import annotations

import json
import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_core.documents import Document

logger = logging.getLogger(__name__)

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "db" / "maps"
SOURCE_TAG = "static_catalog"


def _load_json_list(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        logger.warning("Maps RAG data file not found: %s", path)
        return []
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception as exc:
        logger.error("Failed to load Maps RAG file %s: %s", path, exc)
        return []


def build_maps_documents(data_dir: Path = DEFAULT_DATA_DIR) -> List[Document]:
    """Load places and routes into one-record-per-chunk Documents."""
    docs: List[Document] = []

    for place in _load_json_list(data_dir / "egypt_places.json"):
        text = place.get("rag_text") or (
            f"{place.get('name')} ({place.get('destination')} / {place.get('city')}, "
            f"{place.get('category')}). Estimated cost: ${place.get('estimated_cost_usd', 0):.2f} USD. "
            f"Recommended duration: {place.get('recommended_duration_hours', 0)} hours. "
            f"{place.get('description', '')}"
        )
        metadata = {
            "id": place.get("id", ""),
            "record_type": "place",
            "name": place.get("name", ""),
            "destination": place.get("destination", ""),
            "city": place.get("city", ""),
            "category": place.get("category", ""),
            "estimated_cost_usd": float(place.get("estimated_cost_usd", 0.0)),
            "recommended_duration_hours": float(place.get("recommended_duration_hours", 0.0)),
            "lat": place.get("lat"),
            "lng": place.get("lng"),
            "description": place.get("description", ""),
            "source": SOURCE_TAG,
            "is_estimate": True,
        }
        docs.append(Document(page_content=text, metadata=metadata))

    for route in _load_json_list(data_dir / "egypt_routes.json"):
        text = route.get("rag_text") or (
            f"Travel from {route.get('origin')} to {route.get('destination')}: "
            f"~{route.get('duration_mins')} minutes, {route.get('distance_km')} km, "
            f"estimated cost ${route.get('cost_usd', 0):.2f} USD."
        )
        metadata = {
            "id": route.get("id", ""),
            "record_type": "route",
            "origin": route.get("origin", ""),
            "destination": route.get("destination", ""),
            "duration_mins": int(route.get("duration_mins", 0)),
            "distance_km": float(route.get("distance_km", 0.0)),
            "estimated_cost_usd": float(route.get("cost_usd", 0.0)),
            "source": SOURCE_TAG,
            "is_estimate": True,
        }
        docs.append(Document(page_content=text, metadata=metadata))

    return docs


def _get_embeddings():
    """Return an embedding model if API keys are enabled, else None."""
    if os.getenv("RAG_USE_EMBEDDINGS", "1") == "0":
        return None
    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        from langchain_openai import OpenAIEmbeddings
        return OpenAIEmbeddings(api_key=openai_key)

    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if gemini_key:
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        return GoogleGenerativeAIEmbeddings(
            model="models/text-embedding-004",
            google_api_key=gemini_key,
        )
    return None


class MapsRAGStore:
    """Metadata-filtered vector + offline lexical retriever for Egypt places and routes."""

    def __init__(self, documents: List[Document]):
        self.documents = documents
        self.vectorstore = None
        embeddings = _get_embeddings()
        if embeddings and documents:
            try:
                from langchain_community.vectorstores import FAISS
                self.vectorstore = FAISS.from_documents(documents, embeddings)
            except Exception as exc:
                logger.warning("FAISS initialization failed; using lexical retriever: %s", exc)

    def _matches_filters(
        self,
        meta: Dict[str, Any],
        *,
        record_type: Optional[str] = None,
        destination: Optional[str] = None,
        category: Optional[str] = None,
        max_cost_usd: Optional[float] = None,
    ) -> bool:
        if record_type and meta.get("record_type") != record_type:
            return False

        if destination:
            dest_q = destination.lower().strip()
            if dest_q not in {"egypt", "all"}:
                place_dest = str(meta.get("destination", "")).lower()
                place_city = str(meta.get("city", "")).lower()
                if not (
                    dest_q in place_dest
                    or dest_q in place_city
                    or place_dest in dest_q
                ):
                    return False

        if category:
            if str(meta.get("category", "")).lower() != category.lower().strip():
                return False

        if max_cost_usd is not None:
            if float(meta.get("estimated_cost_usd", 0.0)) > float(max_cost_usd):
                return False

        return True

    def search(
        self,
        query: Optional[str] = None,
        *,
        record_type: Optional[str] = "place",
        destination: Optional[str] = None,
        category: Optional[str] = None,
        max_cost_usd: Optional[float] = None,
        k: int = 10,
    ) -> List[Document]:
        candidates = [
            doc
            for doc in self.documents
            if self._matches_filters(
                doc.metadata,
                record_type=record_type,
                destination=destination,
                category=category,
                max_cost_usd=max_cost_usd,
            )
        ]
        if not candidates:
            return []

        if not query or not query.strip():
            return candidates[:k]

        if self.vectorstore is not None:
            candidate_ids = {doc.metadata["id"] for doc in candidates}
            raw_hits = self.vectorstore.similarity_search(query, k=max(k * 3, len(candidates)))
            filtered_hits = [doc for doc in raw_hits if doc.metadata.get("id") in candidate_ids]
            if filtered_hits:
                return filtered_hits[:k]

        # Deterministic offline lexical scoring fallback
        q_tokens = set(re.findall(r"\w+", query.lower()))
        scored = []
        for idx, doc in enumerate(candidates):
            text_tokens = set(re.findall(r"\w+", doc.page_content.lower()))
            overlap = len(q_tokens & text_tokens)
            substring_bonus = 2 if query.lower().strip() in doc.page_content.lower() else 0
            scored.append((overlap + substring_bonus, -idx, doc))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        # If query had explicit tokens and zero matched, return empty rather than noise
        if q_tokens and scored[0][0] == 0:
            return []
        return [doc for _, _, doc in scored[:k]]


@lru_cache(maxsize=1)
def get_maps_rag() -> MapsRAGStore:
    return MapsRAGStore(build_maps_documents())
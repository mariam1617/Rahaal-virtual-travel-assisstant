"""
Maps & Places RAG Loader + Retriever
Module: src/rag/maps_rag.py

Indexes egypt_places.json and egypt_routes.json as one-record-per-chunk
LangChain Documents using local HuggingFaceEmbeddings + FAISS, with an
offline lexical fallback when embeddings are disabled or unavailable.
"""

from __future__ import annotations

import json
import logging
import os
import re
import typing
from functools import lru_cache
from pathlib import Path

from langchain_core.documents import Document

logger = logging.getLogger(__name__)

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "db" / "maps"
DEFAULT_EMBEDDING_MODEL = os.getenv(
    "MAPS_EMBEDDING_MODEL",
    "sentence-transformers/all-MiniLM-L6-v2",
)
SOURCE_TAG = "static_catalog"


def _load_json_list(path: Path) -> list[dict[str, typing.Any]]:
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


def build_maps_documents(data_dir: Path = DEFAULT_DATA_DIR) -> list[Document]:
    """Load places and routes into one-record-per-chunk Documents."""
    docs: list[Document] = []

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
    """Return local HuggingFaceEmbeddings unless disabled via RAG_USE_EMBEDDINGS=0."""
    
    try:
        from langchain_huggingface import HuggingFaceEmbeddings

        return HuggingFaceEmbeddings(
            model_name=DEFAULT_EMBEDDING_MODEL,
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
    except Exception as exc:
        logger.warning(
            "HuggingFaceEmbeddings unavailable (%s); falling back to lexical search.",
            exc,
        )
        return None


class MapsRAGStore:
    """Metadata-filtered HuggingFace + FAISS retriever with offline lexical fallback."""

    def __init__(self, documents: list[Document]):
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
        meta: dict[str, typing.Any],
        *,
        record_type: str | None = None,
        destination: str | None = None,
        category: str | None = None,
        max_cost_usd: float | None = None,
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
        query: str | None = None,
        *,
        record_type: str | None = "place",
        destination: str | None = None,
        category: str | None = None,
        max_cost_usd: float | None = None,
        k: int = 10,
    ) -> list[Document]:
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

        # Deterministic offline lexical scoring fallback (used when RAG_USE_EMBEDDINGS=0)
        q_tokens = set(re.findall(r"\w+", query.lower()))
        scored = []
        for idx, doc in enumerate(candidates):
            text_tokens = set(re.findall(r"\w+", doc.page_content.lower()))
            overlap = len(q_tokens & text_tokens)
            substring_bonus = 2 if query.lower().strip() in doc.page_content.lower() else 0
            scored.append((overlap + substring_bonus, -idx, doc))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        if q_tokens and scored[0][0] == 0:
            return []
        return [doc for _, _, doc in scored[:k]]


@lru_cache(maxsize=1)
def get_maps_rag() -> MapsRAGStore:
    return MapsRAGStore(build_maps_documents())
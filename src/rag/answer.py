# Re-export shim: src/rag/answer.py
# The RAG modules were placed in src/rag/tourist_rag/ but import each other
# using the shorter src.rag.* path. This shim bridges the two.
from src.rag.tourist_rag.answer import (  # noqa: F401
    ANSWER_SYSTEM_PROMPT,
    CORE_EMERGENCY_NUMBERS,
    MAX_ANSWER_CHARS,
    MAX_UNITS,
    VISA_PORTAL,
    RAGResult,
    answer_emergency_query,
    answer_tourist_query,
    extractive_answer,
    get_answer_llm,
    llm_answer,
)

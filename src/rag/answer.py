"""Compatibility alias: `src.rag.answer` is the same module object as `src.rag.tourist_rag.answer`."""
import sys
from src.rag.tourist_rag import answer as _real

sys.modules[__name__] = _real

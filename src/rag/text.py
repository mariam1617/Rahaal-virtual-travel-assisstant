"""Compatibility alias: `src.rag.text` is the same module object as `src.rag.tourist_rag.text`."""
import sys
from src.rag.tourist_rag import text as _real

sys.modules[__name__] = _real

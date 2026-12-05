"""Compatibility alias: `src.rag.scope` is the same module object as `src.rag.tourist_rag.scope`."""
import sys
from src.rag.tourist_rag import scope as _real

sys.modules[__name__] = _real

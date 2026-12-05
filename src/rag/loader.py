"""Compatibility alias: `src.rag.loader` is the same module object as `src.rag.tourist_rag.loader`."""
import sys
from src.rag.tourist_rag import loader as _real

sys.modules[__name__] = _real

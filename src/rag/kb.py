"""Compatibility alias: `src.rag.kb` is the same module object as `src.rag.tourist_rag.kb`."""
import sys
from src.rag.tourist_rag import kb as _real

sys.modules[__name__] = _real

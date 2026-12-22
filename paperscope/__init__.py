"""PaperScope – keyword search, methodology classification and filtering of research papers,
built on zaytoun/scihub.py (Google Scholar search + Sci-Hub PDF retrieval) and OpenAlex."""
from .methodology import METHOD_NAMES, RESEARCH_TYPES, classify, classify_text
from .models import Paper
from .pipeline import OPENALEX, SCHOLAR, SearchRequest, run_search

__all__ = ["Paper", "SearchRequest", "run_search", "classify", "classify_text",
           "METHOD_NAMES", "RESEARCH_TYPES", "SCHOLAR", "OPENALEX"]
__version__ = "1.0.0"

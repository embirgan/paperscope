"""Core data model shared by every part of PaperScope."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Optional


def normalize_title(title: str) -> str:
    """Lower-case, strip punctuation and collapse whitespace (used for de-duplication)."""
    t = re.sub(r"[^a-z0-9 ]+", " ", (title or "").lower())
    return re.sub(r"\s+", " ", t).strip()


def clean_doi(doi: str) -> str:
    """Return a bare DOI such as ``10.1000/xyz`` (no URL prefix), or ``""``."""
    if not doi:
        return ""
    doi = doi.strip()
    doi = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", doi, flags=re.I)
    doi = re.sub(r"^doi:\s*", "", doi, flags=re.I)
    return doi if doi.startswith("10.") else ""


DOI_IN_TEXT = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>&?#]+)", re.I)


@dataclass
class Paper:
    title: str
    authors: list[str] = field(default_factory=list)
    year: Optional[int] = None
    venue: str = ""
    abstract: str = ""          # full abstract (OpenAlex) or Scholar snippet
    doi: str = ""
    url: str = ""               # landing page
    pdf_url: str = ""           # direct / open-access PDF link if known
    citations: int = 0
    is_oa: bool = False
    pub_type: str = ""          # article, review, preprint, book-chapter ...
    language: str = ""
    keywords: list[str] = field(default_factory=list)
    topic: str = ""             # OpenAlex primary topic / field
    sources: list[str] = field(default_factory=list)  # "Google Scholar", "OpenAlex"
    source_rank: int = 0        # position in the source's result list

    # Filled in by paperscope.methodology
    methods: dict[str, float] = field(default_factory=dict)   # label -> confidence 0..1
    method_evidence: dict[str, list[str]] = field(default_factory=dict)
    primary_method: str = "Unclassified"
    research_type: str = "Unclassified"
    evidence_level: Optional[int] = None
    sample_size: Optional[int] = None
    study_subject: str = "Unspecified"

    # Filled in by paperscope.pipeline
    relevance: float = 0.0

    @property
    def key(self) -> str:
        return ("doi:" + self.doi.lower()) if self.doi else ("t:" + normalize_title(self.title))

    @property
    def citations_per_year(self) -> float:
        from datetime import date
        if not self.year:
            return 0.0
        age = max(1, date.today().year - self.year + 1)
        return round(self.citations / age, 2)

    @property
    def identifier(self) -> str:
        """Best identifier for Sci-Hub: DOI first, then the landing/PDF URL."""
        return self.doi or self.pdf_url or self.url

    def to_dict(self) -> dict:
        d = asdict(self)
        d["key"] = self.key
        d["citations_per_year"] = self.citations_per_year
        return d

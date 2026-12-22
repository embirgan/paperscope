"""Search orchestration: query sources → merge/de-duplicate → enrich → classify → rank."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Optional

import requests

from .methodology import classify
from .models import Paper
from .openalex import OpenAlexClient, merge_into
from .scihub_client import PaperScopeSciHub, ScholarBlocked

SCHOLAR = "Google Scholar"
OPENALEX = "OpenAlex"
SOURCES = [SCHOLAR, OPENALEX]


@dataclass
class SearchRequest:
    query: str
    sources: list[str] = field(default_factory=lambda: [SCHOLAR, OPENALEX])
    limit: int = 40                    # per source
    year_from: Optional[int] = None
    year_to: Optional[int] = None
    enrich: bool = True                # look Scholar hits up in OpenAlex for abstracts/DOIs
    oa_only: bool = False
    mirrors: Optional[list[str]] = None
    proxy: Optional[str] = None
    min_method_confidence: float = 0.3


@dataclass
class SearchResult:
    papers: list[Paper]
    messages: list[tuple[str, str]]    # (level, text) with level in info/warning/error


def run_search(req: SearchRequest) -> SearchResult:
    msgs: list[tuple[str, str]] = []
    collected: list[Paper] = []
    oa = OpenAlexClient()

    if SCHOLAR in req.sources:
        sh = PaperScopeSciHub(mirrors=req.mirrors, proxy=req.proxy)
        try:
            hits = sh.search_rich(req.query, limit=req.limit,
                                  year_from=req.year_from, year_to=req.year_to)
            msgs.append(("info", f"Google Scholar (scihub.py): {len(hits)} results."))
        except ScholarBlocked as exc:
            hits = getattr(exc, "partial", [])
            msgs.append(("warning", f"{exc} Kept {len(hits)} results gathered before the block. "
                                    "Try again later, set a proxy, or rely on OpenAlex."))
        except requests.RequestException as exc:
            hits = []
            msgs.append(("error", f"Google Scholar unreachable ({type(exc).__name__})."))
        if hits and req.enrich:
            n = oa.enrich(hits)
            msgs.append(("info", f"Enriched {n}/{len(hits)} Scholar results with OpenAlex metadata."))
        collected.extend(hits)

    if OPENALEX in req.sources:
        try:
            hits = oa.search(req.query, limit=req.limit, year_from=req.year_from,
                             year_to=req.year_to, oa_only=req.oa_only)
            msgs.append(("info", f"OpenAlex: {len(hits)} results."))
            collected.extend(hits)
        except requests.RequestException as exc:
            msgs.append(("error", f"OpenAlex unreachable ({type(exc).__name__})."))

    papers = deduplicate(collected)
    for p in papers:
        classify(p, req.min_method_confidence)
    score_relevance(papers, req.query)
    papers.sort(key=lambda p: -p.relevance)
    return SearchResult(papers, msgs)


def deduplicate(papers: list[Paper]) -> list[Paper]:
    """Merge records of the same work (by DOI, else normalised title)."""
    by_key: dict[str, Paper] = {}
    title_index: dict[str, str] = {}
    from .models import normalize_title
    for p in papers:
        t = "t:" + normalize_title(p.title)
        k = p.key if p.key in by_key else title_index.get(t, p.key)
        if k in by_key:
            existing = by_key[k]
            existing.source_rank = min(existing.source_rank or 999, p.source_rank or 999)
            merge_into(existing, p)
        else:
            by_key[k] = p
        title_index[t] = k
    return list(by_key.values())


_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "of", "and", "or", "in", "on", "for", "to", "with", "by", "is", "at"}


def score_relevance(papers: list[Paper], query: str) -> None:
    """Score 0–100: query-term coverage in title/abstract + source rank + citation impact."""
    terms = [t for t in _WORD.findall(query.lower()) if t not in _STOP]
    phrase = query.lower().strip().strip('"')
    max_cites = max([p.citations for p in papers] or [1]) or 1
    for p in papers:
        title, abstract = p.title.lower(), p.abstract.lower()
        if terms:
            cover_t = sum(t in title for t in terms) / len(terms)
            cover_a = sum(t in abstract for t in terms) / len(terms)
        else:
            cover_t = cover_a = 0
        phrase_bonus = 0.15 if phrase and len(terms) > 1 and phrase in (title + " " + abstract) else 0
        rank_score = 1 / math.log2(1 + max(1, p.source_rank or 50))
        cite_score = math.log1p(p.citations) / math.log1p(max_cites)
        multi_source = 0.05 if len(p.sources) > 1 else 0
        s = (0.35 * cover_t + 0.2 * cover_a + 0.2 * rank_score + 0.2 * cite_score
             + phrase_bonus + multi_source)
        p.relevance = round(min(1.0, s) * 100, 1)

"""OpenAlex client: a free scholarly index (no API key) used to

* search when Google Scholar is blocked or for larger result sets, and
* enrich Scholar hits with full abstracts, DOIs, open-access links, types and topics,
  which the methodology classifier needs to work well.
"""
from __future__ import annotations

import difflib
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import requests

from .models import Paper, clean_doi, normalize_title

API = "https://api.openalex.org/works"
FIELDS = ",".join([
    "id", "doi", "display_name", "publication_year", "cited_by_count", "type", "language",
    "open_access", "primary_location", "best_oa_location", "authorships",
    "abstract_inverted_index", "keywords", "primary_topic",
])


class OpenAlexClient:
    def __init__(self, timeout: float = 25.0, mailto: Optional[str] = None):
        self.sess = requests.Session()
        self.sess.headers["User-Agent"] = "PaperScope/1.0 (research paper explorer)"
        self.timeout = timeout
        # Optional: set OPENALEX_MAILTO to join OpenAlex's faster "polite pool".
        self.mailto = mailto or os.environ.get("OPENALEX_MAILTO")

    def _get(self, params: dict) -> dict:
        if self.mailto:
            params["mailto"] = self.mailto
        r = self.sess.get(API, params=params, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def search(self, query: str, limit: int = 50, year_from: Optional[int] = None,
               year_to: Optional[int] = None, oa_only: bool = False) -> list[Paper]:
        filters = []
        if year_from:
            filters.append(f"from_publication_date:{year_from}-01-01")
        if year_to:
            filters.append(f"to_publication_date:{year_to}-12-31")
        if oa_only:
            filters.append("is_oa:true")
        papers: list[Paper] = []
        cursor = "*"
        while len(papers) < limit and cursor:
            params = {"search": query, "per-page": min(200, limit - len(papers)),
                      "cursor": cursor, "select": FIELDS}
            if filters:
                params["filter"] = ",".join(filters)
            data = self._get(params)
            results = data.get("results", [])
            if not results:
                break
            for w in results:
                p = work_to_paper(w)
                p.source_rank = len(papers) + 1
                papers.append(p)
            cursor = data.get("meta", {}).get("next_cursor")
        return papers[:limit]

    def lookup(self, paper: Paper) -> Optional[Paper]:
        """Find the OpenAlex record for a (Scholar) paper by DOI, else by fuzzy title."""
        try:
            if paper.doi:
                r = self.sess.get(f"{API}/doi:{paper.doi}", params={"select": FIELDS},
                                  timeout=self.timeout)
                if r.ok:
                    return work_to_paper(r.json())
            data = self._get({"filter": f"title.search:{_safe_title(paper.title)}",
                              "per-page": 3, "select": FIELDS})
            best, best_score = None, 0.0
            for w in data.get("results", []):
                score = difflib.SequenceMatcher(
                    None, normalize_title(paper.title), normalize_title(w.get("display_name") or "")
                ).ratio()
                if score > best_score:
                    best, best_score = w, score
            if best is not None and best_score >= 0.85:
                return work_to_paper(best)
        except (requests.RequestException, ValueError):
            pass
        return None

    def enrich(self, papers: list[Paper], workers: int = 6) -> int:
        """Merge OpenAlex metadata into ``papers`` in place. Returns how many matched."""
        with ThreadPoolExecutor(max_workers=workers) as pool:
            matches = list(pool.map(self.lookup, papers))
        n = 0
        for p, m in zip(papers, matches):
            if m:
                merge_into(p, m)
                n += 1
        return n


# ---------------------------------------------------------------------------- helpers
def _safe_title(title: str) -> str:
    # commas and colons have meaning in OpenAlex filter syntax
    return normalize_title(title)[:250]


def reconstruct_abstract(inv: Optional[dict]) -> str:
    """OpenAlex stores abstracts as an inverted index {word: [positions]}."""
    if not inv:
        return ""
    slots: dict[int, str] = {}
    for word, positions in inv.items():
        for pos in positions:
            slots[pos] = word
    return " ".join(slots[i] for i in sorted(slots))


def work_to_paper(w: dict) -> Paper:
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    oa = w.get("open_access") or {}
    best_oa = w.get("best_oa_location") or {}
    topic = w.get("primary_topic") or {}
    return Paper(
        title=(w.get("display_name") or "").strip(),
        authors=[(a.get("author") or {}).get("display_name", "")
                 for a in (w.get("authorships") or []) if a.get("author")],
        year=w.get("publication_year"),
        venue=src.get("display_name") or "",
        abstract=reconstruct_abstract(w.get("abstract_inverted_index")),
        doi=clean_doi(w.get("doi") or ""),
        url=loc.get("landing_page_url") or w.get("doi") or w.get("id") or "",
        pdf_url=best_oa.get("pdf_url") or loc.get("pdf_url") or "",
        citations=w.get("cited_by_count") or 0,
        is_oa=bool(oa.get("is_oa")),
        pub_type=w.get("type") or "",
        language=w.get("language") or "",
        keywords=[k.get("display_name", "") for k in (w.get("keywords") or [])],
        topic=" › ".join(x for x in [
            (topic.get("field") or {}).get("display_name", ""),
            topic.get("display_name", "")] if x),
        sources=["OpenAlex"],
    )


def merge_into(target: Paper, extra: Paper) -> None:
    """Fill gaps in ``target`` with data from ``extra`` (keeps the better of each field)."""
    if len(extra.abstract) > len(target.abstract):
        target.abstract = extra.abstract
    for attr in ("doi", "venue", "pdf_url", "pub_type", "language", "topic", "url"):
        if not getattr(target, attr) and getattr(extra, attr):
            setattr(target, attr, getattr(extra, attr))
    if not target.year:
        target.year = extra.year
    if len(extra.authors) > len(target.authors):
        target.authors = extra.authors
    if not target.keywords:
        target.keywords = extra.keywords
    target.citations = max(target.citations, extra.citations)
    target.is_oa = target.is_oa or extra.is_oa
    for s in extra.sources:
        if s not in target.sources:
            target.sources.append(s)

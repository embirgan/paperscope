"""Turn papers into a DataFrame and apply the dashboard's filters."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

from .models import Paper

SORT_OPTIONS = {
    "Relevance": ("relevance", False),
    "Most cited": ("citations", False),
    "Citations per year": ("citations_per_year", False),
    "Newest": ("year", False),
    "Oldest": ("year", True),
    "Methodology confidence": ("primary_confidence", False),
    "Strongest evidence": ("evidence_level", True),
    "Largest sample": ("sample_size", False),
}


def to_frame(papers: list[Paper]) -> pd.DataFrame:
    rows = []
    for p in papers:
        d = p.to_dict()
        d["authors_str"] = ", ".join(p.authors[:6]) + (" et al." if len(p.authors) > 6 else "")
        d["first_author"] = p.authors[0] if p.authors else ""
        d["method_list"] = list(p.methods.keys())
        d["primary_confidence"] = p.methods.get(p.primary_method, 0.0)
        d["source_str"] = " + ".join(p.sources)
        d["has_pdf"] = bool(p.pdf_url)
        d["has_abstract"] = len(p.abstract) > 200
        rows.append(d)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
    df["sample_size"] = pd.to_numeric(df["sample_size"], errors="coerce").astype("Int64")
    df["evidence_level"] = pd.to_numeric(df["evidence_level"], errors="coerce").astype("Int64")
    return df


@dataclass
class FilterSpec:
    year_range: Optional[tuple[int, int]] = None
    include_unknown_year: bool = True
    min_citations: int = 0
    methods: list[str] = field(default_factory=list)
    methods_mode: str = "any"           # "any" | "all"
    exclude_methods: list[str] = field(default_factory=list)
    min_confidence: float = 0.0
    research_types: list[str] = field(default_factory=list)
    max_evidence_level: Optional[int] = None   # e.g. 3 → only levels 1–3
    study_subjects: list[str] = field(default_factory=list)
    min_sample: Optional[int] = None
    oa_only: bool = False
    pdf_only: bool = False
    doi_only: bool = False
    abstract_only: bool = False
    sources: list[str] = field(default_factory=list)
    pub_types: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    venue_contains: str = ""
    author_contains: str = ""
    must_include: str = ""              # comma separated, any term must appear
    must_exclude: str = ""              # comma separated, none may appear
    sort_by: str = "Relevance"


def _terms(s: str) -> list[str]:
    return [t.strip().lower() for t in (s or "").split(",") if t.strip()]


def apply_filters(df: pd.DataFrame, f: FilterSpec) -> pd.DataFrame:
    if df.empty:
        return df
    m = pd.Series(True, index=df.index)

    if f.year_range:
        lo, hi = f.year_range
        in_range = df["year"].between(lo, hi).fillna(False).astype(bool)
        m &= in_range | (df["year"].isna() & f.include_unknown_year)
    if f.min_citations:
        m &= df["citations"] >= f.min_citations

    def conf_ok(methods: dict, name: str) -> bool:
        return name in methods and methods[name] >= f.min_confidence

    if f.methods:
        if f.methods_mode == "all":
            m &= df["methods"].apply(lambda ms: all(conf_ok(ms, x) for x in f.methods))
        else:
            m &= df["methods"].apply(lambda ms: any(conf_ok(ms, x) for x in f.methods))
    elif f.min_confidence:
        m &= df["primary_confidence"] >= f.min_confidence
    if f.exclude_methods:
        m &= ~df["method_list"].apply(lambda ms: bool(set(ms) & set(f.exclude_methods)))
    if f.research_types:
        m &= df["research_type"].isin(f.research_types)
    if f.max_evidence_level:
        m &= (df["evidence_level"] <= f.max_evidence_level).fillna(False).astype(bool)
    if f.study_subjects:
        m &= df["study_subject"].isin(f.study_subjects)
    if f.min_sample:
        m &= (df["sample_size"] >= f.min_sample).fillna(False).astype(bool)
    if f.oa_only:
        m &= df["is_oa"]
    if f.pdf_only:
        m &= df["has_pdf"]
    if f.doi_only:
        m &= df["doi"].astype(bool)
    if f.abstract_only:
        m &= df["has_abstract"]
    if f.sources:
        m &= df["sources"].apply(lambda s: bool(set(s) & set(f.sources)))
    if f.pub_types:
        m &= df["pub_type"].replace("", "unknown").isin(f.pub_types)
    if f.languages:
        m &= df["language"].replace("", "unknown").isin(f.languages)
    if f.venue_contains:
        m &= df["venue"].str.contains(re.escape(f.venue_contains), case=False, na=False)
    if f.author_contains:
        m &= df["authors_str"].str.contains(re.escape(f.author_contains), case=False, na=False)

    text = (df["title"] + " " + df["abstract"] + " " +
            df["keywords"].apply(" ".join)).str.lower()
    inc = _terms(f.must_include)
    if inc:
        m &= text.apply(lambda t: any(x in t for x in inc))
    exc = _terms(f.must_exclude)
    if exc:
        m &= ~text.apply(lambda t: any(x in t for x in exc))

    out = df[m]
    col, asc = SORT_OPTIONS.get(f.sort_by, SORT_OPTIONS["Relevance"])
    return out.sort_values(col, ascending=asc, na_position="last", kind="stable")

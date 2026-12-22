"""PaperScope command line.

Examples:
  python cli.py "mindfulness anxiety students" --method "Randomized Controlled Trial"
  python cli.py "remote work productivity" --type Qualitative --since 2018 --export results.csv
  python cli.py "deep learning sepsis" --source openalex --min-citations 50 --download pdfs/
  python cli.py --list-methods
"""
from __future__ import annotations

import argparse
import os
import sys

from paperscope.export import to_bibtex, to_csv, to_json, to_ris
from paperscope.filters import SORT_OPTIONS, FilterSpec, apply_filters, to_frame
from paperscope.methodology import METHOD_NAMES, METHODS, RESEARCH_TYPES
from paperscope.pipeline import OPENALEX, SCHOLAR, SearchRequest, run_search
from paperscope.scihub_client import PaperScopeSciHub


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Search, classify and filter research papers.")
    ap.add_argument("query", nargs="?", help="keywords")
    ap.add_argument("--source", choices=["both", "scholar", "openalex"], default="both")
    ap.add_argument("--limit", type=int, default=40, help="results per source")
    ap.add_argument("--since", type=int, help="earliest publication year")
    ap.add_argument("--until", type=int, help="latest publication year")
    ap.add_argument("--method", action="append", default=[], choices=METHOD_NAMES,
                    metavar="NAME", help="methodology filter (repeatable, see --list-methods)")
    ap.add_argument("--type", action="append", default=[], choices=RESEARCH_TYPES,
                    help="research type filter (repeatable)")
    ap.add_argument("--evidence", type=int, choices=range(1, 8), help="keep evidence level ≤ N")
    ap.add_argument("--min-citations", type=int, default=0)
    ap.add_argument("--min-sample", type=int)
    ap.add_argument("--oa", action="store_true", help="open access only")
    ap.add_argument("--include", default="", help="comma-separated terms, any must appear")
    ap.add_argument("--exclude", default="", help="comma-separated terms, none may appear")
    ap.add_argument("--sort", choices=list(SORT_OPTIONS), default="Relevance")
    ap.add_argument("--top", type=int, default=20, help="rows to print")
    ap.add_argument("--export", help="write results to .csv/.bib/.ris/.json")
    ap.add_argument("--download", metavar="DIR", help="fetch PDFs of the printed papers via Sci-Hub")
    ap.add_argument("--proxy")
    ap.add_argument("--list-methods", action="store_true")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if a.list_methods:
        for m in METHODS:
            print(f"- {m.name:38} [{m.family}]  {m.description}")
        return 0
    if not a.query:
        ap.error("query is required")

    sources = {"both": [SCHOLAR, OPENALEX], "scholar": [SCHOLAR], "openalex": [OPENALEX]}[a.source]
    res = run_search(SearchRequest(a.query, sources=sources, limit=a.limit, year_from=a.since,
                                   year_to=a.until, oa_only=a.oa, proxy=a.proxy))
    for lvl, msg in res.messages:
        print(f"[{lvl}] {msg}", file=sys.stderr)

    df = apply_filters(to_frame(res.papers), FilterSpec(
        methods=a.method, research_types=a.type, max_evidence_level=a.evidence,
        min_citations=a.min_citations, min_sample=a.min_sample, oa_only=a.oa,
        must_include=a.include, must_exclude=a.exclude, sort_by=a.sort))
    print(f"\n{len(df)} of {len(res.papers)} papers match.\n")
    for i, (_, r) in enumerate(df.head(a.top).iterrows(), 1):
        year = r["year"] if r["year"] is not None and str(r["year"]) != "<NA>" else "n.d."
        print(f"{i:>2}. {r['title']}")
        print(f"    {r['first_author'] or '?'} · {year} · {r['venue'] or '—'} · "
              f"{r['citations']} cites")
        print(f"    {r['primary_method']} [{r['research_type']}]"
              + (f" · n={r['sample_size']}" if str(r['sample_size']) != "<NA>" else "")
              + (f" · doi:{r['doi']}" if r["doi"] else ""))

    if a.export:
        ext = os.path.splitext(a.export)[1].lower()
        writer = {".csv": to_csv, ".bib": to_bibtex, ".ris": to_ris, ".json": to_json}.get(ext)
        if not writer:
            ap.error("--export must end in .csv, .bib, .ris or .json")
        with open(a.export, "wb") as fh:
            fh.write(writer(df))
        print(f"\nSaved {len(df)} papers to {a.export}")

    if a.download:
        os.makedirs(a.download, exist_ok=True)
        sh = PaperScopeSciHub(proxy=a.proxy)
        for _, r in df.head(a.top).iterrows():
            out = sh.download_pdf(r["doi"] or r["url"], a.download)
            print(("✓ " + out["path"]) if "path" in out else f"✗ {r['title'][:60]}: {out['err']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

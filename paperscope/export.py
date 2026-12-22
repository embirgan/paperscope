"""Export filtered results / reading lists to CSV, BibTeX, RIS and JSON."""
from __future__ import annotations

import json
import re

import pandas as pd

CSV_COLUMNS = ["title", "authors_str", "year", "venue", "doi", "url", "pdf_url", "citations",
               "citations_per_year", "is_oa", "pub_type", "primary_method", "research_type",
               "evidence_level", "sample_size", "study_subject", "relevance", "source_str",
               "abstract"]


def to_csv(df: pd.DataFrame) -> bytes:
    cols = [c for c in CSV_COLUMNS if c in df.columns]
    out = df[cols].copy()
    out["methods"] = df["methods"].apply(lambda m: "; ".join(f"{k} ({v:.0%})" for k, v in m.items()))
    return out.to_csv(index=False).encode("utf-8-sig")  # BOM so Excel opens UTF-8 correctly


def _bibkey(row, used: set) -> str:
    author = (row["first_author"].split()[-1] if row["first_author"] else "anon")
    word = next((w for w in re.findall(r"[A-Za-z]{4,}", row["title"])), "paper")
    base = re.sub(r"[^A-Za-z0-9]", "", f"{author}{row['year'] or ''}{word}").lower()
    key, i = base, 1
    while key in used:
        i += 1
        key = f"{base}{i}"
    used.add(key)
    return key


def _tex(s) -> str:
    return re.sub(r"([{}&%$#_])", r"\\\1", str(s or ""))


def to_bibtex(df: pd.DataFrame) -> bytes:
    used: set = set()
    entries = []
    for _, r in df.iterrows():
        kind = "article" if r["venue"] else "misc"
        fields = {
            "title": "{" + _tex(r["title"]) + "}",
            "author": " and ".join(_tex(a) for a in r["authors"]),
            "year": r["year"] if pd.notna(r["year"]) else "",
            "journal" if kind == "article" else "howpublished": _tex(r["venue"]),
            "doi": r["doi"], "url": r["url"],
            "keywords": _tex(", ".join(r["method_list"])),
        }
        body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v not in ("", None))
        entries.append(f"@{kind}{{{_bibkey(r, used)},\n{body}\n}}")
    return ("\n\n".join(entries) + "\n").encode("utf-8")


def to_ris(df: pd.DataFrame) -> bytes:
    lines = []
    for _, r in df.iterrows():
        lines.append("TY  - JOUR" if r["venue"] else "TY  - GEN")
        lines.append(f"TI  - {r['title']}")
        lines += [f"AU  - {a}" for a in r["authors"]]
        if pd.notna(r["year"]):
            lines.append(f"PY  - {r['year']}")
        if r["venue"]:
            lines.append(f"JO  - {r['venue']}")
        if r["doi"]:
            lines.append(f"DO  - {r['doi']}")
        if r["url"]:
            lines.append(f"UR  - {r['url']}")
        if r["abstract"]:
            lines.append(f"AB  - {r['abstract']}")
        lines += [f"KW  - {m}" for m in r["method_list"]]
        lines.append("ER  - \n")
    return "\n".join(lines).encode("utf-8")


def to_json(df: pd.DataFrame) -> bytes:
    cols = [c for c in df.columns if c not in ("authors_str", "source_str", "method_list")]
    records = json.loads(df[cols].to_json(orient="records"))
    return json.dumps(records, indent=2, ensure_ascii=False).encode("utf-8")

"""PaperScope dashboard – run with:  streamlit run app.py"""
from __future__ import annotations

import html
import io
import re
import sys
import zipfile
from collections import Counter
from datetime import date, datetime
from itertools import combinations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from paperscope.export import to_bibtex, to_csv, to_json, to_ris
from paperscope.filters import SORT_OPTIONS, FilterSpec, apply_filters, to_frame
from paperscope.methodology import (EVIDENCE_LABELS, METHOD_NAMES, METHODS, RESEARCH_TYPES,
                                    method_description)
from paperscope.pipeline import OPENALEX, SCHOLAR, SearchRequest, run_search
from paperscope.scihub_client import BROWSER_HEADERS, DEFAULT_MIRRORS, PaperScopeSciHub

st.set_page_config(page_title="PaperScope · Research Paper Explorer", page_icon="🔬",
                   layout="wide", initial_sidebar_state="expanded")

# ---------------------------------------------------------------- palette (dataviz reference)
TYPE_COLORS = {  # fixed per entity, never by rank
    "Quantitative": "#257de0", "Qualitative": "#f47230", "Mixed": "#00b894",
    "Review": "#f2a600", "Theoretical": "#ee7fac", "Design": "#008a17",
    "Unclassified": "#9c9c9c", "Other": "#9c9c9c",
}
BLUE = "#257de0"
SEQ_BLUES = ["#eaf3fe", "#b6d5f8", "#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96"]
ORDINAL_BLUES = ["#1757ac", "#1b64be", "#2370cd", "#257de0", "#338ced", "#519ced", "#84b9f3"]

st.markdown("""
<style>
.block-container {padding-top: 2rem; max-width: 1400px;}
.ps-hero h1 {margin-bottom: .1rem;}
.ps-hero p {opacity: .75; margin-top: 0;}
.ps-badge {display:inline-block; padding:2px 9px; margin:2px 4px 2px 0; border-radius:999px;
           font-size:.78rem; font-weight:600; border:1px solid rgba(128,128,128,.35);}
.ps-badge .dot {display:inline-block; width:8px; height:8px; border-radius:50%;
                margin-right:5px; vertical-align:middle;}
.ps-meta {opacity:.75; font-size:.9rem; margin:-.4rem 0 .35rem 0;}
.ps-title a {text-decoration:none;}
.ps-cue {display:inline-block; background:rgba(37,125,224,.12); border-radius:4px;
         padding:0 6px; margin:2px 3px; font-size:.8rem; font-family:monospace;}
mark {background: rgba(242,166,0,.35); color: inherit; padding:0 2px; border-radius:3px;}
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------- session state
ss = st.session_state
for k, v in {"papers": [], "messages": [], "query": "", "history": [], "reading": {},
             "pdfs": {}, "fver": 0, "page": 1, "q_input": "", "trigger": False}.items():
    ss.setdefault(k, v)

EXAMPLES = ["mindfulness anxiety university students", "transformer models protein folding",
            "remote work productivity", "microplastics freshwater fish",
            "teacher burnout qualitative"]


@st.cache_data(show_spinner=False, ttl=3600, max_entries=50)
def cached_search(query, sources, limit, year_from, year_to, enrich, oa_only, mirrors, proxy,
                  min_conf):
    return run_search(SearchRequest(
        query=query, sources=list(sources), limit=limit, year_from=year_from, year_to=year_to,
        enrich=enrich, oa_only=oa_only, mirrors=list(mirrors) or None, proxy=proxy or None,
        min_method_confidence=min_conf))


def set_example(q: str):
    ss.q_input = q
    ss.trigger = True


# ---------------------------------------------------------------- sidebar: search
with st.sidebar:
    st.markdown("## 🔬 PaperScope")
    with st.form("search", border=False):
        query = st.text_input("Keywords", key="q_input",
                              placeholder="e.g. machine learning sepsis prediction")
        sources = st.multiselect("Sources", [SCHOLAR, OPENALEX], default=[SCHOLAR, OPENALEX],
                                 help="Google Scholar is queried through scihub.py. Google often "
                                      "blocks automated access; OpenAlex is the reliable fallback.")
        limit = st.slider("Results per source", 10, 200, 50, 10,
                          help="Scholar is slow (10 per page with polite delays); "
                               "keep it ≤ 50 for Scholar.")
        use_years = st.checkbox("Restrict publication years at search time")
        yr = st.slider("Years", 1950, date.today().year, (2015, date.today().year),
                       disabled=not use_years)
        with st.expander("Advanced"):
            enrich = st.checkbox("Enrich Scholar results via OpenAlex", True,
                                 help="Adds abstracts, DOIs and open-access links. Needed for "
                                      "accurate methodology detection on Scholar hits.")
            oa_search = st.checkbox("Open-access only (OpenAlex)", False)
            min_conf = st.slider("Min. confidence to tag a methodology", 0.1, 0.8, 0.3, 0.05)
            mirrors_txt = st.text_area("Sci-Hub mirrors (one per line)", "\n".join(DEFAULT_MIRRORS),
                                       height=110)
            proxy = st.text_input("Proxy (optional)", placeholder="socks5://host:port")
        submitted = st.form_submit_button("Search", type="primary", use_container_width=True)

mirrors = tuple(m.strip() for m in mirrors_txt.splitlines() if m.strip())

if (submitted or ss.trigger) and ss.q_input.strip():
    ss.trigger = False
    if not sources:
        st.sidebar.error("Pick at least one source.")
    else:
        with st.spinner(f"Searching for “{ss.q_input.strip()}”…"):
            res = cached_search(ss.q_input.strip(), tuple(sources), limit,
                                yr[0] if use_years else None, yr[1] if use_years else None,
                                enrich, oa_search, mirrors, proxy, min_conf)
        ss.papers, ss.messages, ss.query = res.papers, res.messages, ss.q_input.strip()
        ss.page, ss.fver = 1, ss.fver + 1
        ss.history = ([(ss.query, len(res.papers), datetime.now().strftime("%H:%M"))]
                      + [h for h in ss.history if h[0] != ss.query])[:8]

with st.sidebar:
    if ss.history:
        with st.expander("Recent searches"):
            for i, (q, n, t) in enumerate(ss.history):
                st.button(f"{q}  ·  {n} papers  ·  {t}", key=f"hist{i}", on_click=set_example,
                          args=(q,), use_container_width=True)

# ---------------------------------------------------------------- welcome screen
st.markdown('<div class="ps-hero"><h1>🔬 PaperScope</h1><p>Search research papers by keyword, '
            'then narrow them down by methodology, evidence strength, sample size, citations '
            'and more.</p></div>', unsafe_allow_html=True)

if not ss.papers:
    for lvl, msg in ss.messages:
        getattr(st, lvl)(msg)
    st.markdown("#### Try an example")
    cols = st.columns(len(EXAMPLES))
    for c, q in zip(cols, EXAMPLES):
        c.button(q, on_click=set_example, args=(q,), use_container_width=True)
    c1, c2, c3 = st.columns(3)
    c1.markdown("**1 · Search**  \nGoogle Scholar through scihub.py, plus OpenAlex's 250M+ "
                "works. Duplicates are merged and results ranked by relevance.")
    c2.markdown(f"**2 · Classify**  \nEach paper is tagged with {len(METHODS)} methodology types "
                "(RCT, cohort, qualitative, ML, simulation…), a research type, an evidence "
                "level, sample size and study subject. The matched phrases are shown so you can check each tag.")
    c3.markdown("**3 · Filter, read, export**  \nFilter, explore the charts, build a reading list, "
                "get PDFs (open access first, then Sci-Hub), and export to "
                "CSV / BibTeX / RIS / JSON.")
    with st.expander("Methodology taxonomy"):
        st.dataframe(pd.DataFrame([{
            "Methodology": m.name, "Research type": m.family,
            "Evidence level": EVIDENCE_LABELS.get(m.evidence_level, "—"),
            "What it means": m.description,
        } for m in METHODS]), hide_index=True, use_container_width=True)
    st.stop()

# ---------------------------------------------------------------- data + filters
df_all = to_frame(ss.papers)
v = ss.fver


def opts_with_counts(series_of_lists_or_values, explode=False):
    s = series_of_lists_or_values.explode() if explode else series_of_lists_or_values
    return s.replace("", "unknown").value_counts()


with st.sidebar:
    st.divider()
    hdr, rst = st.columns([3, 2])
    hdr.markdown("### Filters")
    if rst.button("Reset", use_container_width=True):
        ss.fver += 1
        st.rerun()

    with st.expander("🧪 Methodology", expanded=True):
        mcounts = opts_with_counts(df_all["method_list"], explode=True).drop("unknown",
                                                                            errors="ignore")
        f_methods = st.multiselect(
            "Methodology", list(mcounts.index), key=f"m{v}",
            format_func=lambda x: f"{x} ({mcounts.get(x, 0)})",
            help="Detected from title, abstract and keywords.")
        f_mode = st.radio("Match", ["any", "all"], horizontal=True, key=f"mm{v}",
                          format_func=lambda x: "Any selected" if x == "any" else "All selected")
        f_excl = st.multiselect("Exclude methodology", list(mcounts.index), key=f"mx{v}")
        f_conf = st.slider("Min. methodology confidence", 0.0, 1.0, 0.0, 0.05, key=f"mc{v}")
        tcounts = df_all["research_type"].value_counts()
        f_types = st.pills("Research type", [t for t in RESEARCH_TYPES if t in tcounts.index],
                           selection_mode="multi", key=f"rt{v}",
                           format_func=lambda x: f"{x} ({tcounts.get(x, 0)})")
        f_ev = st.select_slider(
            "Evidence level (at least)", options=[None, 1, 2, 3, 4, 5, 6, 7], key=f"ev{v}",
            format_func=lambda x: "Any" if x is None else EVIDENCE_LABELS[x].split(" · ")[1],
            help="Evidence-based-medicine hierarchy: 1 = systematic review … 7 = expert opinion. "
                 "Choosing a level keeps that level and stronger.")
        scounts = df_all["study_subject"].value_counts()
        f_subj = st.multiselect("Study subject", list(scounts.index), key=f"ss{v}",
                                format_func=lambda x: f"{x} ({scounts.get(x, 0)})")
        f_sample = st.number_input("Min. sample size (n)", 0, step=10, key=f"n{v}",
                                   help="Only papers where a sample size was detected.")

    with st.expander("📚 Publication", expanded=True):
        years = df_all["year"].dropna()
        if len(years) and years.min() < years.max():
            f_years = st.slider("Year", int(years.min()), int(years.max()),
                                (int(years.min()), int(years.max())), key=f"y{v}")
        else:
            f_years = None
        f_unknown_year = st.checkbox("Include papers with unknown year", True, key=f"yu{v}")
        f_cites = st.number_input("Min. citations", 0, step=5, key=f"c{v}")
        c1, c2 = st.columns(2)
        f_oa = c1.toggle("Open access", key=f"oa{v}")
        f_pdf = c2.toggle("Has PDF link", key=f"pdf{v}")
        f_doi = c1.toggle("Has DOI", key=f"doi{v}")
        f_abs = c2.toggle("Full abstract", key=f"abs{v}")
        f_src = st.multiselect("Found via", [SCHOLAR, OPENALEX], key=f"src{v}")
        ptc = opts_with_counts(df_all["pub_type"])
        f_ptype = st.multiselect("Publication type", list(ptc.index), key=f"pt{v}",
                                 format_func=lambda x: f"{x} ({ptc.get(x, 0)})")
        lc = opts_with_counts(df_all["language"])
        f_lang = st.multiselect("Language", list(lc.index), key=f"lg{v}",
                                format_func=lambda x: f"{x} ({lc.get(x, 0)})")

    with st.expander("🔤 Text"):
        f_inc = st.text_input("Must mention (any, comma-separated)", key=f"inc{v}",
                              placeholder="randomized, adolescents")
        f_exc = st.text_input("Must not mention", key=f"exc{v}", placeholder="mice, protocol")
        f_venue = st.text_input("Venue contains", key=f"ven{v}")
        f_auth = st.text_input("Author contains", key=f"au{v}")

spec = FilterSpec(
    year_range=f_years, include_unknown_year=f_unknown_year, min_citations=int(f_cites),
    methods=f_methods, methods_mode=f_mode, exclude_methods=f_excl, min_confidence=f_conf,
    research_types=list(f_types or []), max_evidence_level=f_ev, study_subjects=f_subj,
    min_sample=int(f_sample) or None, oa_only=f_oa, pdf_only=f_pdf, doi_only=f_doi,
    abstract_only=f_abs, sources=f_src, pub_types=f_ptype, languages=f_lang,
    venue_contains=f_venue, author_contains=f_auth, must_include=f_inc, must_exclude=f_exc,
)

# ---------------------------------------------------------------- helpers
QUERY_TERMS = [t for t in re.findall(r"[a-z0-9]{3,}", ss.query.lower())
               if t not in {"the", "and", "for", "with"}]


def highlight(text: str) -> str:
    out = html.escape(text or "")
    for t in sorted(QUERY_TERMS, key=len, reverse=True):
        out = re.sub(rf"(?i)\b({re.escape(t)}\w*)", r"<mark>\1</mark>", out)
    return out


def badge(label: str, color: str | None = None) -> str:
    dot = f'<span class="dot" style="background:{color}"></span>' if color else ""
    return f'<span class="ps-badge">{dot}{html.escape(str(label))}</span>'


def pdf_filename(p: dict) -> str:
    author = (p["first_author"].split()[-1] if p["first_author"] else "paper")
    words = "_".join(re.findall(r"[A-Za-z0-9]+", p["title"])[:6])
    return re.sub(r"[^\w.-]", "", f"{author}_{p['year'] or 'nd'}_{words}")[:90] + ".pdf"


def get_pdf(p: dict) -> tuple[bytes | None, str]:
    """Open-access copy first; Sci-Hub (scihub.py) as fallback."""
    if p["pdf_url"]:
        try:
            r = requests.get(p["pdf_url"], headers=BROWSER_HEADERS, timeout=30)
            if r.content[:4] == b"%PDF":
                return r.content, "open-access link"
        except requests.RequestException:
            pass
    ident = p["doi"] or p["url"]
    if not ident:
        return None, "No DOI or URL to look up."
    data = PaperScopeSciHub(mirrors=list(mirrors), proxy=proxy or None).fetch_pdf(ident)
    if "err" in data:
        return None, data["err"]
    return data["pdf"], "Sci-Hub"


def toggle_reading(p: dict):
    if p["key"] in ss.reading:
        ss.reading.pop(p["key"])
    else:
        ss.reading[p["key"]] = p


def paper_card(p: dict, prefix: str):
    with st.container(border=True):
        link = p["url"] or (f"https://doi.org/{p['doi']}" if p["doi"] else "")
        title = html.escape(p["title"])
        if link:
            title = f'<a href="{html.escape(link, quote=True)}" target="_blank">{title}</a>'
        st.markdown(f'<div class="ps-title"><h4>{title}</h4></div>', unsafe_allow_html=True)
        meta = " · ".join(x for x in [p["authors_str"], p["venue"],
                                      str(p["year"]) if pd.notna(p["year"]) else ""] if x)
        st.markdown(f'<div class="ps-meta">{html.escape(meta)}</div>', unsafe_allow_html=True)
        b = [badge(p["primary_method"], TYPE_COLORS.get(p["research_type"])),
             badge(p["research_type"])]
        if pd.notna(p["evidence_level"]):
            b.append(badge("Evidence " + EVIDENCE_LABELS[int(p["evidence_level"])]))
        b.append(badge(f"{p['citations']:,} citations"))
        if pd.notna(p["sample_size"]):
            b.append(badge(f"n = {int(p['sample_size']):,}"))
        if p["study_subject"] != "Unspecified":
            b.append(badge(p["study_subject"]))
        if p["is_oa"]:
            b.append(badge("Open access", "#008a17"))
        b.append(badge(f"Relevance {p['relevance']:.0f}"))
        st.markdown("".join(b), unsafe_allow_html=True)

        with st.expander("Abstract & methodology evidence"):
            st.markdown(highlight(p["abstract"]) or "_No abstract available._",
                        unsafe_allow_html=True)
            if p["methods"]:
                st.markdown("**Detected methodologies**")
                for name, conf in p["methods"].items():
                    c1, c2 = st.columns([2, 3])
                    c1.progress(conf, text=f"{name} · {conf:.0%}")
                    cues = "".join(f'<span class="ps-cue">{html.escape(c)}</span>'
                                   for c in p["method_evidence"].get(name, []))
                    c2.markdown(f"matched: {cues}", unsafe_allow_html=True)
            details = []
            if p["doi"]:
                details.append(f"DOI [{p['doi']}](https://doi.org/{p['doi']})")
            if p["topic"]:
                details.append(f"Topic: {p['topic']}")
            if p["keywords"]:
                details.append("Keywords: " + ", ".join(p["keywords"][:8]))
            details.append("Found via " + p["source_str"])
            st.caption("  \n".join(details))

        c1, c2, c3 = st.columns([1.2, 1.2, 4])
        saved = p["key"] in ss.reading
        c1.button("★ Saved" if saved else "☆ Save", key=f"{prefix}sv{p['key']}",
                  on_click=toggle_reading, args=(p,), use_container_width=True,
                  type="primary" if saved else "secondary")
        cached = ss.pdfs.get(p["key"])
        if cached and cached[0]:
            c2.download_button("⬇ Save PDF", cached[0], file_name=pdf_filename(p),
                               mime="application/pdf", key=f"{prefix}dl{p['key']}",
                               use_container_width=True)
            c3.caption(f"Retrieved via {cached[1]}.")
        else:
            if c2.button("📄 Get PDF", key=f"{prefix}gp{p['key']}", use_container_width=True):
                with st.spinner("Fetching PDF…"):
                    ss.pdfs[p["key"]] = get_pdf(p)
                st.rerun()
            if cached and not cached[0]:
                c3.caption(f"⚠️ {cached[1]}")


def style_fig(fig, height=360):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None),
                      hoverlabel=dict(namelength=-1))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,.15)")
    return fig


def hbar(counts: pd.Series, title: str, color=BLUE, height=None):
    counts = counts.sort_values()
    fig = go.Figure(go.Bar(x=counts.values, y=counts.index, orientation="h",
                           marker=dict(color=color, cornerradius=4),
                           text=counts.values, textposition="outside", cliponaxis=False,
                           hovertemplate="%{y}: %{x}<extra></extra>"))
    fig.update_layout(title=title, bargap=0.35)
    return style_fig(fig, height or max(260, 28 * len(counts) + 80))


# ---------------------------------------------------------------- main
for lvl, msg in ss.messages:
    if lvl != "info":
        getattr(st, lvl)(msg)
with st.expander(f"Search log for “{ss.query}”", expanded=False):
    for lvl, msg in ss.messages:
        st.write(("ℹ️ " if lvl == "info" else "⚠️ ") + msg)

df = apply_filters(df_all, spec)

k = st.columns(6)
k[0].metric("Papers", f"{len(df)}", f"of {len(df_all)}", delta_color="off")
k[1].metric("Median year", int(df["year"].median()) if df["year"].notna().any() else "—")
k[2].metric("Total citations", f"{int(df['citations'].sum()):,}" if len(df) else "0")
k[3].metric("Open access", f"{df['is_oa'].mean():.0%}" if len(df) else "—")
k[4].metric("Classified", f"{(df['primary_method'] != 'Unclassified').mean():.0%}"
            if len(df) else "—")
top_m = df.loc[df["primary_method"] != "Unclassified", "primary_method"].mode()
k[5].metric("Top methodology", (top_m.iloc[0].split(" /")[0] if len(top_m) else "—"))

tab_papers, tab_insights, tab_method, tab_read, tab_export = st.tabs(
    ["📄 Papers", "📊 Insights", "🧪 Methodology", f"⭐ Reading list ({len(ss.reading)})",
     "⬇️ Export"])

# ---- Papers
with tab_papers:
    if df.empty:
        st.info("No papers match these filters. Loosen some filters or press **Reset** in the sidebar.")
    else:
        c1, c2, c3 = st.columns([2, 2, 3])
        sort_by = c1.selectbox("Sort by", list(SORT_OPTIONS), key="sort")
        view = c2.radio("View", ["Cards", "Table"], horizontal=True, key="view")
        col, asc = SORT_OPTIONS[sort_by]
        df = df.sort_values(col, ascending=asc, na_position="last", kind="stable")

        if view == "Table":
            table = df[["title", "first_author", "year", "venue", "primary_method",
                        "primary_confidence", "research_type", "evidence_level", "sample_size",
                        "citations", "is_oa", "relevance", "url"]].copy()
            event = st.dataframe(
                table, hide_index=True, use_container_width=True, height=560,
                on_select="rerun", selection_mode="multi-row", key=f"tbl{v}",
                column_config={
                    "title": st.column_config.TextColumn("Title", width="large"),
                    "first_author": "First author",
                    "year": st.column_config.NumberColumn("Year", format="%d"),
                    "primary_method": "Methodology",
                    "primary_confidence": st.column_config.ProgressColumn(
                        "Confidence", min_value=0, max_value=1, format="percent"),
                    "research_type": "Type",
                    "evidence_level": st.column_config.NumberColumn("Evidence", format="%d",
                                                                    help="1 = strongest"),
                    "sample_size": st.column_config.NumberColumn("n", format="%d"),
                    "citations": st.column_config.NumberColumn("Cited", format="%d"),
                    "is_oa": st.column_config.CheckboxColumn("OA"),
                    "relevance": st.column_config.ProgressColumn(
                        "Relevance", min_value=0, max_value=100, format="%.0f"),
                    "url": st.column_config.LinkColumn("Link", display_text="open"),
                })
            rows = event.selection.rows if event else []
            if rows:
                sel = df.iloc[rows]
                if st.button(f"☆ Add {len(rows)} selected to reading list", type="primary"):
                    for _, r in sel.iterrows():
                        ss.reading[r["key"]] = r.to_dict()
                    st.rerun()
                for _, r in sel.iterrows():
                    paper_card(r.to_dict(), "t")
            else:
                st.caption("Select rows to see details or add them to the reading list.")
        else:
            per_page = 10
            pages = max(1, -(-len(df) // per_page))
            ss.page = min(ss.page, pages)
            page = c3.number_input(f"Page (of {pages})", 1, pages, key="page")
            for _, r in df.iloc[(page - 1) * per_page: page * per_page].iterrows():
                paper_card(r.to_dict(), "c")

# ---- Insights
with tab_insights:
    if df.empty:
        st.info("No papers to chart.")
    else:
        c1, c2 = st.columns(2)
        per_year = (df.dropna(subset=["year"]).groupby(["year", "research_type"]).size()
                    .reset_index(name="papers"))
        fig = px.bar(per_year, x="year", y="papers", color="research_type",
                     color_discrete_map=TYPE_COLORS,
                     category_orders={"research_type": RESEARCH_TYPES},
                     title="Papers per year by research type")
        fig.update_traces(marker_cornerradius=3, marker_line_width=1,
                          hovertemplate="%{x}: %{y} papers<extra>%{fullData.name}</extra>")
        fig.update_layout(bargap=0.15, legend_title=None, xaxis_title=None)
        c1.plotly_chart(style_fig(fig), use_container_width=True)

        sc = df.dropna(subset=["year"]).copy()
        top3 = [t for t in sc["research_type"].value_counts().index if t != "Unclassified"][:3]
        sc["group"] = sc["research_type"].where(sc["research_type"].isin(top3), "Other")
        sc["cites_plot"] = sc["citations"] + 1
        fig = px.scatter(sc, x="year", y="cites_plot", color="group", log_y=True,
                         color_discrete_map=TYPE_COLORS,
                         category_orders={"group": top3 + ["Other"]},
                         custom_data=["title", "citations", "primary_method"],
                         title="Citation impact over time")
        fig.update_traces(marker=dict(size=10, line=dict(width=2, color="rgba(255,255,255,.9)"),
                                      opacity=.85),
                          hovertemplate="<b>%{customdata[0]}</b><br>%{x} · %{customdata[1]:,} "
                                        "citations<br>%{customdata[2]}<extra></extra>")
        fig.update_layout(yaxis_title="Citations (+1, log)", xaxis_title=None)
        c2.plotly_chart(style_fig(fig), use_container_width=True)

        c1, c2, c3 = st.columns(3)
        venues = df.loc[df["venue"] != "", "venue"].str.slice(0, 45).value_counts().head(10)
        if len(venues):
            c1.plotly_chart(hbar(venues, "Top venues"), use_container_width=True)
        authors = df["authors"].explode().dropna()
        authors = authors[authors != ""].value_counts().head(10)
        if len(authors):
            c2.plotly_chart(hbar(authors, "Most frequent authors"), use_container_width=True)
        kw = df["keywords"].explode().dropna()
        kw = kw[kw != ""].str.lower().value_counts().head(10)
        if len(kw):
            c3.plotly_chart(hbar(kw, "Top keywords"), use_container_width=True)
        elif df["topic"].astype(bool).any():
            c3.plotly_chart(hbar(df.loc[df["topic"] != "", "topic"].value_counts().head(10),
                                 "Top topics"), use_container_width=True)

# ---- Methodology
with tab_method:
    if df.empty:
        st.info("No papers to analyse.")
    else:
        c1, c2 = st.columns([3, 2])
        mc = df["method_list"].explode().dropna().value_counts()
        if len(mc):
            c1.plotly_chart(hbar(mc, "Methodologies detected (a paper can have several)"),
                            use_container_width=True)
        tc = df["research_type"].value_counts().reindex(RESEARCH_TYPES).dropna()
        fig = go.Figure(go.Pie(labels=tc.index, values=tc.values, hole=.6, sort=False,
                               marker=dict(colors=[TYPE_COLORS[t] for t in tc.index],
                                           line=dict(color="white", width=2)),
                               textinfo="label+percent", textposition="outside",
                               hovertemplate="%{label}: %{value} papers<extra></extra>"))
        fig.update_layout(title="Research type", showlegend=False)
        c2.plotly_chart(style_fig(fig, 380), use_container_width=True)

        c1, c2 = st.columns(2)
        ev = df["evidence_level"].dropna().astype(int).value_counts().sort_index()
        if len(ev):
            labels = [EVIDENCE_LABELS[i] for i in ev.index]
            fig = go.Figure(go.Bar(x=ev.values, y=labels, orientation="h",
                                   marker=dict(color=[ORDINAL_BLUES[i - 1] for i in ev.index],
                                               cornerradius=4),
                                   text=ev.values, textposition="outside", cliponaxis=False,
                                   hovertemplate="%{y}: %{x}<extra></extra>"))
            fig.update_layout(title="Evidence pyramid (1 = strongest)", bargap=.3,
                              yaxis=dict(autorange="reversed"))
            c1.plotly_chart(style_fig(fig, 340), use_container_width=True)
        else:
            c1.info("No evidence levels detected (common outside health and social sciences).")

        ym = df.dropna(subset=["year"])[["year", "method_list"]].explode("method_list").dropna()
        if len(ym):
            heat = pd.crosstab(ym["method_list"], ym["year"])
            heat = heat.loc[heat.sum(axis=1).sort_values(ascending=False).index[:12]]
            fig = px.imshow(heat, color_continuous_scale=SEQ_BLUES, aspect="auto",
                            title="Methodologies over time", labels=dict(color="Papers"))
            fig.update_traces(hovertemplate="%{y} · %{x}: %{z} papers<extra></extra>",
                              xgap=2, ygap=2)
            fig.update_layout(xaxis_title=None, yaxis_title=None)
            c2.plotly_chart(style_fig(fig, 340), use_container_width=True)

        pairs = Counter()
        for ms in df["method_list"]:
            for a, b in combinations(sorted(ms), 2):
                pairs[(a, b)] += 1
        if pairs:
            names = sorted({n for pr in pairs for n in pr})
            mat = pd.DataFrame(0, index=names, columns=names)
            for (a, b), n in pairs.items():
                mat.loc[a, b] = mat.loc[b, a] = n
            fig = px.imshow(mat, color_continuous_scale=SEQ_BLUES, aspect="auto",
                            title="Which methodologies appear together", labels=dict(color="Papers"))
            fig.update_traces(hovertemplate="%{y} + %{x}: %{z} papers<extra></extra>",
                              xgap=2, ygap=2)
            st.plotly_chart(style_fig(fig, 460), use_container_width=True)

        with st.expander("How methodologies are detected"):
            st.markdown("Each methodology has weighted cue phrases (e.g. *“randomly assigned”*, "
                        "*“thematic analysis”*, *“difference-in-differences”*). Matches in the "
                        "title count 1.5×. The summed score becomes a 0–100% confidence. Scholar "
                        "snippets are short, so enrichment with OpenAlex abstracts improves accuracy. "
                        "Open **Abstract & methodology evidence** on any paper to see the exact "
                        "phrases that matched.")
            st.dataframe(pd.DataFrame([{
                "Methodology": m.name, "Type": m.family,
                "Evidence": str(m.evidence_level or "—"), "Description": m.description,
                "Papers here": int(mc.get(m.name, 0)) if len(mc) else 0,
            } for m in METHODS]), hide_index=True, use_container_width=True)

# ---- Reading list
with tab_read:
    if not ss.reading:
        st.info("Save papers with **☆ Save** (cards) or by selecting rows in the table view.")
    else:
        rl = pd.DataFrame(list(ss.reading.values()))
        c1, c2, c3 = st.columns([1, 1, 3])
        if c1.button("🗂 Fetch all PDFs (ZIP)", use_container_width=True):
            buf = io.BytesIO()
            ok, bar = 0, st.progress(0.0, text="Fetching PDFs…")
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for i, p in enumerate(ss.reading.values(), 1):
                    if p["key"] not in ss.pdfs or not ss.pdfs[p["key"]][0]:
                        ss.pdfs[p["key"]] = get_pdf(p)
                    data, via = ss.pdfs[p["key"]]
                    if data:
                        zf.writestr(pdf_filename(p), data)
                        ok += 1
                    bar.progress(i / len(ss.reading), text=f"{i}/{len(ss.reading)} · {ok} found")
            ss["zip"] = (buf.getvalue(), ok)
        if ss.get("zip"):
            c2.download_button(f"⬇ ZIP ({ss['zip'][1]} PDFs)", ss["zip"][0],
                               file_name="reading_list_pdfs.zip", mime="application/zip",
                               use_container_width=True)
        if c3.button("Clear reading list"):
            ss.reading, ss["zip"] = {}, None
            st.rerun()
        for p in list(ss.reading.values()):
            paper_card(p, "r")

# ---- Export
with tab_export:
    def export_block(frame: pd.DataFrame, label: str, slug: str):
        st.markdown(f"**{label}** · {len(frame)} papers")
        cols = st.columns(4)
        stamp = date.today().isoformat()
        for c, (fmt, fn, mime) in zip(cols, [("CSV", to_csv, "text/csv"),
                                             ("BibTeX", to_bibtex, "application/x-bibtex"),
                                             ("RIS", to_ris, "application/x-research-info-systems"),
                                             ("JSON", to_json, "application/json")]):
            ext = {"CSV": "csv", "BibTeX": "bib", "RIS": "ris", "JSON": "json"}[fmt]
            c.download_button(fmt, fn(frame) if len(frame) else b"", disabled=frame.empty,
                              file_name=f"paperscope_{slug}_{stamp}.{ext}", mime=mime,
                              key=f"ex{slug}{fmt}", use_container_width=True)

    export_block(df, "Filtered results", "results")
    st.divider()
    reading_df = pd.DataFrame(list(ss.reading.values())) if ss.reading else df.iloc[0:0]
    export_block(reading_df, "Reading list", "reading")
    st.caption("BibTeX and RIS import into Zotero, Mendeley and EndNote. Detected methodologies "
               "are written as keywords.")

st.sidebar.caption("Uses [scihub.py](https://github.com/zaytoun/scihub.py) and "
                   "[OpenAlex](https://openalex.org). Check that your use of Sci-Hub is "
                   "legal where you are; PaperScope always tries open-access copies first.")

"""Offline tests (no network): run with  python -m pytest -q"""
import pandas as pd
import pytest

from paperscope.export import to_bibtex, to_csv, to_json, to_ris
from paperscope.filters import FilterSpec, apply_filters, to_frame
from paperscope.methodology import classify, classify_text, extract_sample_size
from paperscope.models import Paper, clean_doi
from paperscope.openalex import reconstruct_abstract, work_to_paper
from paperscope.pipeline import deduplicate, score_relevance
from paperscope.scihub_client import (PaperScopeSciHub, _looks_blocked, extract_pdf_link,
                                      parse_byline, parse_scholar_html)

SCHOLAR_HTML = """
<div class="gs_r gs_or gs_scl">
  <div class="gs_ggs gs_fl"><div class="gs_or_ggsm"><a href="https://x.org/paper.pdf">
    <span class="gs_ctg2">[PDF]</span> x.org</a></div></div>
  <div class="gs_ri">
    <h3 class="gs_rt"><span class="gs_ctc"><span class="gs_ct1">[HTML]</span></span>
      <a href="https://doi.org/10.1000/abc.123">Mindfulness for anxiety: a randomized controlled trial</a></h3>
    <div class="gs_a">J Smith, A Lee\xa0- Journal of Anxiety, 2019\xa0- elsevier.com</div>
    <div class="gs_rs">Participants (n = 240) were randomly assigned to mindfulness or control.</div>
    <div class="gs_fl"><a href="/scholar?cites=1">Cited by 87</a></div>
  </div>
</div>
<div class="gs_r"><table><tr><td>author profile</td></tr></table></div>
"""


def test_parse_scholar_html():
    papers = parse_scholar_html(SCHOLAR_HTML)
    assert len(papers) == 1
    p = papers[0]
    assert p.title == "Mindfulness for anxiety: a randomized controlled trial"
    assert p.authors == ["J Smith", "A Lee"] and p.year == 2019
    assert p.venue == "Journal of Anxiety" and p.citations == 87
    assert p.doi == "10.1000/abc.123" and p.pdf_url == "https://x.org/paper.pdf"


def test_byline_and_blocked_detection():
    assert parse_byline("A Vaswani, N Shazeer… - Advances in neural …, 2017 - neurips.cc") == (
        ["A Vaswani", "N Shazeer"], "Advances in neural", 2017)
    assert _looks_blocked("<html><title>Verifying...</title>sgsync</html>")
    assert not _looks_blocked(SCHOLAR_HTML)


def test_constructor_needs_no_network():
    sh = PaperScopeSciHub(mirrors=["https://mirror.example/"])
    assert sh.base_url == "https://mirror.example/"
    assert sh._classify("10.1/x") == "doi" and sh._classify("123456") == "pmid"


def test_extract_pdf_link_variants():
    base = "https://sci-hub.ee/"
    assert extract_pdf_link('<embed type="application/pdf" src="//cdn.x/a.pdf#view=FitH">', base) \
        == "https://cdn.x/a.pdf"
    assert extract_pdf_link('<iframe src="/downloads/b.pdf"></iframe>', base) \
        == "https://sci-hub.ee/downloads/b.pdf"
    assert extract_pdf_link("<div>robot?</div>", base) is None


@pytest.mark.parametrize("title,abstract,expected", [
    ("Effect of X: a randomized controlled trial", "Patients were randomly assigned.",
     "Randomized Controlled Trial"),
    ("Teachers' experiences of burnout", "We conducted semi-structured interviews and used "
     "thematic analysis.", "Qualitative (Interviews / Thematic)"),
    ("Exercise and depression: a systematic review and meta-analysis",
     "Following PRISMA, we searched PubMed and Embase.", "Systematic Review / Meta-analysis"),
    ("Predicting sepsis with deep learning", "A convolutional neural network was trained.",
     "Machine Learning / Deep Learning"),
    ("Minimum wage and employment", "We use a difference-in-differences design.",
     "Quasi-experimental"),
    ("Airflow over a wing", "Computational fluid dynamics simulations using finite element.",
     "Simulation / Computational Modelling"),
])
def test_primary_method(title, abstract, expected):
    assert classify_text(title, abstract)["primary_method"] == expected


def test_research_type_and_evidence():
    r = classify_text("A mixed-methods study of nurses",
                      "Survey of 300 nurses followed by focus groups.")
    assert r["research_type"] == "Mixed"
    r = classify_text("A randomized controlled trial", "")
    assert r["evidence_level"] == 2
    assert classify_text("On the weather", "")["primary_method"] == "Unclassified"


def test_sample_size():
    assert extract_sample_size("A total of 1,204 participants (n = 600 per arm)") == 1204
    assert extract_sample_size("recruited from 11,500 students; 84 students completed") == 84
    assert extract_sample_size("In 2019 we studied things") is None


def test_openalex_helpers():
    assert reconstruct_abstract({"world": [1], "hello": [0]}) == "hello world"
    p = work_to_paper({"display_name": "T", "doi": "https://doi.org/10.5/X",
                       "publication_year": 2020, "cited_by_count": 4, "type": "review",
                       "open_access": {"is_oa": True}, "authorships": [
                           {"author": {"display_name": "Ann"}}]})
    assert p.doi == "10.5/X" and p.is_oa and p.authors == ["Ann"]
    assert clean_doi("doi:10.1/abc") == "10.1/abc"


def _sample():
    ps = [
        Paper("A randomized controlled trial of mindfulness", ["Ann Smith"], 2020, "J Psych",
              "Students (n = 120) were randomly assigned.", doi="10.1/a", citations=50,
              is_oa=True, sources=["OpenAlex"], source_rank=1),
        Paper("Interviews with teachers about stress", ["Bo Li"], 2015, "Edu Rev",
              "Semi-structured interviews, thematic analysis.", citations=5,
              sources=["Google Scholar"], source_rank=2),
        Paper("A randomized controlled trial of mindfulness", ["Ann Smith"], 2020, "",
              "", citations=60, sources=["Google Scholar"], source_rank=3),
    ]
    ps = deduplicate(ps)
    for p in ps:
        classify(p)
    score_relevance(ps, "mindfulness trial")
    return ps


def test_dedup_and_relevance():
    ps = _sample()
    assert len(ps) == 2
    rct = next(p for p in ps if "trial" in p.title)
    assert rct.citations == 60 and set(rct.sources) == {"OpenAlex", "Google Scholar"}
    assert rct.relevance > next(p for p in ps if p is not rct).relevance


def test_filters():
    df = to_frame(_sample())
    assert len(apply_filters(df, FilterSpec(methods=["Randomized Controlled Trial"]))) == 1
    assert len(apply_filters(df, FilterSpec(research_types=["Qualitative"]))) == 1
    assert len(apply_filters(df, FilterSpec(year_range=(2018, 2024),
                                            include_unknown_year=False))) == 1
    assert len(apply_filters(df, FilterSpec(min_sample=100))) == 1
    assert len(apply_filters(df, FilterSpec(oa_only=True))) == 1
    assert len(apply_filters(df, FilterSpec(must_exclude="teachers"))) == 1
    assert len(apply_filters(df, FilterSpec(max_evidence_level=2))) == 1
    out = apply_filters(df, FilterSpec(sort_by="Oldest"))
    assert list(out["year"]) == [2015, 2020]


def test_exports():
    df = to_frame(_sample())
    assert b"Randomized Controlled Trial" in to_csv(df)
    bib = to_bibtex(df).decode()
    assert bib.count("@") == 2 and "doi = {10.1/a}" in bib
    assert to_ris(df).decode().count("ER  -") == 2
    assert to_json(df).startswith(b"[")

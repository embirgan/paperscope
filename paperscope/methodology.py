"""Rule-based methodology classifier.

Each methodology has weighted regex cues. A paper's title + abstract (or Scholar
snippet) + keywords are scanned; cues found in the title count 1.5x. The summed weight
turns into a 0–1 confidence. Rules are transparent: every match is kept as
evidence and shown in the dashboard, so users can see *why* a paper was tagged.

Also derives:
  * research_type   – Quantitative / Qualitative / Mixed / Review / Theoretical / Design
  * evidence_level  – 1 (systematic review) … 7 (expert opinion), for evidence-based filtering
  * sample_size     – largest "n = 250" / "250 participants" style number found
  * study_subject   – Human / Animal / In vitro / Computational / Unspecified
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional

from .models import Paper


@dataclass(frozen=True)
class Method:
    name: str
    family: str                    # Quantitative / Qualitative / Mixed / Review / Theoretical / Design
    cues: tuple[tuple[str, float], ...]
    evidence_level: Optional[int] = None
    description: str = ""


def _m(name, family, cues, level=None, desc=""):
    return Method(name, family, tuple(cues), level, desc)


METHODS: list[Method] = [
    _m("Systematic Review / Meta-analysis", "Review", [
        (r"systematic(?:\s+literature)?\s+review", 3), (r"meta[- ]?analys[ie]s", 3),
        (r"\bprisma\b", 2), (r"pooled (?:analysis|estimate)", 1.5), (r"scoping review", 2.5),
        (r"umbrella review", 2.5), (r"forest plot|heterogeneity \(?i\s*(?:2|²)", 1.5),
        (r"(?:searched|search of) (?:pubmed|medline|embase|scopus|web of science|cochrane)", 2),
    ], 1, "Structured synthesis of prior studies, often statistical pooling."),
    _m("Literature / Narrative Review", "Review", [
        (r"(?:narrative|literature|critical|state[- ]of[- ]the[- ]art) review", 2.5),
        (r"\b(?:this|we) review\b", 1.5), (r"\b(?:a|comprehensive) survey (?:of|on)\b", 2.5),
        (r"\breview of (?:the )?(?:literature|recent|current)", 2), (r"\boverview of\b", 1),
        (r"\btutorial\b", 1),
    ], 7, "Non-systematic overview of a field."),
    _m("Randomized Controlled Trial", "Quantitative", [
        (r"randomi[sz]ed[- ](?:controlled|clinical|placebo)", 3), (r"\brcts?\b", 2.5),
        (r"randomly (?:assigned|allocated)", 2.5), (r"double[- ]blind", 2),
        (r"placebo[- ]controlled|\bplacebo\b", 1.5), (r"intention[- ]to[- ]treat", 2),
    ], 2, "Participants randomly allocated to intervention vs control."),
    _m("Quasi-experimental", "Quantitative", [
        (r"quasi[- ]experiment", 3), (r"difference[- ]in[- ]differences?", 3),
        (r"regression discontinuity", 3), (r"natural experiment", 2.5),
        (r"pre[- ]?test.{0,15}post[- ]?test", 2), (r"propensity score", 2),
        (r"instrumental variables?", 2), (r"interrupted time[- ]series", 2.5),
    ], 3, "Causal design without full randomisation."),
    _m("Controlled / Lab Experiment", "Quantitative", [
        (r"controlled experiments?", 2), (r"laboratory (?:experiment|study)", 2),
        (r"\bin vitro\b", 1.5), (r"\bin vivo\b", 1.5), (r"experimental (?:study|design|group)", 2),
        (r"\bwe conducted (?:an? )?experiments?\b", 1.5), (r"\b(?:treatment|control) group\b", 1.5),
        (r"between[- ]subjects|within[- ]subjects", 2),
    ], 3, "Manipulation of variables under controlled conditions."),
    _m("Cohort / Longitudinal", "Quantitative", [
        (r"\bcohort\b", 2.5), (r"longitudinal", 2.5), (r"prospective(?:ly)?", 1.5),
        (r"follow[- ]?up (?:of|period|study)|followed (?:up )?for", 1.5),
        (r"panel (?:data|study|survey)", 2), (r"retrospective (?:study|analysis|review)", 2),
    ], 3, "Follows a group over time."),
    _m("Case-control", "Quantitative", [
        (r"case[- ]control", 3), (r"matched controls?", 2), (r"odds ratios?", 1),
    ], 4, "Compares cases with an outcome to controls without it."),
    _m("Cross-sectional / Survey", "Quantitative", [
        (r"cross[- ]sectional", 3), (r"\bquestionnaires?\b", 2),
        (r"\b(?:online|web|national|household) survey\b", 2.5),
        (r"\bsurvey (?:data|study|of \d|respondents|instrument)", 2), (r"\brespondents\b", 2),
        (r"likert", 2), (r"self[- ]report(?:ed)?", 1.5), (r"\bprevalence\b", 1),
    ], 5, "Snapshot measurement at one time, often via questionnaire."),
    _m("Case Study / Case Report", "Qualitative", [
        (r"case stud(?:y|ies)", 2.5), (r"case reports?", 3), (r"case series", 2.5),
        (r"\bwe (?:present|report) (?:a|the) case\b", 3),
    ], 6, "In-depth investigation of one or a few cases."),
    _m("Qualitative (Interviews / Thematic)", "Qualitative", [
        (r"\bqualitative\b", 2), (r"(?:semi|un)[- ]?structured interviews?", 3),
        (r"in[- ]depth interviews?", 3), (r"\binterview(?:s|ed)\b", 1.5), (r"focus groups?", 3),
        (r"thematic(?:al)? analysis", 3), (r"grounded theory", 3), (r"ethnograph", 3),
        (r"phenomenolog", 2.5), (r"(?:qualitative )?content analysis", 1.5),
        (r"discourse analysis", 2.5), (r"narrative inquiry", 2.5), (r"\bnvivo\b", 2),
    ], 6, "Non-numerical data: interviews, observation, texts."),
    _m("Mixed Methods", "Mixed", [
        (r"mixed[- ]methods?", 3.5), (r"multi[- ]?method", 2.5), (r"triangulat", 1.5),
        (r"(?:quantitative and qualitative|qualitative and quantitative)", 2.5),
        (r"explanatory sequential|convergent parallel", 3),
    ], None, "Combines quantitative and qualitative strands."),
    _m("Machine Learning / Deep Learning", "Quantitative", [
        (r"machine learning", 2.5), (r"deep (?:learning|neural)", 3), (r"neural networks?", 2.5),
        (r"\btransformers?\b", 1.5), (r"large language models?|\bllms?\b", 2.5),
        (r"random forests?", 2), (r"support vector", 2), (r"\bxgboost\b|gradient boost", 2),
        (r"convolutional|\bcnns?\b", 2), (r"\blstm\b|recurrent neural", 2),
        (r"reinforcement learning", 2.5), (r"fine[- ]tun", 1.5), (r"\bclassifiers?\b", 1),
        (r"(?:training|test) (?:set|data)", 1), (r"\bbert\b|\bgpt\b", 2),
    ], None, "Learned predictive / generative models."),
    _m("Statistical / Econometric Modelling", "Quantitative", [
        (r"(?:linear|logistic|multiple|poisson|cox|multivariate) regression", 2.5),
        (r"\bregression (?:analysis|model)", 2), (r"structural equation model", 3),
        (r"\bsem\b|\bpls[- ]sem\b", 1.5), (r"\banova\b|\bancova\b|\bmanova\b", 2),
        (r"multilevel|hierarchical linear|mixed[- ]effects", 2.5), (r"econometric", 2.5),
        (r"bayesian", 1.5), (r"time[- ]series", 1.5), (r"factor analysis", 2),
        (r"\bfixed effects\b|\brandom effects\b", 1.5), (r"statistically significant|p\s*<\s*0?\.0", 1),
    ], None, "Inferential statistics and econometric models."),
    _m("Simulation / Computational Modelling", "Quantitative", [
        (r"simulations?\b", 2), (r"monte carlo", 2.5), (r"agent[- ]based", 3),
        (r"finite[- ]element", 3), (r"computational fluid dynamics|\bcfd\b", 3),
        (r"numerical (?:model|simulation|method|study)", 2.5), (r"system dynamics", 2.5),
        (r"molecular dynamics", 3), (r"density functional theory|\bdft\b", 2.5),
        (r"discrete[- ]event", 2.5),
    ], None, "Computer models of a system's behaviour."),
    _m("Theoretical / Analytical", "Theoretical", [
        (r"\bwe prove\b", 3), (r"\btheorems?\b", 2), (r"\blemma\b|\bproofs?\b", 2),
        (r"closed[- ]form", 2), (r"analytical (?:model|solution|framework|derivation)", 2),
        (r"(?:conceptual|theoretical) (?:framework|model|analysis|paper)", 2.5),
        (r"\bwe (?:derive|formali[sz]e)\b", 2), (r"upper bound|lower bound", 1.5),
    ], None, "Formal derivations, proofs or conceptual theory."),
    _m("Bibliometric / Scientometric", "Quantitative", [
        (r"bibliometric", 3.5), (r"scientometric", 3.5), (r"co[- ]citation", 3),
        (r"citation analysis", 2.5), (r"vosviewer|citespace|bibliometrix", 3),
        (r"co[- ]?authorship network", 2.5),
    ], None, "Quantitative analysis of publications and citations."),
    _m("Design / System Development", "Design", [
        (r"design science", 3), (r"\bprototypes?\b", 2),
        (r"\bwe (?:propose|present|introduce|develop) (?:a|an|the)? ?(?:novel |new )?"
         r"(?:system|framework|tool|platform|architecture|method|approach|algorithm|model)", 2.5),
        (r"\bimplementation of\b", 1), (r"\b(?:open[- ]source|software) (?:tool|library|package)", 2),
    ], None, "Building and demonstrating an artefact (system, algorithm, tool)."),
    _m("Benchmark / Comparative Evaluation", "Quantitative", [
        (r"\bbenchmark", 2.5), (r"comparative (?:study|analysis|evaluation)", 2.5),
        (r"\bwe compare\b|\bcompared (?:with|to|against)\b", 1.5), (r"outperform", 2),
        (r"state[- ]of[- ]the[- ]art (?:methods|baselines|results)", 1.5), (r"\bablation\b", 2),
    ], None, "Head-to-head comparison of methods on common data."),
    _m("Delphi / Expert Consensus", "Qualitative", [
        (r"\bdelphi\b", 3.5), (r"expert (?:panel|consensus|opinion|elicitation)", 2.5),
        (r"nominal group technique", 3), (r"consensus statement|position statement", 2.5),
    ], 7, "Structured agreement among experts."),
    _m("Action / Participatory Research", "Qualitative", [
        (r"action research", 3.5), (r"participatory", 2.5), (r"community[- ]based", 1.5),
        (r"co[- ]design", 2),
    ], 6, "Research done with stakeholders to drive change."),
]

METHOD_NAMES = [m.name for m in METHODS]
_BY_NAME = {m.name: m for m in METHODS}
RESEARCH_TYPES = ["Quantitative", "Qualitative", "Mixed", "Review", "Theoretical", "Design",
                  "Unclassified"]
EVIDENCE_LABELS = {
    1: "1 · Systematic review / meta-analysis", 2: "2 · Randomized controlled trial",
    3: "3 · Cohort / quasi-experimental / lab", 4: "4 · Case-control",
    5: "5 · Cross-sectional / survey", 6: "6 · Case study / qualitative",
    7: "7 · Expert opinion / narrative review",
}

_COMPILED = [(m, [(re.compile(p, re.I), w) for p, w in m.cues]) for m in METHODS]

_SAMPLE_PATTERNS = [
    re.compile(r"\b[nN]\s*=\s*(\d{1,3}(?:,\d{3})+|\d+)"),
    re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d{2,})\s+(?:\w+\s+){0,2}?(?:participants|patients|subjects|"
               r"respondents|students|adults|children|individuals|women|men|people|persons|"
               r"volunteers|employees|teachers|households|firms|companies|cases|interviewees|"
               r"users|nurses|physicians|infants|adolescents)\b", re.I),
]
_SUBJECT_PATTERNS = [
    ("Human", re.compile(r"\b(participants|patients|respondents|students|adults|children|"
                         r"women|men|people|volunteers|interviews?|humans?)\b", re.I)),
    ("Animal", re.compile(r"\b(mice|mouse|rats?|murine|zebrafish|rodents?|primates?|"
                          r"animal model|canine|porcine|bovine)\b", re.I)),
    ("In vitro", re.compile(r"\b(in vitro|cell lines?|cultured cells|organoids?)\b", re.I)),
    ("Computational", re.compile(r"\b(simulation|dataset|benchmark|algorithm|neural network|"
                                 r"in silico|machine learning)\b", re.I)),
]


def classify_text(title: str, abstract: str = "", keywords: Iterable[str] = (),
                  pub_type: str = "") -> dict:
    """Classify free text. Returns dict with methods, evidence, primary, research_type, ..."""
    title = title or ""
    body = " ".join([abstract or "", " ".join(keywords or [])])
    scores: dict[str, float] = {}
    evidence: dict[str, list[str]] = {}
    for method, cues in _COMPILED:
        s, hits = 0.0, []
        for rx, w in cues:
            t_hit = rx.search(title)
            b_hit = rx.search(body)
            if t_hit:
                s += w * 1.5
                hits.append(t_hit.group(0).lower())
            elif b_hit:
                s += w
                hits.append(b_hit.group(0).lower())
        if s:
            scores[method.name] = s
            evidence[method.name] = sorted(set(hits))

    # OpenAlex publication type is a strong hint for reviews.
    if (pub_type or "").lower() == "review" and not (
            {"Systematic Review / Meta-analysis", "Literature / Narrative Review"} & scores.keys()):
        scores["Literature / Narrative Review"] = 2.5
        evidence["Literature / Narrative Review"] = ["publication type: review"]

    # confidence: saturating transform of the score; a single strong cue (3) ≈ 0.6
    methods = {k: round(v / (v + 2.0), 3) for k, v in scores.items()}
    methods = dict(sorted(methods.items(), key=lambda kv: -kv[1]))
    primary = next(iter(methods), "Unclassified")

    return {
        "methods": methods,
        "method_evidence": evidence,
        "primary_method": primary,
        "research_type": _research_type(methods),
        "evidence_level": _evidence_level(methods),
        "sample_size": extract_sample_size(title + " " + (abstract or "")),
        "study_subject": _subject(title + " " + (abstract or "")),
    }


def classify(paper: Paper, min_confidence: float = 0.3) -> Paper:
    """Classify a Paper in place (methods below ``min_confidence`` are dropped)."""
    r = classify_text(paper.title, paper.abstract, paper.keywords, paper.pub_type)
    paper.methods = {k: v for k, v in r["methods"].items() if v >= min_confidence}
    paper.method_evidence = {k: v for k, v in r["method_evidence"].items() if k in paper.methods}
    paper.primary_method = next(iter(paper.methods), "Unclassified")
    paper.research_type = _research_type(paper.methods)
    paper.evidence_level = _evidence_level(paper.methods)
    paper.sample_size = r["sample_size"]
    paper.study_subject = r["study_subject"]
    return paper


def _research_type(methods: dict[str, float]) -> str:
    if not methods:
        return "Unclassified"
    families = {}
    for name, conf in methods.items():
        fam = _BY_NAME[name].family
        families[fam] = max(families.get(fam, 0), conf)
    top_family = max(families, key=families.get)
    if "Mixed" in families and families["Mixed"] >= 0.5:
        return "Mixed"
    if top_family == "Review":
        return "Review"
    if families.get("Quantitative", 0) >= 0.5 and families.get("Qualitative", 0) >= 0.5:
        return "Mixed"
    return top_family


def _evidence_level(methods: dict[str, float]) -> Optional[int]:
    levels = [_BY_NAME[n].evidence_level for n, c in methods.items()
              if _BY_NAME[n].evidence_level and c >= 0.5]
    return min(levels) if levels else None


def extract_sample_size(text: str) -> Optional[int]:
    best = None
    for rx in _SAMPLE_PATTERNS:
        for m in rx.finditer(text or ""):
            n = int(m.group(1).replace(",", ""))
            if re.search(r"\b(?:from|among|out of|population of)\s+$", text[max(0, m.start() - 15):m.start()], re.I):
                continue  # "recruited from 11,500 students" is the population, not the sample
            if 1900 <= n <= 2100 and not m.group(0).lower().startswith("n"):
                continue  # probably a year ("2019 students" is rare; "in 2019" is common)
            if 2 <= n <= 50_000_000 and (best is None or n > best):
                best = n
    return best


def _subject(text: str) -> str:
    counts = {label: len(rx.findall(text or "")) for label, rx in _SUBJECT_PATTERNS}
    label, n = max(counts.items(), key=lambda kv: kv[1])
    return label if n else "Unspecified"


def method_description(name: str) -> str:
    m = _BY_NAME.get(name)
    return m.description if m else ""

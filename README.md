<!-- prettier-ignore -->
<div align="center">

# PaperScope

**Search research papers by keyword, then filter them by the methodology they use.**

![Python](https://img.shields.io/badge/Python-3.9+-3776ab?style=flat-square&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-dashboard-ff4b4b?style=flat-square&logo=streamlit&logoColor=white)
![Platforms](https://img.shields.io/badge/macOS%20%7C%20Windows%20%7C%20Linux-supported-3c873a?style=flat-square)
[![Built on scihub.py](https://img.shields.io/badge/built%20on-scihub.py-555?style=flat-square&logo=github)](https://github.com/zaytoun/scihub.py)
[![Data from OpenAlex](https://img.shields.io/badge/data-OpenAlex-e2733a?style=flat-square)](https://openalex.org)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)

[Overview](#overview) • [Getting started](#getting-started) • [Usage](#usage) • [How it works](#how-it-works) • [Troubleshooting](#troubleshooting)

</div>

## Overview

PaperScope turns a keyword search into a filtered list of papers you can work with. It queries Google Scholar through [scihub.py](https://github.com/zaytoun/scihub.py) and the [OpenAlex](https://openalex.org) index of 250M+ works, and merges duplicates. It tags each paper with the **study design it uses**: RCT, cohort, qualitative interviews, meta-analysis, machine learning, simulation and 14 more. Then you filter, compare and export in an interactive dashboard.

> [!NOTE]
> PaperScope always tries a paper's open-access copy first. Sci-Hub is only used as a fallback for PDFs. Check that using it is legal where you are.

### Features

- **Keyword search** across Google Scholar (via scihub.py) and OpenAlex, with duplicates merged and results ranked by relevance
- **Methodology classification**: 20 study designs, each with a confidence score and the exact phrases that triggered it
- **Research profile per paper**: research type, evidence level (1 = systematic review … 7 = expert opinion), sample size and study subject
- **20+ filters**: methodology (any/all/exclude), confidence, evidence level, sample size, year, citations, open access, venue, author, publication type, language, required/excluded terms
- **Interactive dashboard** with paper cards, a sortable table, trend charts, an evidence pyramid, methods-over-time and co-occurrence heatmaps
- **Reading list** with one-click ZIP download of all its PDFs
- **Export** to CSV, BibTeX, RIS (Zotero, Mendeley, EndNote) and JSON
- **Command line** for scripted searches, exports and downloads

## Getting started

All you need is an internet connection. The setup installs Python 3.12 if your computer doesn't have Python 3.9+ yet.

### 1. Download

```bash
git clone https://github.com/embirgan/paperscope.git
cd paperscope
```

Or use **Code → Download ZIP** on GitHub and unzip it.

### 2. Run the setup once

| System | Setup | What it does |
|---|---|---|
| macOS | Double-click `setup.command` | Installs Python if needed (Homebrew or python.org), clears the download quarantine, creates `.venv`, installs dependencies, runs the self-test, adds a **PaperScope** app to the Desktop |
| Windows | Double-click `setup.bat` | Installs Python if needed (winget or python.org, no admin rights), unblocks the files, creates `.venv`, installs dependencies, runs the self-test, adds Desktop and Start menu shortcuts |
| Linux | `bash setup.command --no-shortcut` | Same, using your system Python |

> [!TIP]
> On macOS, Gatekeeper blocks the first double-click on a downloaded script. Right-click `setup.command` → **Open** → **Open**, or run `bash setup.command` in Terminal. The setup then clears the block for every file in the folder.

### 3. Start PaperScope

Double-click the **PaperScope** shortcut on your Desktop. You can also use `run.command` (macOS), `run.bat` (Windows) or `./run.sh` (Linux). The dashboard opens in your browser at http://localhost:8501.

Both setups accept `--no-shortcut` / `-NoShortcut`, and `--uninstall` / `-Uninstall` to remove `.venv` and the shortcuts.

<details>
<summary>Manual setup</summary>

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Use a virtual environment: Homebrew and python.org Python refuse system-wide `pip install` ("externally-managed-environment").

</details>

## Usage

### Dashboard

1. Enter keywords in the sidebar, pick your sources and press **Search**.
2. Narrow the results with the **Methodology**, **Publication** and **Text** filters.
3. Open **Abstract & methodology evidence** on any card to see why a paper was tagged.
4. Use **Get PDF** or **Save**, then export from the **Export** tab.

| Tab | What it shows |
|---|---|
| Papers | Cards with highlighted abstracts and confidence bars, or a sortable, selectable table |
| Insights | Papers per year by research type, citation impact over time, top venues, authors and keywords |
| Methodology | Method frequencies, research-type split, evidence pyramid, methods over time, methods that appear together |
| Reading list | Saved papers and a ZIP of their PDFs |
| Export | CSV, BibTeX, RIS and JSON for filtered results or the reading list |

### Command line

```bash
# RCTs since 2018 on a topic
python cli.py "mindfulness anxiety students" --method "Randomized Controlled Trial" --since 2018

# Qualitative studies, exported to BibTeX
python cli.py "remote work productivity" --type Qualitative --export results.bib

# Highly cited OpenAlex results, with their PDFs
python cli.py "deep learning sepsis" --source openalex --min-citations 50 --download pdfs/

# All methodologies the classifier knows
python cli.py --list-methods
```

Run `python cli.py --help` for every option, including `--evidence`, `--min-sample`, `--include`, `--exclude`, `--oa` and `--sort`.

## How it works

```mermaid
flowchart LR
    Q[Keywords] --> GS[Google Scholar<br/>via scihub.py]
    Q --> OA[OpenAlex]
    GS -- enrich: abstract, DOI, OA link --> OA
    GS --> M[Merge & de-duplicate]
    OA --> M
    M --> C[Classify methodology]
    C --> R[Rank by relevance]
    R --> D[Dashboard / CLI]
    D -- Get PDF --> P{Open-access link?}
    P -- yes --> PDF[(PDF)]
    P -- no --> SH[Sci-Hub via scihub.py] --> PDF
```

### Methodology classification

Each of the 20 methodologies has a set of weighted cue phrases. For example, *"randomly assigned"* counts toward Randomized Controlled Trial, *"thematic analysis"* toward Qualitative and *"difference-in-differences"* toward Quasi-experimental. They are matched against the title, abstract and keywords. A match in the title counts 1.5×, and the total becomes a confidence between 0% and 100%:

| Example abstract phrase | Detected as | Confidence |
|---|---|---|
| "randomized controlled trial" (title) + "randomly assigned" | Randomized Controlled Trial | 78% |
| "questionnaire", "self-report" | Cross-sectional / Survey | 64% |
| "repeated-measures ANOVA" | Statistical Modelling | 50% |

From the detected methods PaperScope derives the research type (Quantitative, Qualitative, Mixed, Review, Theoretical or Design) and the evidence level. It also extracts the sample size (`n = 240`, `1,204 participants`) and the study subject (Human, Animal, In vitro or Computational).

> [!IMPORTANT]
> This is fast, transparent phrase matching, not a full reading of the paper. It can confuse a measurement instrument with a study design (a questionnaire inside an RCT), and it cannot classify abstracts that never name their design. Check the matched phrases on each card, or raise **Min. methodology confidence** to about 0.6 to keep only clear cases.

### Using scihub.py

[`paperscope/vendor/scihub.py`](paperscope/vendor/scihub.py) is the unmodified upstream file (MIT). [`PaperScopeSciHub`](paperscope/scihub_client.py) subclasses it and fixes four problems in the upstream code:

| Upstream behaviour | Fix in PaperScope |
|---|---|
| `__init__` loads mirrors from the offline `sci-hub.now.sh` and crashes | Configurable mirror list, editable in the dashboard |
| `search()` returns only a title and URL | `search_rich()` also parses authors, year, venue, snippet, citations, PDF link and DOI |
| No timeouts, strict `Content-Type` check, `<iframe>` pages only | `fetch_pdf()` tries each mirror with timeouts, checks the `%PDF` signature, and also handles `<embed>`/`<object>` pages |
| A CAPTCHA page looks like "no results" | Raises `ScholarBlocked`, which the dashboard reports |

### Project structure

```text
├── app.py                 # Streamlit dashboard
├── cli.py                 # Command line interface
├── paperscope/
│   ├── scihub_client.py   # scihub.py subclass: Scholar search + PDF fetching
│   ├── openalex.py        # OpenAlex search and enrichment
│   ├── methodology.py     # Methodology taxonomy and classifier
│   ├── pipeline.py        # Search → merge → classify → rank
│   ├── filters.py         # DataFrame conversion and filters
│   ├── export.py          # CSV, BibTeX, RIS, JSON
│   └── vendor/scihub.py   # Upstream scihub.py (unmodified)
├── tests/                 # Offline test suite (python -m pytest -q)
├── setup.command / setup.bat / setup.ps1   # One-time setup (macOS, Windows)
└── run.command / run.sh / run.bat           # Launchers
```

## Troubleshooting

<details>
<summary><b>Google Scholar returns no results or a "verification page" warning</b></summary>

Google often answers automated requests with a JavaScript check that scihub.py cannot pass. PaperScope reports this and uses the OpenAlex results instead. Try again later, or set a proxy under **Advanced** in the sidebar.

</details>

<details>
<summary><b>"Could not fetch the PDF"</b></summary>

Sci-Hub mirrors change often and some show a robot check. Edit the mirror list under **Advanced**: the mirrors are tried top to bottom. Papers that are open access download directly without Sci-Hub.

</details>

<details>
<summary><b>Many papers are "Unclassified"</b></summary>

Google Scholar snippets are only two lines long. Keep **Enrich Scholar results via OpenAlex** enabled, so papers are classified from their full abstracts.

</details>

<details>
<summary><b>Port 8501 is already in use</b></summary>

Run the launcher with another port: `PAPERSCOPE_PORT=8600 ./run.command` (macOS/Linux), or `set PAPERSCOPE_PORT=8600` before `run.bat` (Windows).

</details>

> [!TIP]
> Set the environment variable `OPENALEX_MAILTO=you@example.org` to use OpenAlex's faster "polite pool".

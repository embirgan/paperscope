"""PaperScope's adapter around zaytoun/scihub.py.

The upstream ``SciHub`` class gives us two things:
  * ``search()``  – a Google Scholar scraper (returns only title + url), and
  * ``fetch()`` / ``download()`` – resolve a DOI / PMID / URL to a PDF via Sci-Hub.

Upstream problems this subclass fixes, without editing the vendored file:
  * ``__init__`` asks https://sci-hub.now.sh for mirrors. That site is gone, so
    constructing ``SciHub()`` crashes. We take a mirror list instead.
  * ``search()`` drops authors, year, venue, snippet and citation counts, which we
    need for methodology classification and filtering. ``search_rich()`` keeps them.
  * Requests have no timeouts, and the PDF check expects an exact
    ``Content-Type`` that current mirrors don't send. ``fetch_pdf()`` walks
    the mirror list with timeouts and checks the ``%PDF`` signature instead.
"""
from __future__ import annotations

import logging
import random
import re
import time
from typing import Optional
from urllib.parse import urljoin, urlparse

import requests

try:
    from .vendor.scihub import SCHOLARS_BASE_URL, SciHub
    from .vendor.scihub import logger as _upstream_logger
except ImportError as exc:  # pragma: no cover - only when deps are missing
    raise ImportError(
        "scihub.py needs its dependencies: pip install retrying beautifulsoup4 requests"
    ) from exc

from .models import DOI_IN_TEXT, Paper, clean_doi

_upstream_logger.setLevel(logging.WARNING)  # upstream defaults to DEBUG
log = logging.getLogger("paperscope.scihub")

# Order matters: fetch_pdf tries them in turn. Mirrors change often; edit in the dashboard.
DEFAULT_MIRRORS = [
    "https://sci-hub.ee",
    "https://sci-hub.se",
    "https://sci-hub.st",
    "https://sci-hub.ru",
    "https://sci-hub.wf",
]

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


class ScholarBlocked(RuntimeError):
    """Google Scholar returned a CAPTCHA / rate-limit page."""


class PaperScopeSciHub(SciHub):
    """``SciHub`` with a working constructor, richer search and sturdier PDF fetching."""

    def __init__(self, mirrors: Optional[list[str]] = None, proxy: Optional[str] = None,
                 timeout: float = 20.0):
        # Deliberately does not call super().__init__() (see module docstring).
        self.sess = requests.Session()
        self.sess.headers.update(BROWSER_HEADERS)
        self.timeout = timeout
        mirrors = [m.strip().rstrip("/") for m in (mirrors or DEFAULT_MIRRORS) if m.strip()]
        self.available_base_url_list = mirrors or list(DEFAULT_MIRRORS)
        self.base_url = self.available_base_url_list[0] + "/"
        self.set_proxy(proxy)  # upstream method

    # ------------------------------------------------------------------ search
    def search_rich(self, query: str, limit: int = 20, year_from: Optional[int] = None,
                    year_to: Optional[int] = None, polite_delay: tuple[float, float] = (1.0, 2.5)
                    ) -> list[Paper]:
        """Search Google Scholar and return fully-parsed :class:`Paper` objects.

        Raises :class:`ScholarBlocked` on CAPTCHA, ``requests.RequestException`` on network errors.
        Papers collected before a block are attached to the exception as ``.partial``.
        """
        papers: list[Paper] = []
        start = 0
        while len(papers) < limit:
            params = {"q": query, "start": start, "hl": "en"}
            if year_from:
                params["as_ylo"] = year_from
            if year_to:
                params["as_yhi"] = year_to
            res = self.sess.get(SCHOLARS_BASE_URL, params=params, timeout=self.timeout)
            if res.status_code == 429 or _looks_blocked(res.text):
                err = ScholarBlocked("Google Scholar asked for a CAPTCHA (too many requests).")
                err.partial = papers  # type: ignore[attr-defined]
                raise err
            page = parse_scholar_html(res.text, rank_offset=len(papers))
            if not page:
                # A genuine "no results" page still has the results container.
                if start == 0 and "gs_res_ccl" not in res.text and "did not match" not in res.text:
                    err = ScholarBlocked("Google Scholar returned a verification page instead "
                                         "of results (automated access blocked).")
                    err.partial = papers  # type: ignore[attr-defined]
                    raise err
                break
            papers.extend(page)
            start += 10
            if len(papers) < limit:
                time.sleep(random.uniform(*polite_delay))
        return papers[:limit]

    # ------------------------------------------------------------------ PDFs
    def _search_direct_url(self, identifier: str) -> Optional[str]:
        """Override: newer Sci-Hub pages use <embed>/<object> as well as <iframe>."""
        res = self.sess.get(self.base_url + identifier, verify=False, timeout=self.timeout)
        return extract_pdf_link(res.text, self.base_url)

    def fetch_pdf(self, identifier: str) -> dict:
        """Resolve ``identifier`` (DOI, PMID or URL) to PDF bytes, trying every mirror.

        Returns ``{'pdf': bytes, 'url': str, 'name': str}`` or ``{'err': str}``.
        """
        if not identifier:
            return {"err": "This paper has no DOI or URL to look up."}
        identifier = clean_doi(identifier) or identifier
        errors = []
        for mirror in list(self.available_base_url_list):
            self.base_url = mirror + "/"
            try:
                url = self._get_direct_url(identifier)  # upstream: direct link vs Sci-Hub lookup
                if not url:
                    errors.append(f"{mirror}: no PDF on page (robot check or not in Sci-Hub)")
                    continue
                res = self.sess.get(url, verify=False, timeout=self.timeout * 2)
                if res.content[:4] == b"%PDF" or "pdf" in res.headers.get("Content-Type", ""):
                    name = self._generate_name(res)  # upstream: md5 + url tail
                    if not name.lower().endswith(".pdf"):
                        name += ".pdf"
                    return {"pdf": res.content, "url": url, "name": name}
                errors.append(f"{mirror}: got a web page instead of a PDF (CAPTCHA?)")
            except requests.RequestException as exc:
                errors.append(f"{mirror}: {type(exc).__name__}")
        return {"err": "Could not fetch the PDF. " + "; ".join(errors)}

    def download_pdf(self, identifier: str, destination: str = "") -> dict:
        """Like upstream ``download()`` but via :meth:`fetch_pdf` (saves with upstream ``_save``)."""
        import os
        data = self.fetch_pdf(identifier)
        if "err" not in data:
            path = os.path.join(destination, data["name"])
            self._save(data["pdf"], path)
            data["path"] = path
        return data


# ---------------------------------------------------------------------------- parsing helpers
def _looks_blocked(html: str) -> bool:
    h = html.lower()
    return ("gs_captcha" in h
            or ("captcha" in h and 'class="gs_r' not in h)
            or "unusual traffic" in h
            or "/sorry/index" in h
            or "sgsync" in h)


def parse_scholar_html(html: str, rank_offset: int = 0) -> list[Paper]:
    """Parse one Google Scholar results page into Papers (no network)."""
    soup = SciHub._get_soup(None, html)  # reuse upstream helper
    out: list[Paper] = []
    for block in soup.find_all("div", class_="gs_r"):
        if block.find("table"):          # upstream skips these (author profile tables)
            continue
        h3 = block.find("h3", class_="gs_rt")
        if not h3:
            continue
        for tag in h3.find_all("span", class_=re.compile(r"gs_ct")):
            tag.decompose()              # "[PDF]", "[HTML]", "[CITATION]" badges
        link = h3.find("a")
        title = (link.get_text(" ", strip=True) if link else h3.get_text(" ", strip=True))
        if not title:
            continue
        url = link["href"] if link and link.has_attr("href") else ""

        pdf_url = ""
        pdf_box = block.find("div", class_="gs_ggs") or block.find("div", class_="gs_or_ggsm")
        if pdf_box and pdf_box.find("a", href=True):
            pdf_url = pdf_box.find("a", href=True)["href"]

        authors, venue, year = parse_byline(
            block.find("div", class_="gs_a").get_text(" ", strip=True)
            if block.find("div", class_="gs_a") else "")

        snippet_div = block.find("div", class_="gs_rs")
        snippet = snippet_div.get_text(" ", strip=True) if snippet_div else ""

        citations = 0
        for a in block.find_all("a"):
            m = re.match(r"Cited by (\d+)", a.get_text(strip=True))
            if m:
                citations = int(m.group(1))
                break

        doi = ""
        for candidate in (url, pdf_url):
            m = DOI_IN_TEXT.search(candidate or "")
            if m:
                doi = clean_doi(m.group(1).rstrip(".,;/"))
                break

        out.append(Paper(
            title=title, authors=authors, year=year, venue=venue, abstract=snippet,
            doi=doi, url=url, pdf_url=pdf_url, citations=citations,
            is_oa=bool(pdf_url), sources=["Google Scholar"],
            source_rank=rank_offset + len(out) + 1,
        ))
    return out


def parse_byline(text: str) -> tuple[list[str], str, Optional[int]]:
    """Parse ``'A Smith, B Jones… - Nature, 2019 - nature.com'``."""
    text = (text or "").replace("\xa0", " ").replace("…", "").strip()
    if not text:
        return [], "", None
    parts = [p.strip() for p in re.split(r"\s+-\s+", text)]
    authors = [a.strip() for a in parts[0].split(",") if a.strip()]
    venue, year = "", None
    if len(parts) > 1:
        mid = parts[1]
        m = re.search(r"\b(19|20)\d{2}\b", mid)
        if m:
            year = int(m.group(0))
            mid = (mid[:m.start()] + mid[m.end():])
        venue = mid.strip(" ,")
        if re.fullmatch(r"[\w.-]+\.(com|org|net|edu|gov|io|ac\.\w+)", venue or ""):
            venue = ""  # that's actually the host, not the venue
    return authors, venue, year


def extract_pdf_link(html: str, base_url: str) -> Optional[str]:
    """Find the PDF URL on a Sci-Hub article page."""
    soup = SciHub._get_soup(None, html)
    src = None
    for tag, attr in (("iframe", "src"), ("embed", "src"), ("object", "data")):
        el = soup.find(tag, attrs={attr: True})
        if el:
            src = el[attr]
            break
    if not src:
        m = re.search(r"location\.href\s*=\s*['\"]([^'\"]+\.pdf[^'\"]*)", html)
        if m:
            src = m.group(1)
    if not src:
        return None
    src = src.split("#")[0]
    if src.startswith("//"):
        return "https:" + src
    if src.startswith("/"):
        p = urlparse(base_url)
        return f"{p.scheme}://{p.netloc}{src}"
    return urljoin(base_url, src)

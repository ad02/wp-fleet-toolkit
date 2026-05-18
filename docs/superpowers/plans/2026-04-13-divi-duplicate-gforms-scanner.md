# Divi Duplicate Gravity Forms Scanner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Python scanner that identifies Divi-powered sites in the portfolio that ship duplicate Gravity Forms (same `gform_N` ID appearing twice — once in a desktop-only Divi module, once in a mobile-only one), a pattern that breaks reCAPTCHA binding.

**Architecture:** Async `httpx`-based crawler. Reads a CSV of active Divi sites, fetches homepage + contact-like URLs from each site's sitemap, parses HTML with BeautifulSoup to find duplicate `<form id="gform_N">` elements, classifies each occurrence's Divi parent container as desktop or mobile, and writes findings to a timestamped CSV.

**Tech Stack:** Python 3.11+, `httpx`, `beautifulsoup4` + `lxml`, `tenacity` (already a dep), `pytest` + `pytest-asyncio` + `respx` for tests.

---

## Spec Adaptation Notes

The spec (2026-04-13-divi-duplicate-gforms-scanner-design.md) describes site discovery via Monday API. The existing repo persists the Monday-filtered active-Divi list as `data/reports/active-divi-sites-2026-04-09.csv` (produced by separate Monday scripts). This plan reads that CSV directly — the Monday query is out of scope for this scanner and is handled by existing pipeline. HTML Divi re-verification (from spec) is kept as defense-in-depth in case the CSV is stale.

The spec mentions `aiohttp`; the repo already depends on `httpx`. This plan uses `httpx.AsyncClient`.

---

## File Structure

New package `core/divi_gform/` — one responsibility per file:

| File | Responsibility |
|---|---|
| `core/divi_gform/__init__.py` | Package marker, version, public exports |
| `core/divi_gform/models.py` | Dataclasses: `Site`, `PageFinding`, `SiteResult` |
| `core/divi_gform/detector.py` | Pure HTML detection: `is_divi_site`, `find_duplicate_gforms`, `classify_container` |
| `core/divi_gform/sitemap.py` | Pure: parse sitemap XML, filter URLs by regex, cap at N |
| `core/divi_gform/fetcher.py` | Async HTTP GET with retries, timeouts, User-Agent |
| `core/divi_gform/sites.py` | Read active-divi-sites CSV → `list[Site]` |
| `core/divi_gform/scanner.py` | Per-site orchestration: Divi check → URL select → scan each URL |
| `core/divi_gform/report.py` | Write `list[SiteResult]` → CSV |
| `scripts/scan_divi_duplicate_gforms.py` | CLI entry, argument parsing, top-level `asyncio.run` |
| `tests/divi_gform/__init__.py` | Test package marker |
| `tests/divi_gform/test_detector.py` | Detector unit tests |
| `tests/divi_gform/test_sitemap.py` | Sitemap parse + filter tests |
| `tests/divi_gform/test_sites.py` | CSV reader tests |
| `tests/divi_gform/test_fetcher.py` | Fetcher tests (respx mocked) |
| `tests/divi_gform/test_scanner.py` | End-to-end scanner test (respx mocked) |
| `tests/divi_gform/test_report.py` | CSV writer tests |
| `tests/fixtures/divi_gform/clean_divi_page.html` | Divi page with one form |
| `tests/fixtures/divi_gform/duplicate_gform_page.html` | Divi page with two `gform_3` — one desktop, one mobile |
| `tests/fixtures/divi_gform/two_different_forms.html` | `gform_1` + `gform_2` (not a duplicate) |
| `tests/fixtures/divi_gform/not_divi.html` | WordPress page without Divi markers |
| `tests/fixtures/divi_gform/sitemap.xml` | Sample sitemap with contact-like and non-contact URLs |

---

## Task 1: Package scaffold and dependencies

**Files:**
- Create: `core/divi_gform/__init__.py`
- Create: `core/divi_gform/models.py`
- Create: `tests/divi_gform/__init__.py`
- Modify: `pyproject.toml`

- [ ] **Step 1: Add beautifulsoup4 and lxml to pyproject.toml**

Edit `pyproject.toml`, add to `dependencies` list (after `weasyprint>=62.0`):

```toml
    "beautifulsoup4>=4.12",
    "lxml>=5.0",
```

- [ ] **Step 2: Install the new dependencies**

Run: `pip install -e ".[dev]"`
Expected: successful install of beautifulsoup4 and lxml.

- [ ] **Step 3: Create package markers and models**

Create `core/divi_gform/__init__.py`:

```python
"""Divi duplicate Gravity Forms scanner."""
__version__ = "0.1.0"
```

Create `core/divi_gform/models.py`:

```python
"""Data models for the Divi Gravity Forms scanner."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ScanStatus = Literal["affected", "clean", "not_divi", "no_sitemap", "fetch_failed"]


@dataclass
class Site:
    """A single site to scan."""
    domain: str
    account_name: str = ""


@dataclass
class PageFinding:
    """A single duplicate-form finding on one URL."""
    url: str
    form_id: str
    occurrences: int
    desktop_container: str
    mobile_container: str
    notes: str = ""


@dataclass
class SiteResult:
    """Aggregated scan outcome for one site."""
    domain: str
    status: ScanStatus
    findings: list[PageFinding] = field(default_factory=list)
    notes: str = ""
```

Create `tests/divi_gform/__init__.py`:

```python
```

(empty file marks the package)

- [ ] **Step 4: Verify imports work**

Run: `python -c "from core.divi_gform.models import Site, PageFinding, SiteResult; print('ok')"`
Expected: `ok`

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml core/divi_gform/ tests/divi_gform/__init__.py
git commit -m "feat(divi-gform): scaffold scanner package + models"
```

---

## Task 2: HTML detector — `is_divi_site`

**Files:**
- Create: `core/divi_gform/detector.py`
- Create: `tests/divi_gform/test_detector.py`
- Create: `tests/fixtures/divi_gform/clean_divi_page.html`
- Create: `tests/fixtures/divi_gform/not_divi.html`

- [ ] **Step 1: Create test fixtures**

Create `tests/fixtures/divi_gform/clean_divi_page.html`:

```html
<!DOCTYPE html>
<html>
<head>
  <link rel="stylesheet" href="/wp-content/themes/Divi/style.css">
</head>
<body>
  <div class="et_pb_section et_pb_section_0">
    <div class="et_pb_row">
      <div class="et_pb_column">
        <form id="gform_5" class="gform">Contact form</form>
      </div>
    </div>
  </div>
</body>
</html>
```

Create `tests/fixtures/divi_gform/not_divi.html`:

```html
<!DOCTYPE html>
<html>
<head>
  <link rel="stylesheet" href="/wp-content/themes/astra/style.css">
</head>
<body>
  <main><p>No Divi markers here.</p></main>
</body>
</html>
```

- [ ] **Step 2: Write the failing test for `is_divi_site`**

Create `tests/divi_gform/test_detector.py`:

```python
"""Tests for Divi Gravity Forms HTML detector."""
from pathlib import Path

import pytest

from core.divi_gform.detector import is_divi_site

FIXTURES = Path(__file__).parent.parent / "fixtures" / "divi_gform"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class TestIsDiviSite:
    def test_detects_et_pb_section_class(self):
        html = _load("clean_divi_page.html")
        assert is_divi_site(html) is True

    def test_detects_divi_theme_path(self):
        html = '<html><link href="/wp-content/themes/Divi/style.css"></html>'
        assert is_divi_site(html) is True

    def test_detects_divi_child_theme_path(self):
        html = '<html><link href="/wp-content/themes/divi-child/style.css"></html>'
        assert is_divi_site(html) is True

    def test_returns_false_for_non_divi(self):
        html = _load("not_divi.html")
        assert is_divi_site(html) is False

    def test_is_case_insensitive_on_theme_path(self):
        html = '<html><link href="/WP-CONTENT/themes/DIVI/style.css"></html>'
        assert is_divi_site(html) is True
```

- [ ] **Step 3: Run the test and watch it fail**

Run: `pytest tests/divi_gform/test_detector.py -v`
Expected: FAIL with `ImportError: cannot import name 'is_divi_site'`.

- [ ] **Step 4: Implement `is_divi_site`**

Create `core/divi_gform/detector.py`:

```python
"""HTML detection primitives for the Divi Gravity Forms scanner.

Pure functions — no I/O, no network. Input is an HTML string.
"""
from __future__ import annotations

import re

_DIVI_MARKERS = re.compile(
    r"et_pb_section|/wp-content/themes/Divi/|/wp-content/themes/divi-child/",
    re.IGNORECASE,
)


def is_divi_site(html: str) -> bool:
    """Return True if the HTML contains any Divi theme marker."""
    return bool(_DIVI_MARKERS.search(html))
```

- [ ] **Step 5: Run the test and watch it pass**

Run: `pytest tests/divi_gform/test_detector.py -v`
Expected: 5 passed.

- [ ] **Step 6: Commit**

```bash
git add core/divi_gform/detector.py tests/divi_gform/test_detector.py tests/fixtures/divi_gform/
git commit -m "feat(divi-gform): add is_divi_site detector"
```

---

## Task 3: HTML detector — `find_duplicate_gforms` + `classify_container`

**Files:**
- Modify: `core/divi_gform/detector.py`
- Modify: `tests/divi_gform/test_detector.py`
- Create: `tests/fixtures/divi_gform/duplicate_gform_page.html`
- Create: `tests/fixtures/divi_gform/two_different_forms.html`

- [ ] **Step 1: Create duplicate-form fixture**

Create `tests/fixtures/divi_gform/duplicate_gform_page.html`:

```html
<!DOCTYPE html>
<html>
<body>
  <section class="et_pb_section et_pb_section_3 et-hide-on-mobile" id="desktop-contact">
    <div class="et_pb_row">
      <div class="et_pb_column">
        <form id="gform_7" class="gform">
          <input type="text" name="name">
        </form>
      </div>
    </div>
  </section>
  <section class="et_pb_section et_pb_section_4 et-hide-on-desktop" id="mobile-contact">
    <div class="et_pb_row">
      <div class="et_pb_column">
        <form id="gform_7" class="gform">
          <input type="text" name="name">
        </form>
      </div>
    </div>
  </section>
</body>
</html>
```

Create `tests/fixtures/divi_gform/two_different_forms.html`:

```html
<!DOCTYPE html>
<html>
<body>
  <div class="et_pb_section">
    <form id="gform_1" class="gform">Contact</form>
  </div>
  <div class="et_pb_section">
    <form id="gform_2" class="gform">Newsletter</form>
  </div>
</body>
</html>
```

- [ ] **Step 2: Write the failing tests for `find_duplicate_gforms`**

Append to `tests/divi_gform/test_detector.py`:

```python
from core.divi_gform.detector import find_duplicate_gforms


class TestFindDuplicateGforms:
    def test_flags_two_copies_of_same_gform_id(self):
        html = _load("duplicate_gform_page.html")
        findings = find_duplicate_gforms(html)
        assert len(findings) == 1
        assert findings[0].form_id == "gform_7"
        assert findings[0].occurrences == 2

    def test_ignores_different_form_ids(self):
        html = _load("two_different_forms.html")
        findings = find_duplicate_gforms(html)
        assert findings == []

    def test_ignores_single_form(self):
        html = _load("clean_divi_page.html")
        findings = find_duplicate_gforms(html)
        assert findings == []

    def test_returns_parent_container_class_lists(self):
        html = _load("duplicate_gform_page.html")
        findings = find_duplicate_gforms(html)
        assert len(findings) == 1
        f = findings[0]
        # One container is mobile (et-hide-on-desktop), the other desktop
        assert "et-hide-on-desktop" in f.mobile_container
        assert "et-hide-on-mobile" in f.desktop_container
        assert f.notes == ""

    def test_marks_ambiguous_when_no_visibility_classes(self):
        html = """
        <html><body>
          <div class="et_pb_section et_pb_section_1">
            <form id="gform_9"></form>
          </div>
          <div class="et_pb_section et_pb_section_2">
            <form id="gform_9"></form>
          </div>
        </body></html>
        """
        findings = find_duplicate_gforms(html)
        assert len(findings) == 1
        assert findings[0].notes == "ambiguous_visibility"
```

- [ ] **Step 3: Run the tests and watch them fail**

Run: `pytest tests/divi_gform/test_detector.py -v`
Expected: FAIL with `ImportError: cannot import name 'find_duplicate_gforms'`.

- [ ] **Step 4: Implement `find_duplicate_gforms`**

Append to `core/divi_gform/detector.py`:

```python
from collections import defaultdict

from bs4 import BeautifulSoup, Tag

from core.divi_gform.models import PageFinding

_FORM_ID_RE = re.compile(r"^gform_(\d+)$")
_MOBILE_HINTS = ("et-hide-on-desktop", "et_pb_mobile_menu", "mobile-only", "show-mobile")
_DESKTOP_HINTS = ("et-hide-on-mobile", "desktop-only", "show-desktop")
_DIVI_CONTAINERS = ("et_pb_section", "et_pb_row", "et_pb_column")


def _nearest_divi_container(tag: Tag) -> Tag | None:
    for ancestor in tag.parents:
        if not isinstance(ancestor, Tag):
            continue
        classes = ancestor.get("class") or []
        if any(c in _DIVI_CONTAINERS for c in classes):
            return ancestor
    return None


def _container_classes(tag: Tag | None) -> str:
    if tag is None:
        return ""
    classes = tag.get("class") or []
    return "." + ".".join(classes) if classes else tag.name


def classify_container(container_classes: str) -> str:
    """Return 'mobile', 'desktop', or 'unknown' based on visibility hints."""
    lowered = container_classes.lower()
    if any(hint in lowered for hint in _MOBILE_HINTS):
        return "mobile"
    if any(hint in lowered for hint in _DESKTOP_HINTS):
        return "desktop"
    return "unknown"


def find_duplicate_gforms(html: str) -> list[PageFinding]:
    """Return one PageFinding per form ID that appears 2+ times on the page."""
    soup = BeautifulSoup(html, "lxml")
    by_id: dict[str, list[Tag]] = defaultdict(list)
    for form in soup.find_all("form"):
        fid = form.get("id") or ""
        if _FORM_ID_RE.match(fid):
            by_id[fid].append(form)

    findings: list[PageFinding] = []
    for fid, forms in by_id.items():
        if len(forms) < 2:
            continue
        containers = [_container_classes(_nearest_divi_container(f)) for f in forms]
        classified = [(c, classify_container(c)) for c in containers]
        desktop = next((c for c, kind in classified if kind == "desktop"), "")
        mobile = next((c for c, kind in classified if kind == "mobile"), "")
        notes = ""
        if not desktop and not mobile:
            # No visibility hints — record raw classes, mark ambiguous
            desktop, mobile = containers[0], containers[1]
            notes = "ambiguous_visibility"
        elif not desktop:
            desktop = next((c for c in containers if c != mobile), "")
        elif not mobile:
            mobile = next((c for c in containers if c != desktop), "")
        findings.append(PageFinding(
            url="",  # filled in by scanner
            form_id=fid,
            occurrences=len(forms),
            desktop_container=desktop,
            mobile_container=mobile,
            notes=notes,
        ))
    return findings
```

- [ ] **Step 5: Run the tests and watch them pass**

Run: `pytest tests/divi_gform/test_detector.py -v`
Expected: 10 passed (5 from Task 2 + 5 from this task).

- [ ] **Step 6: Commit**

```bash
git add core/divi_gform/detector.py tests/divi_gform/test_detector.py tests/fixtures/divi_gform/
git commit -m "feat(divi-gform): detect duplicate gform IDs + classify Divi containers"
```

---

## Task 4: Sitemap parser + URL filter

**Files:**
- Create: `core/divi_gform/sitemap.py`
- Create: `tests/divi_gform/test_sitemap.py`
- Create: `tests/fixtures/divi_gform/sitemap.xml`

- [ ] **Step 1: Create sitemap fixture**

Create `tests/fixtures/divi_gform/sitemap.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.com/</loc></url>
  <url><loc>https://example.com/about/</loc></url>
  <url><loc>https://example.com/contact/</loc></url>
  <url><loc>https://example.com/contact-us/</loc></url>
  <url><loc>https://example.com/procedures/breast-augmentation-consultation/</loc></url>
  <url><loc>https://example.com/book-now/</loc></url>
  <url><loc>https://example.com/schedule-appointment/</loc></url>
  <url><loc>https://example.com/gallery/</loc></url>
  <url><loc>https://example.com/blog/post-1/</loc></url>
</urlset>
```

- [ ] **Step 2: Write the failing tests**

Create `tests/divi_gform/test_sitemap.py`:

```python
"""Tests for sitemap parsing and URL filtering."""
from pathlib import Path

import pytest

from core.divi_gform.sitemap import parse_sitemap_urls, filter_contact_urls, select_urls_to_scan

FIXTURES = Path(__file__).parent.parent / "fixtures" / "divi_gform"


class TestParseSitemapUrls:
    def test_extracts_loc_values(self):
        xml = (FIXTURES / "sitemap.xml").read_text()
        urls = parse_sitemap_urls(xml)
        assert "https://example.com/contact/" in urls
        assert len(urls) == 9

    def test_returns_empty_on_invalid_xml(self):
        assert parse_sitemap_urls("<not xml") == []

    def test_returns_empty_on_empty_string(self):
        assert parse_sitemap_urls("") == []


class TestFilterContactUrls:
    def test_keeps_contact_variants(self):
        urls = [
            "https://example.com/contact/",
            "https://example.com/contact-us/",
            "https://example.com/about/",
            "https://example.com/book-now/",
            "https://example.com/schedule-appointment/",
            "https://example.com/procedures/breast-augmentation-consultation/",
            "https://example.com/gallery/",
        ]
        result = filter_contact_urls(urls)
        assert "https://example.com/contact/" in result
        assert "https://example.com/contact-us/" in result
        assert "https://example.com/book-now/" in result
        assert "https://example.com/schedule-appointment/" in result
        assert "https://example.com/procedures/breast-augmentation-consultation/" in result
        assert "https://example.com/about/" not in result
        assert "https://example.com/gallery/" not in result

    def test_is_case_insensitive(self):
        result = filter_contact_urls(["https://example.com/CONTACT/"])
        assert result == ["https://example.com/CONTACT/"]


class TestSelectUrlsToScan:
    def test_always_includes_homepage(self):
        urls = select_urls_to_scan("https://example.com", sitemap_urls=[], cap=10)
        assert urls == ["https://example.com/"]

    def test_combines_homepage_and_filtered_contact_urls(self):
        sitemap = [
            "https://example.com/contact/",
            "https://example.com/about/",
            "https://example.com/book/",
        ]
        urls = select_urls_to_scan("https://example.com", sitemap_urls=sitemap, cap=10)
        assert urls[0] == "https://example.com/"
        assert "https://example.com/contact/" in urls
        assert "https://example.com/book/" in urls
        assert "https://example.com/about/" not in urls

    def test_dedupes_homepage_if_present_in_sitemap(self):
        urls = select_urls_to_scan(
            "https://example.com",
            sitemap_urls=["https://example.com/", "https://example.com/contact/"],
            cap=10,
        )
        assert urls.count("https://example.com/") == 1

    def test_caps_at_n(self):
        many = [f"https://example.com/contact-{i}/" for i in range(20)]
        urls = select_urls_to_scan("https://example.com", sitemap_urls=many, cap=10)
        assert len(urls) == 10
        assert urls[0] == "https://example.com/"
```

- [ ] **Step 3: Run the tests and watch them fail**

Run: `pytest tests/divi_gform/test_sitemap.py -v`
Expected: FAIL with `ImportError: cannot import name 'parse_sitemap_urls'`.

- [ ] **Step 4: Implement the sitemap module**

Create `core/divi_gform/sitemap.py`:

```python
"""Sitemap parsing and URL filtering. Pure functions."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

_CONTACT_RE = re.compile(
    r"/(contact|consultation|book|appointment|schedule)",
    re.IGNORECASE,
)
_SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def parse_sitemap_urls(xml: str) -> list[str]:
    """Extract all <loc> values from a sitemap XML string. Empty on parse failure."""
    if not xml.strip():
        return []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    locs = []
    for loc in root.iter(f"{_SITEMAP_NS}loc"):
        if loc.text:
            locs.append(loc.text.strip())
    # Also handle sitemaps without the default namespace
    if not locs:
        for loc in root.iter("loc"):
            if loc.text:
                locs.append(loc.text.strip())
    return locs


def filter_contact_urls(urls: list[str]) -> list[str]:
    """Keep URLs whose path matches contact/consultation/book/appointment/schedule."""
    return [u for u in urls if _CONTACT_RE.search(u)]


def select_urls_to_scan(
    homepage: str, sitemap_urls: list[str], cap: int = 10
) -> list[str]:
    """Return deduped list: homepage first, then contact-like URLs, capped at N."""
    homepage = homepage.rstrip("/") + "/"
    contact = filter_contact_urls(sitemap_urls)
    seen: set[str] = set()
    ordered: list[str] = []
    for u in [homepage, *contact]:
        if u not in seen:
            seen.add(u)
            ordered.append(u)
        if len(ordered) >= cap:
            break
    return ordered
```

- [ ] **Step 5: Run the tests and watch them pass**

Run: `pytest tests/divi_gform/test_sitemap.py -v`
Expected: 10 passed.

- [ ] **Step 6: Commit**

```bash
git add core/divi_gform/sitemap.py tests/divi_gform/test_sitemap.py tests/fixtures/divi_gform/sitemap.xml
git commit -m "feat(divi-gform): add sitemap parser + contact URL filter"
```

---

## Task 5: Site list reader

**Files:**
- Create: `core/divi_gform/sites.py`
- Create: `tests/divi_gform/test_sites.py`

- [ ] **Step 1: Write the failing test**

Create `tests/divi_gform/test_sites.py`:

```python
"""Tests for reading the active-divi-sites CSV."""
from pathlib import Path

import pytest

from core.divi_gform.sites import read_active_divi_sites
from core.divi_gform.models import Site


def test_reads_domain_and_divi_filter(tmp_path: Path):
    csv_path = tmp_path / "sites.csv"
    csv_path.write_text(
        "Domain,Monday Status,Divi\n"
        "example.com,Active,Yes\n"
        "other.com,Active,No\n"
        "third.com,Active,Yes\n"
    )
    sites = read_active_divi_sites(csv_path)
    assert [s.domain for s in sites] == ["example.com", "third.com"]


def test_skips_rows_missing_domain(tmp_path: Path):
    csv_path = tmp_path / "sites.csv"
    csv_path.write_text(
        "Domain,Divi\n"
        ",Yes\n"
        "example.com,Yes\n"
    )
    sites = read_active_divi_sites(csv_path)
    assert [s.domain for s in sites] == ["example.com"]


def test_treats_missing_divi_column_as_include(tmp_path: Path):
    """If the CSV has no Divi column, include all rows — caller is responsible for filter."""
    csv_path = tmp_path / "sites.csv"
    csv_path.write_text(
        "Domain\n"
        "example.com\n"
        "other.com\n"
    )
    sites = read_active_divi_sites(csv_path)
    assert len(sites) == 2


def test_normalizes_domain(tmp_path: Path):
    csv_path = tmp_path / "sites.csv"
    csv_path.write_text(
        "Domain,Divi\n"
        "  HTTPS://Example.com/  ,Yes\n"
    )
    sites = read_active_divi_sites(csv_path)
    assert sites[0].domain == "example.com"
```

- [ ] **Step 2: Run the test and watch it fail**

Run: `pytest tests/divi_gform/test_sites.py -v`
Expected: FAIL with `ImportError: cannot import name 'read_active_divi_sites'`.

- [ ] **Step 3: Implement `read_active_divi_sites`**

Create `core/divi_gform/sites.py`:

```python
"""Read active Divi sites from a CSV snapshot."""
from __future__ import annotations

import csv
from pathlib import Path

from core.divi_gform.models import Site


def _normalize_domain(raw: str) -> str:
    d = raw.strip().lower()
    for prefix in ("https://", "http://"):
        if d.startswith(prefix):
            d = d[len(prefix):]
    return d.rstrip("/").strip()


def read_active_divi_sites(csv_path: Path) -> list[Site]:
    """Read the active-divi-sites CSV and return Divi-enabled sites.

    Expected columns: "Domain" (required), "Divi" (optional, values "Yes"/"No").
    If the Divi column is absent, all rows are included.
    """
    sites: list[Site] = []
    with Path(csv_path).open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        has_divi = reader.fieldnames is not None and "Divi" in reader.fieldnames
        for row in reader:
            domain = _normalize_domain(row.get("Domain", ""))
            if not domain:
                continue
            if has_divi and row.get("Divi", "").strip().lower() != "yes":
                continue
            account = row.get("Account Name") or row.get("Account") or ""
            sites.append(Site(domain=domain, account_name=account.strip()))
    return sites
```

- [ ] **Step 4: Run the test and watch it pass**

Run: `pytest tests/divi_gform/test_sites.py -v`
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add core/divi_gform/sites.py tests/divi_gform/test_sites.py
git commit -m "feat(divi-gform): read active-divi-sites CSV input"
```

---

## Task 6: Async HTTP fetcher

**Files:**
- Create: `core/divi_gform/fetcher.py`
- Create: `tests/divi_gform/test_fetcher.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/divi_gform/test_fetcher.py`:

```python
"""Tests for the async HTTP fetcher (respx-mocked)."""
import httpx
import pytest
import respx

from core.divi_gform.fetcher import Fetcher, FetchResult


@pytest.mark.asyncio
async def test_fetch_returns_body_on_200():
    async with Fetcher() as fetcher:
        with respx.mock(assert_all_called=True) as mock:
            mock.get("https://example.com/").mock(
                return_value=httpx.Response(200, text="hello")
            )
            result = await fetcher.get("https://example.com/")
    assert result.ok is True
    assert result.status == 200
    assert result.text == "hello"
    assert result.error == ""


@pytest.mark.asyncio
async def test_fetch_reports_error_on_4xx():
    async with Fetcher() as fetcher:
        with respx.mock() as mock:
            mock.get("https://example.com/").mock(
                return_value=httpx.Response(403, text="")
            )
            result = await fetcher.get("https://example.com/")
    assert result.ok is False
    assert result.status == 403
    assert "403" in result.error


@pytest.mark.asyncio
async def test_fetch_retries_on_5xx_then_succeeds():
    async with Fetcher(max_retries=3, backoff_base=0.0) as fetcher:
        with respx.mock() as mock:
            route = mock.get("https://example.com/")
            route.side_effect = [
                httpx.Response(502),
                httpx.Response(503),
                httpx.Response(200, text="ok"),
            ]
            result = await fetcher.get("https://example.com/")
    assert result.ok is True
    assert result.status == 200
    assert result.text == "ok"


@pytest.mark.asyncio
async def test_fetch_reports_error_after_max_retries():
    async with Fetcher(max_retries=2, backoff_base=0.0) as fetcher:
        with respx.mock() as mock:
            mock.get("https://example.com/").mock(
                return_value=httpx.Response(502)
            )
            result = await fetcher.get("https://example.com/")
    assert result.ok is False
    assert result.status == 502


@pytest.mark.asyncio
async def test_fetch_sends_expected_user_agent():
    async with Fetcher() as fetcher:
        with respx.mock() as mock:
            route = mock.get("https://example.com/").mock(
                return_value=httpx.Response(200, text="")
            )
            await fetcher.get("https://example.com/")
    ua = route.calls.last.request.headers.get("user-agent", "")
    assert "Fleet-Ops-Scanner" in ua
```

- [ ] **Step 2: Run the tests and watch them fail**

Run: `pytest tests/divi_gform/test_fetcher.py -v`
Expected: FAIL with `ImportError: cannot import name 'Fetcher'`.

- [ ] **Step 3: Implement `Fetcher`**

Create `core/divi_gform/fetcher.py`:

```python
"""Async HTTP fetcher with retries and a consistent User-Agent."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

import httpx

USER_AGENT = "Fleet-Ops-Scanner/1.0 (+devops@example.com)"
DEFAULT_TIMEOUT_SECONDS = 15.0


@dataclass
class FetchResult:
    url: str
    status: int
    text: str
    ok: bool
    error: str = ""


class Fetcher:
    """Async HTTP GET with retry/backoff and standard headers.

    Usage:
        async with Fetcher() as f:
            result = await f.get(url)
    """

    def __init__(
        self,
        *,
        max_retries: int = 3,
        backoff_base: float = 1.0,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._max_retries = max_retries
        self._backoff_base = backoff_base
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "Fetcher":
        self._client = httpx.AsyncClient(
            timeout=self._timeout,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def get(self, url: str) -> FetchResult:
        assert self._client is not None, "Fetcher must be used as async context manager"
        last_status = 0
        last_error = ""
        for attempt in range(self._max_retries):
            try:
                resp = await self._client.get(url)
            except httpx.HTTPError as e:
                last_error = f"{type(e).__name__}: {e}"
                last_status = 0
            else:
                last_status = resp.status_code
                if 200 <= resp.status_code < 400:
                    return FetchResult(
                        url=url, status=resp.status_code, text=resp.text, ok=True
                    )
                if resp.status_code < 500:
                    # Don't retry 4xx
                    return FetchResult(
                        url=url,
                        status=resp.status_code,
                        text="",
                        ok=False,
                        error=f"HTTP {resp.status_code}",
                    )
                last_error = f"HTTP {resp.status_code}"
            # 5xx or network error: backoff and retry
            if attempt < self._max_retries - 1 and self._backoff_base > 0:
                await asyncio.sleep(self._backoff_base * (2**attempt))
        return FetchResult(
            url=url,
            status=last_status,
            text="",
            ok=False,
            error=last_error or "fetch failed",
        )
```

- [ ] **Step 4: Run the tests and watch them pass**

Run: `pytest tests/divi_gform/test_fetcher.py -v`
Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add core/divi_gform/fetcher.py tests/divi_gform/test_fetcher.py
git commit -m "feat(divi-gform): async HTTP fetcher with retry/backoff"
```

---

## Task 7: Per-site scanner orchestration

**Files:**
- Create: `core/divi_gform/scanner.py`
- Create: `tests/divi_gform/test_scanner.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/divi_gform/test_scanner.py`:

```python
"""End-to-end scanner tests with respx-mocked HTTP."""
from pathlib import Path

import httpx
import pytest
import respx

from core.divi_gform.fetcher import Fetcher
from core.divi_gform.models import Site
from core.divi_gform.scanner import scan_site

FIXTURES = Path(__file__).parent.parent / "fixtures" / "divi_gform"


def _fx(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_scan_site_not_divi_returns_not_divi_status():
    async with Fetcher(backoff_base=0.0) as fetcher:
        with respx.mock() as mock:
            mock.get("https://example.com/").mock(
                return_value=httpx.Response(200, text=_fx("not_divi.html"))
            )
            result = await scan_site(Site(domain="example.com"), fetcher)
    assert result.status == "not_divi"
    assert result.findings == []


@pytest.mark.asyncio
async def test_scan_site_clean_divi_returns_clean_status():
    async with Fetcher(backoff_base=0.0) as fetcher:
        with respx.mock() as mock:
            mock.get("https://example.com/").mock(
                return_value=httpx.Response(200, text=_fx("clean_divi_page.html"))
            )
            mock.get("https://example.com/sitemap.xml").mock(
                return_value=httpx.Response(404)
            )
            mock.get("https://example.com/sitemap_index.xml").mock(
                return_value=httpx.Response(404)
            )
            result = await scan_site(Site(domain="example.com"), fetcher)
    assert result.status in ("clean", "no_sitemap")
    assert result.findings == []


@pytest.mark.asyncio
async def test_scan_site_finds_duplicate_forms_on_homepage():
    async with Fetcher(backoff_base=0.0) as fetcher:
        with respx.mock() as mock:
            mock.get("https://example.com/").mock(
                return_value=httpx.Response(200, text=_fx("duplicate_gform_page.html"))
            )
            mock.get("https://example.com/sitemap.xml").mock(
                return_value=httpx.Response(404)
            )
            mock.get("https://example.com/sitemap_index.xml").mock(
                return_value=httpx.Response(404)
            )
            result = await scan_site(Site(domain="example.com"), fetcher)
    assert result.status == "affected"
    assert len(result.findings) == 1
    assert result.findings[0].form_id == "gform_7"
    assert result.findings[0].url == "https://example.com/"


@pytest.mark.asyncio
async def test_scan_site_fetches_contact_urls_from_sitemap():
    async with Fetcher(backoff_base=0.0) as fetcher:
        with respx.mock() as mock:
            mock.get("https://example.com/").mock(
                return_value=httpx.Response(200, text=_fx("clean_divi_page.html"))
            )
            mock.get("https://example.com/sitemap.xml").mock(
                return_value=httpx.Response(200, text=_fx("sitemap.xml"))
            )
            mock.get("https://example.com/contact/").mock(
                return_value=httpx.Response(200, text=_fx("duplicate_gform_page.html"))
            )
            # Other sitemap URLs also mocked to avoid live calls
            for path in (
                "/contact-us/", "/book-now/", "/schedule-appointment/",
                "/procedures/breast-augmentation-consultation/",
            ):
                mock.get(f"https://example.com{path}").mock(
                    return_value=httpx.Response(200, text=_fx("clean_divi_page.html"))
                )
            result = await scan_site(Site(domain="example.com"), fetcher)
    assert result.status == "affected"
    affected_urls = [f.url for f in result.findings]
    assert "https://example.com/contact/" in affected_urls


@pytest.mark.asyncio
async def test_scan_site_fetch_failure_returns_fetch_failed():
    async with Fetcher(max_retries=1, backoff_base=0.0) as fetcher:
        with respx.mock() as mock:
            mock.get("https://example.com/").mock(
                return_value=httpx.Response(500)
            )
            result = await scan_site(Site(domain="example.com"), fetcher)
    assert result.status == "fetch_failed"
```

- [ ] **Step 2: Run the tests and watch them fail**

Run: `pytest tests/divi_gform/test_scanner.py -v`
Expected: FAIL with `ImportError: cannot import name 'scan_site'`.

- [ ] **Step 3: Implement `scan_site`**

Create `core/divi_gform/scanner.py`:

```python
"""Per-site scan orchestration: fetch → detect Divi → select URLs → scan each."""
from __future__ import annotations

import asyncio
import random

from core.divi_gform.detector import find_duplicate_gforms, is_divi_site
from core.divi_gform.fetcher import Fetcher
from core.divi_gform.models import PageFinding, Site, SiteResult
from core.divi_gform.sitemap import parse_sitemap_urls, select_urls_to_scan

MAX_URLS_PER_SITE = 10
PAGE_CONCURRENCY = 3
JITTER_SECONDS = 0.1  # politeness delay before each per-site page fetch


def _https(domain: str) -> str:
    return f"https://{domain}"


async def _fetch_sitemap_urls(fetcher: Fetcher, base: str) -> list[str]:
    for path in ("/sitemap.xml", "/sitemap_index.xml"):
        result = await fetcher.get(f"{base}{path}")
        if result.ok and result.text.strip():
            urls = parse_sitemap_urls(result.text)
            if urls:
                return urls
    return []


async def _scan_url(fetcher: Fetcher, url: str) -> list[PageFinding]:
    result = await fetcher.get(url)
    if not result.ok:
        return []
    findings = find_duplicate_gforms(result.text)
    for f in findings:
        f.url = url
    return findings


async def scan_site(site: Site, fetcher: Fetcher) -> SiteResult:
    """Scan one site and return a SiteResult with its status and any findings."""
    base = _https(site.domain)

    # Homepage fetch + Divi check
    homepage = await fetcher.get(f"{base}/")
    if not homepage.ok:
        return SiteResult(
            domain=site.domain,
            status="fetch_failed",
            notes=homepage.error,
        )
    if not is_divi_site(homepage.text):
        return SiteResult(domain=site.domain, status="not_divi")

    # Sitemap
    sitemap_urls = await _fetch_sitemap_urls(fetcher, base)
    sitemap_missing = not sitemap_urls

    urls = select_urls_to_scan(base, sitemap_urls, cap=MAX_URLS_PER_SITE)

    # Scan each URL (homepage already fetched — reuse)
    homepage_findings = find_duplicate_gforms(homepage.text)
    for f in homepage_findings:
        f.url = f"{base}/"
    all_findings: list[PageFinding] = list(homepage_findings)

    remaining = [u for u in urls if u != f"{base}/"]
    sem = asyncio.Semaphore(PAGE_CONCURRENCY)

    async def _bounded(u: str) -> list[PageFinding]:
        async with sem:
            await asyncio.sleep(random.uniform(0, JITTER_SECONDS))
            return await _scan_url(fetcher, u)

    results = await asyncio.gather(*(_bounded(u) for u in remaining))
    for page_findings in results:
        all_findings.extend(page_findings)

    if all_findings:
        return SiteResult(domain=site.domain, status="affected", findings=all_findings)
    if sitemap_missing:
        return SiteResult(domain=site.domain, status="no_sitemap")
    return SiteResult(domain=site.domain, status="clean")
```

- [ ] **Step 4: Run the tests and watch them pass**

Run: `pytest tests/divi_gform/test_scanner.py -v`
Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add core/divi_gform/scanner.py tests/divi_gform/test_scanner.py
git commit -m "feat(divi-gform): per-site scanner orchestration"
```

---

## Task 8: Report writer

**Files:**
- Create: `core/divi_gform/report.py`
- Create: `tests/divi_gform/test_report.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/divi_gform/test_report.py`:

```python
"""Tests for CSV report writing."""
import csv
from pathlib import Path

from core.divi_gform.models import PageFinding, SiteResult
from core.divi_gform.report import write_report


def test_writes_header_and_all_sites(tmp_path: Path):
    out = tmp_path / "report.csv"
    results = [
        SiteResult(domain="clean.com", status="clean"),
        SiteResult(domain="skip.com", status="not_divi"),
        SiteResult(
            domain="bad.com",
            status="affected",
            findings=[
                PageFinding(
                    url="https://bad.com/contact/",
                    form_id="gform_5",
                    occurrences=2,
                    desktop_container=".et_pb_section.et-hide-on-mobile",
                    mobile_container=".et_pb_section.et-hide-on-desktop",
                )
            ],
        ),
    ]
    write_report(results, out)

    with out.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    assert rows[0]["domain"] == "clean.com"
    assert rows[0]["scan_status"] == "clean"
    assert rows[0]["form_id"] == ""
    assert rows[1]["domain"] == "skip.com"
    assert rows[1]["scan_status"] == "not_divi"
    assert rows[2]["domain"] == "bad.com"
    assert rows[2]["scan_status"] == "affected"
    assert rows[2]["form_id"] == "gform_5"
    assert rows[2]["occurrences"] == "2"
    assert ".et-hide-on-desktop" in rows[2]["mobile_container"]


def test_affected_site_with_multiple_pages_writes_multiple_rows(tmp_path: Path):
    out = tmp_path / "report.csv"
    results = [
        SiteResult(
            domain="multi.com",
            status="affected",
            findings=[
                PageFinding(url="https://multi.com/", form_id="gform_1",
                            occurrences=2, desktop_container="a", mobile_container="b"),
                PageFinding(url="https://multi.com/contact/", form_id="gform_1",
                            occurrences=2, desktop_container="a", mobile_container="b"),
            ],
        ),
    ]
    write_report(results, out)
    with out.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert rows[0]["url"].endswith("/")
    assert rows[1]["url"].endswith("/contact/")


def test_writes_expected_header(tmp_path: Path):
    out = tmp_path / "report.csv"
    write_report([SiteResult(domain="x.com", status="clean")], out)
    header = out.read_text(encoding="utf-8").splitlines()[0]
    assert header == (
        "domain,url,form_id,occurrences,desktop_container,"
        "mobile_container,scan_status,notes"
    )
```

- [ ] **Step 2: Run the tests and watch them fail**

Run: `pytest tests/divi_gform/test_report.py -v`
Expected: FAIL with `ImportError: cannot import name 'write_report'`.

- [ ] **Step 3: Implement `write_report`**

Create `core/divi_gform/report.py`:

```python
"""CSV report writer for scanner results."""
from __future__ import annotations

import csv
from pathlib import Path

from core.divi_gform.models import SiteResult

COLUMNS = [
    "domain",
    "url",
    "form_id",
    "occurrences",
    "desktop_container",
    "mobile_container",
    "scan_status",
    "notes",
]


def write_report(results: list[SiteResult], csv_path: Path) -> None:
    """Write one row per finding (affected sites) or one summary row per site."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with Path(csv_path).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        for result in results:
            if result.status == "affected" and result.findings:
                for finding in result.findings:
                    writer.writerow({
                        "domain": result.domain,
                        "url": finding.url,
                        "form_id": finding.form_id,
                        "occurrences": finding.occurrences,
                        "desktop_container": finding.desktop_container,
                        "mobile_container": finding.mobile_container,
                        "scan_status": result.status,
                        "notes": finding.notes or result.notes,
                    })
            else:
                writer.writerow({
                    "domain": result.domain,
                    "url": "",
                    "form_id": "",
                    "occurrences": "",
                    "desktop_container": "",
                    "mobile_container": "",
                    "scan_status": result.status,
                    "notes": result.notes,
                })
```

- [ ] **Step 4: Run the tests and watch them pass**

Run: `pytest tests/divi_gform/test_report.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add core/divi_gform/report.py tests/divi_gform/test_report.py
git commit -m "feat(divi-gform): CSV report writer"
```

---

## Task 9: CLI entry script

**Files:**
- Create: `scripts/scan_divi_duplicate_gforms.py`

- [ ] **Step 1: Write the CLI entry script**

Create `scripts/scan_divi_duplicate_gforms.py`:

```python
#!/usr/bin/env python3
"""Scan active Divi sites for pages with duplicate Gravity Forms.

Usage:
    python scripts/scan_divi_duplicate_gforms.py \\
        --input data/reports/active-divi-sites-2026-04-09.csv \\
        --output data/reports/divi-duplicate-gforms-2026-04-13.csv

    # Quick dry-run against one or more specific domains:
    python scripts/scan_divi_duplicate_gforms.py --sites example.com,other.com
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.divi_gform.fetcher import Fetcher
from core.divi_gform.models import Site, SiteResult
from core.divi_gform.report import write_report
from core.divi_gform.scanner import scan_site
from core.divi_gform.sites import read_active_divi_sites

SITE_CONCURRENCY = 10


def _default_input() -> Path:
    reports = Path("data/reports")
    candidates = sorted(reports.glob("active-divi-sites-*.csv"), reverse=True)
    if not candidates:
        sys.exit("No active-divi-sites-*.csv found. Use --input to specify one.")
    return candidates[0]


def _default_output() -> Path:
    return Path(f"data/reports/divi-duplicate-gforms-{date.today().isoformat()}.csv")


def _parse_sites(raw: str) -> list[Site]:
    return [Site(domain=d.strip().lower()) for d in raw.split(",") if d.strip()]


async def _run(sites: list[Site], output: Path, verbose: bool) -> None:
    sem = asyncio.Semaphore(SITE_CONCURRENCY)
    results: list[SiteResult] = []

    async with Fetcher() as fetcher:
        async def _bounded(site: Site) -> SiteResult:
            async with sem:
                try:
                    r = await scan_site(site, fetcher)
                except Exception as e:  # defensive — never let one site kill the run
                    r = SiteResult(
                        domain=site.domain,
                        status="fetch_failed",
                        notes=f"{type(e).__name__}: {e}",
                    )
                if verbose:
                    print(
                        f"[{r.status:>14}] {site.domain} "
                        f"({len(r.findings)} finding(s))",
                        file=sys.stderr,
                    )
                return r

        tasks = [_bounded(s) for s in sites]
        for coro in asyncio.as_completed(tasks):
            results.append(await coro)

    results.sort(key=lambda r: r.domain)
    write_report(results, output)

    affected = sum(1 for r in results if r.status == "affected")
    print(
        f"Scanned {len(results)} sites. Affected: {affected}. "
        f"Report: {output}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="CSV of active Divi sites (default: latest data/reports/active-divi-sites-*.csv).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="CSV report output path (default: data/reports/divi-duplicate-gforms-<today>.csv).",
    )
    parser.add_argument(
        "--sites",
        type=str,
        default="",
        help="Comma-separated domain list (bypasses --input). For dry-runs.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Log per-site outcome to stderr as the scan progresses.",
    )
    args = parser.parse_args()

    if args.sites:
        sites = _parse_sites(args.sites)
    else:
        input_path = args.input or _default_input()
        sites = read_active_divi_sites(input_path)

    if not sites:
        sys.exit("No sites to scan.")

    output = args.output or _default_output()
    asyncio.run(_run(sites, output, args.verbose))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify CLI help runs without error**

Run: `python scripts/scan_divi_duplicate_gforms.py --help`
Expected: argparse help text prints, exit code 0.

- [ ] **Step 3: Run the full test suite**

Run: `pytest tests/divi_gform/ -v`
Expected: all tests pass (detector 10 + sitemap 10 + sites 4 + fetcher 5 + scanner 5 + report 3 = 37).

- [ ] **Step 4: Commit**

```bash
git add scripts/scan_divi_duplicate_gforms.py
git commit -m "feat(divi-gform): CLI entry for duplicate Gravity Forms scanner"
```

---

## Task 10: Dry-run validation on real sites

**Files:** (no code changes; verification only)

- [ ] **Step 1: Identify one known-affected and one known-clean site**

Pick two domains from `data/reports/active-divi-sites-2026-04-09.csv`:
- Site A: any Divi site — we'll see whether it has duplicate forms
- Site B: a site you believe is clean

Example:

```bash
python scripts/scan_divi_duplicate_gforms.py \
    --sites site-a.com,site-b.com \
    --output data/reports/divi-duplicate-gforms-dryrun.csv \
    --verbose
```

Expected: script completes in under 30 seconds, writes CSV, stderr shows per-site outcomes.

- [ ] **Step 2: Inspect the dry-run CSV**

Open `data/reports/divi-duplicate-gforms-dryrun.csv`. Confirm:
- Header matches the expected schema (8 columns).
- Each scanned site produces at least one row.
- Affected rows include `form_id`, `desktop_container`, `mobile_container`.

- [ ] **Step 3: Browser spot-check**

For any row with `scan_status=affected`, open the URL, view-source, and confirm the page actually contains two `<form id="gform_N">` with matching IDs. This validates the detector against real production HTML.

- [ ] **Step 4: Run full portfolio scan**

Once the dry-run validates, run against the full input CSV:

```bash
python scripts/scan_divi_duplicate_gforms.py --verbose
```

Expected: completes in under 15 minutes, final line prints "Scanned N sites. Affected: M. Report: ...".

- [ ] **Step 5: Commit final report to data/reports (if desired)**

The report CSV goes into `data/reports/` which appears in `.gitignore`-adjacent conventions. If the user wants the report under version control, commit it explicitly:

```bash
git add data/reports/divi-duplicate-gforms-<date>.csv
git commit -m "data: divi duplicate gform portfolio scan <date>"
```

Otherwise skip — the CSV is ephemeral output.

---

## Summary of what this plan produces

- New package: `core/divi_gform/` (7 modules, ~350 LOC)
- New entry script: `scripts/scan_divi_duplicate_gforms.py` (~90 LOC)
- Test suite: 37 unit + scanner tests, all respx-mocked (no live network in tests)
- CSV report schema matching the spec exactly
- Defense-in-depth Divi re-verification during scan, even though input CSV is pre-filtered

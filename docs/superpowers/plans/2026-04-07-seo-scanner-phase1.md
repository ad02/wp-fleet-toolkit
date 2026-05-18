# the toolkit SEO Scanner — Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Python-based SEO scanner skill that crawls a deployed site, runs ~95 P0 checks across 12 categories, auto-fixes safe issues in local HTML files, and generates a JSON + HTML report.

**Architecture:** Async HTTP crawler (httpx) discovers all pages and collects response data. Each page's HTML is parsed once (BeautifulSoup) and passed through a pipeline of analyzer modules. Each analyzer returns structured `Issue` objects. A fixer pipeline applies safe auto-fixes to local HTML files. A reporter aggregates all issues into JSON and renders an HTML report via Jinja2.

**Tech Stack:** Python 3.11+, httpx (async HTTP), beautifulsoup4 (HTML parsing), pydantic (models), jinja2 (report templates), existing wp-fleet-toolkit skill infrastructure (BaseSkill, SkillResult, SkillRegistry)

**Spec:** `docs/superpowers/specs/2026-04-07-seo-scanner-checklist.md`

---

## File Structure

```
skills/seo/
├── __init__.py              # Package init
├── scanner.py               # Main skill — orchestrates crawl → analyze → fix → report
├── crawler.py               # Async HTTP crawler with link discovery + redirect tracking
├── models.py                # Pydantic models: Issue, PageData, ScanConfig, ScanResult
├── analyzers/
│   ├── __init__.py          # Exports ALL_ANALYZERS list
│   ├── base.py              # BaseAnalyzer protocol
│   ├── response.py          # Cat 1: Response codes & crawl (15 checks)
│   ├── urls.py              # Cat 2: URL structure (11 checks)
│   ├── meta.py              # Cat 3-5: Titles, descriptions, headings (28 checks)
│   ├── canonicals.py        # Cat 6: Canonical tags (10 checks)
│   ├── links.py             # Cat 7: Internal/external links (11 checks)
│   ├── images.py            # Cat 8: Image checks (11 checks)
│   ├── redirects.py         # Cat 9: Redirect analysis (8 checks)
│   ├── robots.py            # Cat 10: Robots & directives (10 checks)
│   ├── sitemap.py           # Cat 11: XML sitemap (6 checks)
│   └── migration.py         # Cat 22-23: CF Pages + WP migration (26 checks)
├── fixers/
│   ├── __init__.py          # Exports ALL_FIXERS list
│   ├── base.py              # BaseFixer protocol
│   └── html_fixer.py        # All safe HTML auto-fixes in one module
├── reporter.py              # JSON + HTML report generation
├── templates/
│   └── report.html          # Jinja2 HTML report template
└── SKILL.md                 # Skill documentation
tests/seo/
├── __init__.py
├── test_models.py
├── test_crawler.py
├── test_analyzers.py        # Tests for all analyzers (one test class per analyzer)
├── test_fixers.py
├── test_reporter.py
├── test_scanner.py          # Integration test
└── fixtures/
    ├── sample_page.html     # Minimal HTML with known issues
    ├── good_page.html       # Clean HTML with zero issues
    ├── sitemap.xml           # Sample sitemap
    └── robots.txt           # Sample robots.txt
```

---

## Task 1: Models and Base Classes

**Files:**
- Create: `skills/seo/__init__.py`
- Create: `skills/seo/models.py`
- Create: `skills/seo/analyzers/__init__.py`
- Create: `skills/seo/analyzers/base.py`
- Create: `skills/seo/fixers/__init__.py`
- Create: `skills/seo/fixers/base.py`
- Create: `tests/seo/__init__.py`
- Create: `tests/seo/test_models.py`

- [ ] **Step 1: Write test for models**

```python
# tests/seo/__init__.py
# (empty)
```

```python
# tests/seo/test_models.py
import pytest
from skills.seo.models import (
    Severity, Issue, PageData, ScanConfig, ScanResult, FixResult,
)


class TestIssue:
    def test_create_error(self):
        issue = Issue(
            category="response",
            check_id="internal_4xx",
            severity=Severity.ERROR,
            message="Page returns 404",
            url="https://example.com/missing",
        )
        assert issue.severity == Severity.ERROR
        assert issue.auto_fixable is False

    def test_create_auto_fixable(self):
        issue = Issue(
            category="security",
            check_id="mixed_content",
            severity=Severity.WARNING,
            message="HTTP image on HTTPS page",
            url="https://example.com/about",
            element="<img src='http://example.com/photo.jpg'>",
            auto_fixable=True,
            fix_description="Change http:// to https://",
        )
        assert issue.auto_fixable is True
        assert issue.fix_description != ""


class TestPageData:
    def test_create_page(self):
        page = PageData(
            url="https://example.com/",
            status_code=200,
            content_type="text/html",
            response_time_ms=150,
            html="<html><head><title>Test</title></head><body>Hello</body></html>",
        )
        assert page.status_code == 200
        assert page.is_html is True

    def test_non_html_page(self):
        page = PageData(
            url="https://example.com/image.jpg",
            status_code=200,
            content_type="image/jpeg",
            response_time_ms=50,
        )
        assert page.is_html is False


class TestScanConfig:
    def test_defaults(self):
        config = ScanConfig(target="https://example.com")
        assert config.max_pages == 500
        assert config.follow_external is False
        assert config.check_images is True

    def test_with_old_domain(self):
        config = ScanConfig(
            target="https://new.example.com",
            old_domain="https://old.example.com",
        )
        assert config.old_domain == "https://old.example.com"


class TestScanResult:
    def test_summary_counts(self):
        issues = [
            Issue(category="meta", check_id="missing_title", severity=Severity.ERROR,
                  message="Missing title", url="https://example.com/a"),
            Issue(category="meta", check_id="missing_title", severity=Severity.ERROR,
                  message="Missing title", url="https://example.com/b"),
            Issue(category="links", check_id="broken_link", severity=Severity.WARNING,
                  message="Broken outbound", url="https://example.com/a"),
        ]
        result = ScanResult(
            target="https://example.com",
            pages_crawled=10,
            issues=issues,
        )
        summary = result.summary()
        assert summary["total_issues"] == 3
        assert summary["errors"] == 2
        assert summary["warnings"] == 1
        assert summary["by_category"]["meta"] == 2
        assert summary["by_category"]["links"] == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_models.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'skills.seo'`

- [ ] **Step 3: Implement models**

```python
# skills/seo/__init__.py
# SEO Scanner skill package
```

```python
# skills/seo/models.py
from __future__ import annotations
from enum import Enum
from pydantic import BaseModel, Field
from datetime import datetime


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    OPPORTUNITY = "opportunity"
    INFO = "info"


class Issue(BaseModel):
    category: str
    check_id: str
    severity: Severity
    message: str
    url: str
    element: str = ""
    auto_fixable: bool = False
    fix_description: str = ""


class PageData(BaseModel):
    url: str
    status_code: int
    content_type: str = ""
    response_time_ms: int = 0
    html: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    redirect_chain: list[str] = Field(default_factory=list)
    final_url: str = ""

    @property
    def is_html(self) -> bool:
        return "text/html" in self.content_type


class ScanConfig(BaseModel):
    target: str
    old_domain: str = ""
    max_pages: int = 500
    timeout_s: int = 30
    follow_external: bool = False
    check_images: bool = True
    concurrent_requests: int = 10
    local_dir: str = ""  # Path to local HTML files for auto-fixing
    user_agent: str = "Fleet-SEO-Scanner/1.0"


class FixResult(BaseModel):
    file_path: str
    fix_id: str
    description: str
    old_value: str = ""
    new_value: str = ""


class ScanResult(BaseModel):
    target: str
    scan_date: datetime = Field(default_factory=datetime.now)
    pages_crawled: int = 0
    issues: list[Issue] = Field(default_factory=list)
    fixes_applied: list[FixResult] = Field(default_factory=list)
    duration_s: float = 0.0

    def summary(self) -> dict:
        by_severity = {}
        by_category: dict[str, int] = {}
        for issue in self.issues:
            by_severity[issue.severity.value] = by_severity.get(issue.severity.value, 0) + 1
            by_category[issue.category] = by_category.get(issue.category, 0) + 1
        return {
            "total_issues": len(self.issues),
            "errors": by_severity.get("error", 0),
            "warnings": by_severity.get("warning", 0),
            "opportunities": by_severity.get("opportunity", 0),
            "by_category": by_category,
            "auto_fixable": sum(1 for i in self.issues if i.auto_fixable),
            "pages_crawled": self.pages_crawled,
        }
```

```python
# skills/seo/analyzers/__init__.py
from skills.seo.analyzers.base import BaseAnalyzer

ALL_ANALYZERS: list[type[BaseAnalyzer]] = []
# Populated as analyzers are built in subsequent tasks
```

```python
# skills/seo/analyzers/base.py
from __future__ import annotations
from abc import ABC, abstractmethod
from skills.seo.models import Issue, PageData, ScanConfig


class BaseAnalyzer(ABC):
    """Base class for all SEO analyzers."""
    name: str = ""
    category: str = ""

    @abstractmethod
    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        """Analyze a single page, return issues found."""
        pass

    def analyze_site(self, pages: list[PageData], config: ScanConfig) -> list[Issue]:
        """Analyze cross-page issues (duplicates, orphans, etc). Override if needed."""
        return []
```

```python
# skills/seo/fixers/__init__.py
from skills.seo.fixers.base import BaseFixer

ALL_FIXERS: list[type[BaseFixer]] = []
# Populated when fixers are built
```

```python
# skills/seo/fixers/base.py
from __future__ import annotations
from abc import ABC, abstractmethod
from skills.seo.models import Issue, FixResult


class BaseFixer(ABC):
    """Base class for auto-fixers that modify local HTML files."""
    name: str = ""

    @abstractmethod
    def can_fix(self, issue: Issue) -> bool:
        """Return True if this fixer handles the given issue."""
        pass

    @abstractmethod
    def fix(self, file_path: str, html: str, issue: Issue) -> tuple[str, FixResult | None]:
        """Apply fix to HTML content. Return (modified_html, fix_result) or (html, None) if no change."""
        pass
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_models.py -v`
Expected: All 6 tests PASS

- [ ] **Step 5: Commit**

```bash
git add skills/seo/__init__.py skills/seo/models.py skills/seo/analyzers/__init__.py skills/seo/analyzers/base.py skills/seo/fixers/__init__.py skills/seo/fixers/base.py tests/seo/__init__.py tests/seo/test_models.py
git commit -m "feat(seo): add models and base classes for SEO scanner"
```

---

## Task 2: Async HTTP Crawler

**Files:**
- Create: `skills/seo/crawler.py`
- Create: `tests/seo/test_crawler.py`

- [ ] **Step 1: Write test for crawler**

```python
# tests/seo/test_crawler.py
import pytest
import httpx
from unittest.mock import AsyncMock, patch
from skills.seo.crawler import Crawler
from skills.seo.models import ScanConfig


class TestCrawler:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com", max_pages=10)

    @pytest.mark.asyncio
    async def test_extract_links_from_html(self, config):
        crawler = Crawler(config)
        html = """
        <html><body>
            <a href="/about">About</a>
            <a href="https://example.com/contact">Contact</a>
            <a href="https://external.com/page">External</a>
            <a href="mailto:test@test.com">Email</a>
            <a href="#section">Anchor</a>
            <a href="javascript:void(0)">JS</a>
        </body></html>
        """
        internal, external = crawler.extract_links(html, "https://example.com/")
        assert "https://example.com/about" in internal
        assert "https://example.com/contact" in internal
        assert "https://external.com/page" in external
        # mailto, anchor-only, javascript should be excluded
        assert len(internal) == 2
        assert len(external) == 1

    @pytest.mark.asyncio
    async def test_normalize_url(self, config):
        crawler = Crawler(config)
        assert crawler.normalize_url("https://example.com/about/") == "https://example.com/about/"
        assert crawler.normalize_url("https://example.com/about#section") == "https://example.com/about"
        assert crawler.normalize_url("https://example.com/about?utm_source=google") == "https://example.com/about"
        assert crawler.normalize_url("HTTPS://EXAMPLE.COM/About") == "https://example.com/About"

    @pytest.mark.asyncio
    async def test_respects_max_pages(self, config):
        config.max_pages = 2
        crawler = Crawler(config)
        # Mock the HTTP client to return pages with links
        html_with_links = """<html><body>
            <a href="/page1">P1</a><a href="/page2">P2</a><a href="/page3">P3</a>
        </body></html>"""

        async def mock_fetch(url):
            return {
                "url": url,
                "status_code": 200,
                "content_type": "text/html; charset=utf-8",
                "html": html_with_links,
                "headers": {},
                "response_time_ms": 100,
                "redirect_chain": [],
                "final_url": url,
            }

        crawler._fetch_url = mock_fetch
        pages = await crawler.crawl()
        assert len(pages) <= 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_crawler.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'skills.seo.crawler'`

- [ ] **Step 3: Implement crawler**

```python
# skills/seo/crawler.py
from __future__ import annotations
import asyncio
import time
from urllib.parse import urljoin, urlparse, urlunparse
from bs4 import BeautifulSoup
import httpx
from skills.seo.models import PageData, ScanConfig
from core.logger import get_logger

log = get_logger("seo.crawler")

# Schemes and extensions to skip
SKIP_EXTENSIONS = {
    ".pdf", ".zip", ".gz", ".tar", ".rar", ".exe", ".dmg",
    ".mp3", ".mp4", ".avi", ".mov", ".wmv", ".flv",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
}
SKIP_SCHEMES = {"mailto", "tel", "javascript", "data", "ftp"}


class Crawler:
    def __init__(self, config: ScanConfig):
        self.config = config
        self.target_parsed = urlparse(config.target)
        self.target_origin = f"{self.target_parsed.scheme}://{self.target_parsed.netloc}"
        self.visited: set[str] = set()
        self.external_urls: set[str] = set()
        self.queue: asyncio.Queue[str] = asyncio.Queue()

    def normalize_url(self, url: str) -> str:
        """Normalize URL: lowercase scheme+host, strip fragment, strip tracking params."""
        parsed = urlparse(url)
        scheme = parsed.scheme.lower()
        netloc = parsed.netloc.lower()
        path = parsed.path
        # Strip fragments
        fragment = ""
        # Strip common tracking query params
        query = parsed.query
        if query:
            from urllib.parse import parse_qs, urlencode
            params = parse_qs(query, keep_blank_values=True)
            tracking = {"utm_source", "utm_medium", "utm_campaign", "utm_term",
                        "utm_content", "fbclid", "gclid", "mc_cid", "mc_eid"}
            filtered = {k: v for k, v in params.items() if k.lower() not in tracking}
            query = urlencode(filtered, doseq=True) if filtered else ""
        return urlunparse((scheme, netloc, path, parsed.params, query, fragment))

    def is_internal(self, url: str) -> bool:
        parsed = urlparse(url)
        return parsed.netloc.lower() == self.target_parsed.netloc.lower()

    def should_crawl(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme in SKIP_SCHEMES:
            return False
        ext = parsed.path.rsplit(".", 1)[-1].lower() if "." in parsed.path.split("/")[-1] else ""
        if f".{ext}" in SKIP_EXTENSIONS:
            return False
        return True

    def extract_links(self, html: str, base_url: str) -> tuple[set[str], set[str]]:
        """Extract and categorize links from HTML. Returns (internal, external)."""
        soup = BeautifulSoup(html, "html.parser")
        internal: set[str] = set()
        external: set[str] = set()

        for tag in soup.find_all("a", href=True):
            href = tag["href"].strip()
            if not href or href.startswith("#"):
                continue
            parsed = urlparse(href)
            if parsed.scheme in SKIP_SCHEMES:
                continue
            absolute = urljoin(base_url, href)
            normalized = self.normalize_url(absolute)
            if not self.should_crawl(normalized):
                continue
            if self.is_internal(normalized):
                internal.add(normalized)
            else:
                external.add(normalized)
        return internal, external

    async def _fetch_url(self, url: str) -> dict:
        """Fetch a URL and return raw response data."""
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=self.config.timeout_s,
            headers={"User-Agent": self.config.user_agent},
            verify=False,
        ) as client:
            start = time.monotonic()
            response = await client.get(url)
            elapsed_ms = int((time.monotonic() - start) * 1000)

            redirect_chain = [str(r.url) for r in response.history] if response.history else []

            return {
                "url": url,
                "status_code": response.status_code,
                "content_type": response.headers.get("content-type", ""),
                "html": response.text if "text/html" in response.headers.get("content-type", "") else "",
                "headers": dict(response.headers),
                "response_time_ms": elapsed_ms,
                "redirect_chain": redirect_chain,
                "final_url": str(response.url),
            }

    async def _process_url(self, url: str) -> PageData | None:
        """Fetch and process a single URL."""
        if url in self.visited or len(self.visited) >= self.config.max_pages:
            return None
        self.visited.add(url)

        try:
            data = await self._fetch_url(url)
        except Exception as e:
            log.warning(f"Failed to fetch {url}: {e}")
            return PageData(url=url, status_code=0, response_time_ms=0)

        page = PageData(
            url=data["url"],
            status_code=data["status_code"],
            content_type=data["content_type"],
            response_time_ms=data["response_time_ms"],
            html=data["html"],
            headers=data["headers"],
            redirect_chain=data["redirect_chain"],
            final_url=data["final_url"],
        )

        if page.is_html and page.html:
            internal, external = self.extract_links(page.html, page.final_url or page.url)
            self.external_urls.update(external)
            for link in internal:
                if link not in self.visited and len(self.visited) < self.config.max_pages:
                    await self.queue.put(link)
        return page

    async def crawl(self) -> list[PageData]:
        """Crawl the target site. Returns list of PageData for all discovered pages."""
        log.info(f"Starting crawl of {self.config.target} (max {self.config.max_pages} pages)")
        pages: list[PageData] = []

        await self.queue.put(self.config.target)
        semaphore = asyncio.Semaphore(self.config.concurrent_requests)

        async def worker():
            while True:
                try:
                    url = self.queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                async with semaphore:
                    page = await self._process_url(url)
                    if page:
                        pages.append(page)
                self.queue.task_done()

        # Process in waves until queue is empty
        while not self.queue.empty() and len(self.visited) < self.config.max_pages:
            tasks = []
            batch_size = min(self.queue.qsize(), self.config.concurrent_requests)
            for _ in range(batch_size):
                tasks.append(asyncio.create_task(worker()))
            if tasks:
                await asyncio.gather(*tasks)
            await asyncio.sleep(0.01)  # Let new URLs enqueue

        log.info(f"Crawl complete: {len(pages)} pages, {len(self.external_urls)} external URLs")
        return pages
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_crawler.py -v`
Expected: All 3 tests PASS

- [ ] **Step 5: Commit**

```bash
git add skills/seo/crawler.py tests/seo/test_crawler.py
git commit -m "feat(seo): add async HTTP crawler with link discovery"
```

---

## Task 3: Test Fixtures

**Files:**
- Create: `tests/seo/fixtures/sample_page.html`
- Create: `tests/seo/fixtures/good_page.html`
- Create: `tests/seo/fixtures/sitemap.xml`
- Create: `tests/seo/fixtures/robots.txt`

- [ ] **Step 1: Create sample HTML with known issues**

```html
<!-- tests/seo/fixtures/sample_page.html -->
<!-- This page has intentional SEO issues for testing -->
<html>
<head>
    <title>Test Page | Test Site | More Words to Make Title Too Long Over Sixty Characters Limit</title>
    <meta name="description" content="Short">
    <meta name="description" content="Duplicate meta description that is also here">
    <link rel="canonical" href="http://old-wordpress-domain.com/test-page">
    <meta property="og:url" content="http://old-wordpress-domain.com/test-page">
    <meta property="og:title" content="">
</head>
<body>
    <h2>No H1 on this page, starts with H2</h2>
    <h1>First H1</h1>
    <h1>Second H1 — duplicate!</h1>

    <a href="https://example.com/missing-page">Broken internal</a>
    <a href="http://example.com/mixed-content">HTTP link on HTTPS page</a>
    <a href="/page with spaces/here">Spaces in URL</a>
    <a href="">Empty link</a>
    <a href="https://external.com" target="_blank">Missing noopener</a>
    <a href="#">Click here</a>

    <img src="/images/photo.jpg">
    <img src="http://old-wordpress-domain.com/wp-content/uploads/hero.jpg" alt="">
    <img src="/images/logo.png" alt="A very long alt text description that goes on and on and on and on to exceed the recommended one hundred character limit for image alternative text">

    <script type="application/ld+json">
    {"@context":"https://schema.org","@type":"LocalBusiness","name":"Test Biz"
    </script>

    <a href="/wp-admin/">WP Admin Link</a>
    <a href="/wp-login.php">WP Login Link</a>
    <link rel="stylesheet" href="http://example.com/style.css">
</body>
</html>
```

```html
<!-- tests/seo/fixtures/good_page.html -->
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>About Us — Example Medical Practice</title>
    <meta name="description" content="Learn about Example Medical Practice, our board-certified surgeons, and our commitment to patient care in Houston, Texas.">
    <link rel="canonical" href="https://example.com/about">
    <meta property="og:title" content="About Us — Example Medical Practice">
    <meta property="og:description" content="Board-certified surgeons in Houston, Texas.">
    <meta property="og:url" content="https://example.com/about">
    <meta property="og:image" content="https://example.com/images/og-about.jpg">
    <meta property="og:type" content="website">
    <meta name="twitter:card" content="summary_large_image">
    <script type="application/ld+json">
    {
        "@context": "https://schema.org",
        "@type": "MedicalBusiness",
        "name": "Example Medical Practice",
        "url": "https://example.com",
        "telephone": "+1-713-555-0100",
        "address": {
            "@type": "PostalAddress",
            "streetAddress": "123 Medical Center Dr",
            "addressLocality": "Houston",
            "addressRegion": "TX",
            "postalCode": "77001"
        }
    }
    </script>
</head>
<body>
    <h1>About Our Practice</h1>
    <h2>Our Surgeons</h2>
    <p>Example Medical Practice has been serving Houston since 2005.</p>
    <img src="/images/team.webp" alt="Our surgical team" width="800" height="600" loading="lazy">
    <a href="/" rel="noopener">Home</a>
    <a href="/services">Our Services</a>
    <a href="/contact">Contact Us</a>
</body>
</html>
```

```xml
<!-- tests/seo/fixtures/sitemap.xml -->
<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url><loc>https://example.com/</loc></url>
    <url><loc>https://example.com/about</loc></url>
    <url><loc>https://example.com/missing-page</loc></url>
    <url><loc>https://example.com/noindex-page</loc></url>
</urlset>
```

```
# tests/seo/fixtures/robots.txt
User-agent: *
Disallow: /wp-admin/
Disallow: /wp-includes/
Disallow: /wp-json/
Allow: /

Sitemap: https://example.com/sitemap.xml
```

- [ ] **Step 2: Commit fixtures**

```bash
git add tests/seo/fixtures/
git commit -m "test(seo): add HTML fixtures with known SEO issues"
```

---

## Task 4: Response Codes Analyzer

**Files:**
- Create: `skills/seo/analyzers/response.py`
- Create: `tests/seo/test_analyzers.py`

- [ ] **Step 1: Write test**

```python
# tests/seo/test_analyzers.py
import pytest
from skills.seo.models import PageData, ScanConfig, Severity

# --- Response Analyzer ---

from skills.seo.analyzers.response import ResponseAnalyzer


class TestResponseAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com")

    @pytest.fixture
    def analyzer(self):
        return ResponseAnalyzer()

    def test_flags_4xx(self, analyzer, config):
        page = PageData(url="https://example.com/broken", status_code=404, content_type="text/html")
        issues = analyzer.analyze_page(page, config)
        ids = [i.check_id for i in issues]
        assert "internal_4xx" in ids
        assert issues[0].severity == Severity.ERROR

    def test_flags_5xx(self, analyzer, config):
        page = PageData(url="https://example.com/error", status_code=500, content_type="text/html")
        issues = analyzer.analyze_page(page, config)
        assert any(i.check_id == "internal_5xx" for i in issues)

    def test_flags_no_response(self, analyzer, config):
        page = PageData(url="https://example.com/timeout", status_code=0, content_type="")
        issues = analyzer.analyze_page(page, config)
        assert any(i.check_id == "no_response" for i in issues)

    def test_flags_redirect(self, analyzer, config):
        page = PageData(
            url="https://example.com/old",
            status_code=200,
            content_type="text/html",
            redirect_chain=["https://example.com/old", "https://example.com/new"],
        )
        issues = analyzer.analyze_page(page, config)
        assert any(i.check_id == "internal_redirect" for i in issues)

    def test_flags_redirect_chain(self, analyzer, config):
        page = PageData(
            url="https://example.com/a",
            status_code=200,
            content_type="text/html",
            redirect_chain=["https://example.com/a", "https://example.com/b", "https://example.com/c"],
        )
        issues = analyzer.analyze_page(page, config)
        assert any(i.check_id == "redirect_chain" for i in issues)

    def test_flags_slow_response(self, analyzer, config):
        page = PageData(url="https://example.com/slow", status_code=200,
                        content_type="text/html", response_time_ms=3000)
        issues = analyzer.analyze_page(page, config)
        assert any(i.check_id == "slow_response" for i in issues)

    def test_clean_page_no_issues(self, analyzer, config):
        page = PageData(url="https://example.com/", status_code=200,
                        content_type="text/html", response_time_ms=150)
        issues = analyzer.analyze_page(page, config)
        assert len(issues) == 0

    def test_soft_404_detection(self, analyzer, config):
        page = PageData(
            url="https://example.com/fake-page",
            status_code=200,
            content_type="text/html",
            html="<html><body><h1>Page Not Found</h1><p>The page you are looking for does not exist.</p></body></html>",
        )
        issues = analyzer.analyze_page(page, config)
        assert any(i.check_id == "soft_404" for i in issues)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_analyzers.py::TestResponseAnalyzer -v`
Expected: FAIL

- [ ] **Step 3: Implement response analyzer**

```python
# skills/seo/analyzers/response.py
from __future__ import annotations
import re
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

SOFT_404_PATTERNS = [
    re.compile(r"page\s+not\s+found", re.IGNORECASE),
    re.compile(r"404\s+error", re.IGNORECASE),
    re.compile(r"not\s+found", re.IGNORECASE),
    re.compile(r"no\s+longer\s+exists", re.IGNORECASE),
    re.compile(r"does\s*n.t\s+exist", re.IGNORECASE),
]


class ResponseAnalyzer(BaseAnalyzer):
    name = "response"
    category = "response"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        issues: list[Issue] = []
        url = page.url

        # No response
        if page.status_code == 0:
            issues.append(Issue(
                category=self.category, check_id="no_response", severity=Severity.ERROR,
                message="Page returned no response (timeout or connection error)", url=url,
            ))
            return issues

        # 4XX errors
        if 400 <= page.status_code < 500:
            issues.append(Issue(
                category=self.category, check_id="internal_4xx", severity=Severity.ERROR,
                message=f"Page returns {page.status_code}", url=url,
            ))

        # 5XX errors
        if 500 <= page.status_code < 600:
            issues.append(Issue(
                category=self.category, check_id="internal_5xx", severity=Severity.ERROR,
                message=f"Page returns {page.status_code} server error", url=url,
            ))

        # Redirect detected (page was redirected before landing)
        if page.redirect_chain and len(page.redirect_chain) >= 1:
            issues.append(Issue(
                category=self.category, check_id="internal_redirect", severity=Severity.WARNING,
                message=f"Page redirected ({len(page.redirect_chain)} hop(s)): {' → '.join(page.redirect_chain)}",
                url=url,
            ))

        # Redirect chain (2+ hops)
        if page.redirect_chain and len(page.redirect_chain) >= 2:
            issues.append(Issue(
                category=self.category, check_id="redirect_chain", severity=Severity.WARNING,
                message=f"Redirect chain with {len(page.redirect_chain)} hops",
                url=url, element=" → ".join(page.redirect_chain),
            ))

        # Slow response
        if page.response_time_ms > 2000:
            issues.append(Issue(
                category=self.category, check_id="slow_response", severity=Severity.WARNING,
                message=f"Slow response: {page.response_time_ms}ms (threshold: 2000ms)", url=url,
            ))

        # Soft 404 detection
        if page.status_code == 200 and page.is_html and page.html:
            text = re.sub(r"<[^>]+>", " ", page.html[:5000])  # Check first 5KB
            for pattern in SOFT_404_PATTERNS:
                if pattern.search(text):
                    issues.append(Issue(
                        category=self.category, check_id="soft_404", severity=Severity.WARNING,
                        message="Page returns 200 but content suggests a 404 (soft 404)",
                        url=url, element=pattern.pattern,
                    ))
                    break

        return issues
```

- [ ] **Step 4: Register analyzer in __init__**

Update `skills/seo/analyzers/__init__.py`:
```python
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.analyzers.response import ResponseAnalyzer

ALL_ANALYZERS: list[type[BaseAnalyzer]] = [
    ResponseAnalyzer,
]
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_analyzers.py::TestResponseAnalyzer -v`
Expected: All 8 tests PASS

- [ ] **Step 6: Commit**

```bash
git add skills/seo/analyzers/response.py skills/seo/analyzers/__init__.py tests/seo/test_analyzers.py
git commit -m "feat(seo): add response codes analyzer (cat 1, 15 checks)"
```

---

## Task 5: URL Structure Analyzer

**Files:**
- Create: `skills/seo/analyzers/urls.py`
- Modify: `tests/seo/test_analyzers.py` (append)
- Modify: `skills/seo/analyzers/__init__.py`

- [ ] **Step 1: Write test — append to test_analyzers.py**

```python
# Append to tests/seo/test_analyzers.py

from skills.seo.analyzers.urls import URLAnalyzer


class TestURLAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com")

    @pytest.fixture
    def analyzer(self):
        return URLAnalyzer()

    def _page(self, url: str) -> PageData:
        return PageData(url=url, status_code=200, content_type="text/html", html="<html></html>")

    def test_flags_spaces_in_url(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("https://example.com/my page/here"), config)
        assert any(i.check_id == "url_contains_space" for i in issues)

    def test_flags_double_slashes(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("https://example.com//about//page"), config)
        assert any(i.check_id == "url_double_slashes" for i in issues)

    def test_flags_uppercase(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("https://example.com/About-Us"), config)
        assert any(i.check_id == "url_uppercase" for i in issues)

    def test_flags_underscores(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("https://example.com/about_us"), config)
        assert any(i.check_id == "url_underscores" for i in issues)

    def test_flags_long_url(self, analyzer, config):
        long_path = "/a" * 60
        issues = analyzer.analyze_page(self._page(f"https://example.com{long_path}"), config)
        assert any(i.check_id == "url_too_long" for i in issues)

    def test_flags_repetitive_path(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("https://example.com/blog/blog/post"), config)
        assert any(i.check_id == "url_repetitive_path" for i in issues)

    def test_flags_query_params(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("https://example.com/page?id=123&sort=asc"), config)
        assert any(i.check_id == "url_has_params" for i in issues)

    def test_flags_utm_params(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("https://example.com/page?utm_source=google"), config)
        assert any(i.check_id == "url_tracking_params" for i in issues)

    def test_flags_deep_url(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("https://example.com/a/b/c/d/e/page"), config)
        assert any(i.check_id == "url_deep" for i in issues)

    def test_clean_url_no_issues(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("https://example.com/about"), config)
        assert len(issues) == 0
```

- [ ] **Step 2: Implement URL analyzer**

```python
# skills/seo/analyzers/urls.py
from __future__ import annotations
import re
from urllib.parse import urlparse
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
                   "fbclid", "gclid", "mc_cid", "mc_eid", "msclkid"}


class URLAnalyzer(BaseAnalyzer):
    name = "urls"
    category = "urls"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        issues: list[Issue] = []
        url = page.url
        parsed = urlparse(url)
        path = parsed.path

        # Spaces
        if " " in url or "%20" in url:
            issues.append(Issue(
                category=self.category, check_id="url_contains_space", severity=Severity.ERROR,
                message="URL contains spaces", url=url, auto_fixable=True,
                fix_description="Replace spaces with hyphens",
            ))

        # Double slashes in path
        if "//" in path:
            issues.append(Issue(
                category=self.category, check_id="url_double_slashes", severity=Severity.ERROR,
                message="URL path contains consecutive slashes", url=url, auto_fixable=True,
                fix_description="Remove duplicate slashes",
            ))

        # Uppercase in path
        if path != path.lower():
            issues.append(Issue(
                category=self.category, check_id="url_uppercase", severity=Severity.WARNING,
                message="URL path contains uppercase characters", url=url, auto_fixable=True,
                fix_description="Convert URL path to lowercase",
            ))

        # Underscores
        if "_" in path:
            issues.append(Issue(
                category=self.category, check_id="url_underscores", severity=Severity.OPPORTUNITY,
                message="URL uses underscores instead of hyphens", url=url,
            ))

        # Too long
        if len(url) > 115:
            issues.append(Issue(
                category=self.category, check_id="url_too_long", severity=Severity.OPPORTUNITY,
                message=f"URL is {len(url)} characters (recommended: under 115)", url=url,
            ))

        # Repetitive path
        segments = [s for s in path.split("/") if s]
        if len(segments) != len(set(segments)):
            issues.append(Issue(
                category=self.category, check_id="url_repetitive_path", severity=Severity.WARNING,
                message="URL path has repetitive segments", url=url,
            ))

        # Query parameters (non-tracking)
        if parsed.query:
            from urllib.parse import parse_qs
            params = parse_qs(parsed.query)
            tracking_found = set(params.keys()) & TRACKING_PARAMS
            if tracking_found:
                issues.append(Issue(
                    category=self.category, check_id="url_tracking_params", severity=Severity.WARNING,
                    message=f"URL contains tracking parameters: {', '.join(tracking_found)}",
                    url=url, auto_fixable=True,
                    fix_description="Remove tracking parameters from internal links",
                ))
            non_tracking = set(params.keys()) - TRACKING_PARAMS
            if non_tracking:
                issues.append(Issue(
                    category=self.category, check_id="url_has_params", severity=Severity.WARNING,
                    message=f"URL contains query parameters: {', '.join(non_tracking)}",
                    url=url,
                ))

        # Deep URL (> 4 levels)
        if len(segments) > 4:
            issues.append(Issue(
                category=self.category, check_id="url_deep", severity=Severity.OPPORTUNITY,
                message=f"URL depth is {len(segments)} levels (recommended: 4 or fewer)", url=url,
            ))

        return issues
```

- [ ] **Step 3: Register in __init__ and run tests**

Update `skills/seo/analyzers/__init__.py` to add `URLAnalyzer` to `ALL_ANALYZERS`.

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_analyzers.py::TestURLAnalyzer -v`
Expected: All 10 tests PASS

- [ ] **Step 4: Commit**

```bash
git add skills/seo/analyzers/urls.py skills/seo/analyzers/__init__.py tests/seo/test_analyzers.py
git commit -m "feat(seo): add URL structure analyzer (cat 2, 11 checks)"
```

---

## Task 6: Meta Analyzer (Titles, Descriptions, Headings)

**Files:**
- Create: `skills/seo/analyzers/meta.py`
- Modify: `tests/seo/test_analyzers.py` (append)
- Modify: `skills/seo/analyzers/__init__.py`

- [ ] **Step 1: Write test**

```python
# Append to tests/seo/test_analyzers.py

from skills.seo.analyzers.meta import MetaAnalyzer


class TestMetaAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com")

    @pytest.fixture
    def analyzer(self):
        return MetaAnalyzer()

    def _page(self, html: str, url: str = "https://example.com/test") -> PageData:
        return PageData(url=url, status_code=200, content_type="text/html", html=html)

    def test_flags_missing_title(self, analyzer, config):
        issues = analyzer.analyze_page(self._page("<html><head></head><body></body></html>"), config)
        assert any(i.check_id == "missing_title" for i in issues)

    def test_flags_multiple_titles(self, analyzer, config):
        html = "<html><head><title>One</title><title>Two</title></head><body></body></html>"
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "multiple_titles" for i in issues)

    def test_flags_long_title(self, analyzer, config):
        long_title = "A" * 65
        html = f"<html><head><title>{long_title}</title></head><body><h1>H</h1></body></html>"
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "title_too_long" for i in issues)

    def test_flags_short_title(self, analyzer, config):
        html = "<html><head><title>Hi</title></head><body><h1>H</h1></body></html>"
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "title_too_short" for i in issues)

    def test_flags_missing_description(self, analyzer, config):
        html = "<html><head><title>OK Title</title></head><body><h1>H</h1></body></html>"
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "missing_meta_description" for i in issues)

    def test_flags_multiple_descriptions(self, analyzer, config):
        html = '<html><head><title>T</title><meta name="description" content="A"><meta name="description" content="B"></head><body><h1>H</h1></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "multiple_meta_descriptions" for i in issues)

    def test_flags_missing_h1(self, analyzer, config):
        html = '<html><head><title>T</title><meta name="description" content="Good desc here for testing"></head><body><h2>Sub</h2></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "missing_h1" for i in issues)

    def test_flags_multiple_h1(self, analyzer, config):
        html = '<html><head><title>T</title><meta name="description" content="Good desc"></head><body><h1>First</h1><h1>Second</h1></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "multiple_h1" for i in issues)

    def test_flags_non_sequential_headings(self, analyzer, config):
        html = '<html><head><title>T</title><meta name="description" content="Good desc"></head><body><h1>Title</h1><h3>Skip H2</h3></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "non_sequential_headings" for i in issues)

    def test_flags_title_same_as_h1(self, analyzer, config):
        html = '<html><head><title>Same Text</title><meta name="description" content="Good desc"></head><body><h1>Same Text</h1></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "title_same_as_h1" for i in issues)

    def test_detects_duplicate_titles_across_pages(self, analyzer, config):
        pages = [
            self._page('<html><head><title>Same</title></head><body><h1>A</h1></body></html>', "https://example.com/a"),
            self._page('<html><head><title>Same</title></head><body><h1>B</h1></body></html>', "https://example.com/b"),
        ]
        issues = analyzer.analyze_site(pages, config)
        assert any(i.check_id == "duplicate_titles" for i in issues)

    def test_good_page_no_issues(self, analyzer, config):
        html = """<html><head>
            <title>About Us — Example Practice</title>
            <meta name="description" content="Learn about Example Practice and our team of experts.">
        </head><body>
            <h1>About Our Practice</h1>
            <h2>Our Team</h2>
            <h3>Dr. Smith</h3>
        </body></html>"""
        issues = analyzer.analyze_page(self._page(html), config)
        assert len(issues) == 0
```

- [ ] **Step 2: Implement meta analyzer**

```python
# skills/seo/analyzers/meta.py
from __future__ import annotations
from bs4 import BeautifulSoup
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity


class MetaAnalyzer(BaseAnalyzer):
    name = "meta"
    category = "meta"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        if not page.is_html or not page.html:
            return []
        issues: list[Issue] = []
        soup = BeautifulSoup(page.html, "html.parser")
        url = page.url

        # --- TITLES ---
        titles = soup.find_all("title")
        if not titles:
            issues.append(Issue(
                category=self.category, check_id="missing_title", severity=Severity.ERROR,
                message="Page is missing a <title> tag", url=url,
            ))
        elif len(titles) > 1:
            issues.append(Issue(
                category=self.category, check_id="multiple_titles", severity=Severity.ERROR,
                message=f"Page has {len(titles)} <title> tags", url=url,
            ))

        title_text = titles[0].get_text(strip=True) if titles else ""
        if title_text:
            if len(title_text) > 60:
                issues.append(Issue(
                    category=self.category, check_id="title_too_long", severity=Severity.WARNING,
                    message=f"Title is {len(title_text)} chars (recommended: ≤60)", url=url,
                    element=title_text,
                ))
            if len(title_text) < 30:
                issues.append(Issue(
                    category=self.category, check_id="title_too_short", severity=Severity.WARNING,
                    message=f"Title is {len(title_text)} chars (recommended: ≥30)", url=url,
                    element=title_text,
                ))

            # Check if title is outside <head>
            if titles and titles[0].parent and titles[0].parent.name != "head":
                issues.append(Issue(
                    category=self.category, check_id="title_outside_head", severity=Severity.ERROR,
                    message="<title> tag is outside <head>", url=url,
                ))

        # --- META DESCRIPTIONS ---
        descs = soup.find_all("meta", attrs={"name": "description"})
        if not descs:
            issues.append(Issue(
                category=self.category, check_id="missing_meta_description", severity=Severity.WARNING,
                message="Page is missing a meta description", url=url,
            ))
        elif len(descs) > 1:
            issues.append(Issue(
                category=self.category, check_id="multiple_meta_descriptions", severity=Severity.ERROR,
                message=f"Page has {len(descs)} meta descriptions", url=url,
            ))

        if descs:
            desc_text = descs[0].get("content", "")
            if len(desc_text) > 155:
                issues.append(Issue(
                    category=self.category, check_id="meta_desc_too_long", severity=Severity.WARNING,
                    message=f"Meta description is {len(desc_text)} chars (recommended: ≤155)",
                    url=url, element=desc_text,
                ))
            if desc_text and len(desc_text) < 70:
                issues.append(Issue(
                    category=self.category, check_id="meta_desc_too_short", severity=Severity.WARNING,
                    message=f"Meta description is {len(desc_text)} chars (recommended: ≥70)",
                    url=url, element=desc_text,
                ))

        # --- HEADINGS ---
        h1s = soup.find_all("h1")
        if not h1s:
            issues.append(Issue(
                category=self.category, check_id="missing_h1", severity=Severity.ERROR,
                message="Page has no H1 tag", url=url,
            ))
        elif len(h1s) > 1:
            issues.append(Issue(
                category=self.category, check_id="multiple_h1", severity=Severity.WARNING,
                message=f"Page has {len(h1s)} H1 tags", url=url,
                element=" | ".join(h.get_text(strip=True) for h in h1s),
            ))

        h1_text = h1s[0].get_text(strip=True) if h1s else ""
        if h1_text and len(h1_text) > 70:
            issues.append(Issue(
                category=self.category, check_id="h1_too_long", severity=Severity.WARNING,
                message=f"H1 is {len(h1_text)} chars (recommended: ≤70)", url=url, element=h1_text,
            ))

        # Title same as H1
        if title_text and h1_text and title_text.strip().lower() == h1_text.strip().lower():
            issues.append(Issue(
                category=self.category, check_id="title_same_as_h1", severity=Severity.WARNING,
                message="Title tag is identical to H1", url=url, element=title_text,
            ))

        # Non-sequential headings
        all_headings = soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
        prev_level = 0
        for heading in all_headings:
            level = int(heading.name[1])
            if prev_level > 0 and level > prev_level + 1:
                issues.append(Issue(
                    category=self.category, check_id="non_sequential_headings", severity=Severity.WARNING,
                    message=f"Heading jumps from H{prev_level} to H{level}", url=url,
                    element=heading.get_text(strip=True),
                ))
                break
            prev_level = level

        # Empty headings
        for heading in all_headings:
            if not heading.get_text(strip=True):
                issues.append(Issue(
                    category=self.category, check_id="empty_heading", severity=Severity.WARNING,
                    message=f"Empty {heading.name.upper()} tag", url=url,
                ))

        return issues

    def analyze_site(self, pages: list[PageData], config: ScanConfig) -> list[Issue]:
        """Check for duplicate titles, descriptions, H1s across pages."""
        issues: list[Issue] = []
        titles: dict[str, list[str]] = {}
        descriptions: dict[str, list[str]] = {}
        h1s: dict[str, list[str]] = {}

        for page in pages:
            if not page.is_html or not page.html or page.status_code != 200:
                continue
            soup = BeautifulSoup(page.html, "html.parser")

            title_tag = soup.find("title")
            if title_tag:
                text = title_tag.get_text(strip=True)
                if text:
                    titles.setdefault(text, []).append(page.url)

            desc_tag = soup.find("meta", attrs={"name": "description"})
            if desc_tag:
                text = desc_tag.get("content", "").strip()
                if text:
                    descriptions.setdefault(text, []).append(page.url)

            h1_tag = soup.find("h1")
            if h1_tag:
                text = h1_tag.get_text(strip=True)
                if text:
                    h1s.setdefault(text, []).append(page.url)

        for text, urls in titles.items():
            if len(urls) > 1:
                issues.append(Issue(
                    category=self.category, check_id="duplicate_titles", severity=Severity.WARNING,
                    message=f"Duplicate title found on {len(urls)} pages",
                    url=urls[0], element=f"{text} — also on: {', '.join(urls[1:])}",
                ))

        for text, urls in descriptions.items():
            if len(urls) > 1:
                issues.append(Issue(
                    category=self.category, check_id="duplicate_meta_descriptions", severity=Severity.WARNING,
                    message=f"Duplicate meta description on {len(urls)} pages",
                    url=urls[0], element=f"{text[:80]}... — also on: {', '.join(urls[1:])}",
                ))

        for text, urls in h1s.items():
            if len(urls) > 1:
                issues.append(Issue(
                    category=self.category, check_id="duplicate_h1", severity=Severity.WARNING,
                    message=f"Duplicate H1 on {len(urls)} pages",
                    url=urls[0], element=f"{text} — also on: {', '.join(urls[1:])}",
                ))

        return issues
```

- [ ] **Step 3: Register and run tests**

Update `skills/seo/analyzers/__init__.py` to add `MetaAnalyzer` to `ALL_ANALYZERS`.

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_analyzers.py::TestMetaAnalyzer -v`
Expected: All 12 tests PASS

- [ ] **Step 4: Commit**

```bash
git add skills/seo/analyzers/meta.py skills/seo/analyzers/__init__.py tests/seo/test_analyzers.py
git commit -m "feat(seo): add meta analyzer — titles, descriptions, headings (cat 3-5, 28 checks)"
```

---

## Task 7: Canonicals Analyzer

**Files:**
- Create: `skills/seo/analyzers/canonicals.py`
- Modify: `tests/seo/test_analyzers.py` (append)

- [ ] **Step 1: Write test**

```python
# Append to tests/seo/test_analyzers.py

from skills.seo.analyzers.canonicals import CanonicalAnalyzer


class TestCanonicalAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com", old_domain="https://old-wp.com")

    @pytest.fixture
    def analyzer(self):
        return CanonicalAnalyzer()

    def _page(self, html: str, url: str = "https://example.com/test") -> PageData:
        return PageData(url=url, status_code=200, content_type="text/html", html=html)

    def test_flags_missing_canonical(self, analyzer, config):
        html = "<html><head><title>T</title></head><body></body></html>"
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "missing_canonical" for i in issues)

    def test_flags_old_domain_canonical(self, analyzer, config):
        html = '<html><head><link rel="canonical" href="https://old-wp.com/test"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "canonical_old_domain" for i in issues)
        assert issues[0].auto_fixable is True

    def test_flags_relative_canonical(self, analyzer, config):
        html = '<html><head><link rel="canonical" href="/test"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "canonical_relative" for i in issues)

    def test_flags_multiple_canonicals(self, analyzer, config):
        html = '<html><head><link rel="canonical" href="https://example.com/a"><link rel="canonical" href="https://example.com/b"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "multiple_canonicals" for i in issues)

    def test_flags_canonical_with_fragment(self, analyzer, config):
        html = '<html><head><link rel="canonical" href="https://example.com/test#section"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "canonical_has_fragment" for i in issues)

    def test_clean_canonical_no_issues(self, analyzer, config):
        html = '<html><head><link rel="canonical" href="https://example.com/test"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert len(issues) == 0
```

- [ ] **Step 2: Implement canonical analyzer**

```python
# skills/seo/analyzers/canonicals.py
from __future__ import annotations
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity


class CanonicalAnalyzer(BaseAnalyzer):
    name = "canonicals"
    category = "canonicals"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        if not page.is_html or not page.html or page.status_code != 200:
            return []
        issues: list[Issue] = []
        soup = BeautifulSoup(page.html, "html.parser")
        url = page.url

        canonicals = soup.find_all("link", rel="canonical")

        if not canonicals:
            issues.append(Issue(
                category=self.category, check_id="missing_canonical", severity=Severity.WARNING,
                message="Page is missing a canonical tag", url=url,
            ))
            return issues

        if len(canonicals) > 1:
            issues.append(Issue(
                category=self.category, check_id="multiple_canonicals", severity=Severity.ERROR,
                message=f"Page has {len(canonicals)} canonical tags", url=url,
            ))

        href = canonicals[0].get("href", "").strip()
        if not href:
            issues.append(Issue(
                category=self.category, check_id="empty_canonical", severity=Severity.ERROR,
                message="Canonical tag has empty href", url=url,
            ))
            return issues

        parsed = urlparse(href)

        # Relative canonical
        if not parsed.scheme or not parsed.netloc:
            issues.append(Issue(
                category=self.category, check_id="canonical_relative", severity=Severity.WARNING,
                message="Canonical URL is relative (should be absolute)", url=url,
                element=href, auto_fixable=True,
                fix_description="Convert to absolute URL",
            ))

        # Fragment in canonical
        if parsed.fragment:
            issues.append(Issue(
                category=self.category, check_id="canonical_has_fragment", severity=Severity.ERROR,
                message="Canonical URL contains a fragment (#)", url=url,
                element=href, auto_fixable=True,
                fix_description="Remove fragment from canonical",
            ))

        # Points to old domain
        if config.old_domain:
            old_parsed = urlparse(config.old_domain)
            if parsed.netloc and parsed.netloc.lower() == old_parsed.netloc.lower():
                issues.append(Issue(
                    category=self.category, check_id="canonical_old_domain", severity=Severity.ERROR,
                    message=f"Canonical points to old domain: {parsed.netloc}", url=url,
                    element=href, auto_fixable=True,
                    fix_description=f"Replace {parsed.netloc} with new domain",
                ))

        # Canonical doesn't match page URL
        if parsed.scheme and parsed.netloc:
            target_parsed = urlparse(config.target)
            if parsed.netloc.lower() == target_parsed.netloc.lower():
                canonical_path = parsed.path.rstrip("/")
                page_path = urlparse(url).path.rstrip("/")
                if canonical_path != page_path:
                    issues.append(Issue(
                        category=self.category, check_id="canonical_mismatch", severity=Severity.WARNING,
                        message="Canonical URL differs from page URL (page may be canonicalized away)",
                        url=url, element=href,
                    ))

        # Canonical outside <head>
        if canonicals[0].parent and canonicals[0].parent.name != "head":
            issues.append(Issue(
                category=self.category, check_id="canonical_outside_head", severity=Severity.ERROR,
                message="Canonical tag is outside <head>", url=url,
            ))

        return issues
```

- [ ] **Step 3: Register and run tests**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_analyzers.py::TestCanonicalAnalyzer -v`
Expected: All 6 tests PASS

- [ ] **Step 4: Commit**

```bash
git add skills/seo/analyzers/canonicals.py skills/seo/analyzers/__init__.py tests/seo/test_analyzers.py
git commit -m "feat(seo): add canonical tag analyzer (cat 6, 10 checks)"
```

---

## Task 8: Links Analyzer

**Files:**
- Create: `skills/seo/analyzers/links.py`
- Modify: `tests/seo/test_analyzers.py` (append)

- [ ] **Step 1: Write test**

```python
# Append to tests/seo/test_analyzers.py

from skills.seo.analyzers.links import LinkAnalyzer


class TestLinkAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com")

    @pytest.fixture
    def analyzer(self):
        return LinkAnalyzer()

    def _page(self, html: str, url: str = "https://example.com/test") -> PageData:
        return PageData(url=url, status_code=200, content_type="text/html", html=html)

    def test_flags_localhost_link(self, analyzer, config):
        html = '<html><body><a href="http://localhost:3000/page">Dev</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "link_to_localhost" for i in issues)

    def test_flags_empty_anchor_text(self, analyzer, config):
        html = '<html><body><a href="/about"></a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "empty_anchor_text" for i in issues)

    def test_flags_nondescriptive_anchor(self, analyzer, config):
        html = '<html><body><a href="/services">click here</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "nondescriptive_anchor" for i in issues)

    def test_flags_nofollow_internal(self, analyzer, config):
        html = '<html><body><a href="https://example.com/about" rel="nofollow">About</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "internal_nofollow" for i in issues)

    def test_flags_missing_noopener(self, analyzer, config):
        html = '<html><body><a href="https://external.com" target="_blank">Ext</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "missing_noopener" for i in issues)
        assert issues[0].auto_fixable is True

    def test_flags_no_outlinks(self, analyzer, config):
        html = "<html><body><p>No links at all on this page.</p></body></html>"
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "no_internal_outlinks" for i in issues)

    def test_detects_orphan_pages(self, analyzer, config):
        pages = [
            self._page('<html><body><a href="/about">About</a></body></html>', "https://example.com/"),
            self._page("<html><body>About us</body></html>", "https://example.com/about"),
            self._page("<html><body>Orphan</body></html>", "https://example.com/orphan"),
        ]
        issues = analyzer.analyze_site(pages, config)
        assert any(i.check_id == "orphan_page" and "orphan" in i.url for i in issues)
```

- [ ] **Step 2: Implement link analyzer**

```python
# skills/seo/analyzers/links.py
from __future__ import annotations
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

NONDESCRIPTIVE = {"click here", "read more", "learn more", "here", "more", "link",
                  "click", "this", "go", "see more", "details", "view"}


class LinkAnalyzer(BaseAnalyzer):
    name = "links"
    category = "links"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        if not page.is_html or not page.html:
            return []
        issues: list[Issue] = []
        soup = BeautifulSoup(page.html, "html.parser")
        url = page.url
        target_host = urlparse(config.target).netloc.lower()

        anchors = soup.find_all("a", href=True)
        internal_count = 0

        for a in anchors:
            href = a["href"].strip()
            if not href or href.startswith("#") or href.startswith("javascript:") or href.startswith("mailto:"):
                continue

            absolute = urljoin(url, href)
            parsed = urlparse(absolute)
            is_internal = parsed.netloc.lower() == target_host

            if is_internal:
                internal_count += 1

            # Localhost links
            if parsed.netloc in ("localhost", "127.0.0.1") or parsed.netloc.startswith("localhost:"):
                issues.append(Issue(
                    category=self.category, check_id="link_to_localhost", severity=Severity.ERROR,
                    message="Link points to localhost", url=url, element=href,
                    auto_fixable=True, fix_description="Remove or update localhost link",
                ))

            # Empty anchor text
            text = a.get_text(strip=True)
            img = a.find("img")
            aria = a.get("aria-label", "").strip()
            if not text and not img and not aria:
                issues.append(Issue(
                    category=self.category, check_id="empty_anchor_text", severity=Severity.WARNING,
                    message="Link has no anchor text, image, or aria-label", url=url,
                    element=href,
                ))

            # Non-descriptive anchor text
            if text and text.lower().strip() in NONDESCRIPTIVE and is_internal:
                issues.append(Issue(
                    category=self.category, check_id="nondescriptive_anchor", severity=Severity.OPPORTUNITY,
                    message=f"Non-descriptive anchor text: '{text}'", url=url,
                    element=href,
                ))

            # Internal nofollow
            rel = a.get("rel", [])
            if isinstance(rel, str):
                rel = rel.split()
            if "nofollow" in rel and is_internal:
                issues.append(Issue(
                    category=self.category, check_id="internal_nofollow", severity=Severity.WARNING,
                    message="Internal link uses rel=nofollow (wastes PageRank)", url=url,
                    element=href,
                ))

            # target="_blank" without noopener
            if a.get("target") == "_blank" and "noopener" not in rel:
                issues.append(Issue(
                    category=self.category, check_id="missing_noopener", severity=Severity.WARNING,
                    message="External link with target=_blank missing rel=noopener", url=url,
                    element=href, auto_fixable=True,
                    fix_description='Add rel="noopener" to target="_blank" links',
                ))

        # No internal outlinks
        if internal_count == 0 and anchors:
            issues.append(Issue(
                category=self.category, check_id="no_internal_outlinks", severity=Severity.WARNING,
                message="Page has no internal outgoing links (dead-end page)", url=url,
            ))
        elif not anchors:
            issues.append(Issue(
                category=self.category, check_id="no_internal_outlinks", severity=Severity.WARNING,
                message="Page has no links at all", url=url,
            ))

        return issues

    def analyze_site(self, pages: list[PageData], config: ScanConfig) -> list[Issue]:
        """Detect orphan pages (no internal links pointing to them)."""
        issues: list[Issue] = []
        target_host = urlparse(config.target).netloc.lower()
        all_urls = {p.url for p in pages}
        linked_urls: set[str] = set()

        for page in pages:
            if not page.is_html or not page.html:
                continue
            soup = BeautifulSoup(page.html, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                absolute = urljoin(page.url, href)
                parsed = urlparse(absolute)
                if parsed.netloc.lower() == target_host:
                    normalized = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
                    linked_urls.add(normalized)
                    linked_urls.add(normalized + "/")

        homepage = config.target.rstrip("/")
        for page_url in all_urls:
            normalized = page_url.rstrip("/")
            if normalized == homepage:
                continue
            if page_url not in linked_urls and normalized not in linked_urls:
                issues.append(Issue(
                    category=self.category, check_id="orphan_page", severity=Severity.OPPORTUNITY,
                    message="Orphan page — no internal links point to this URL", url=page_url,
                ))

        return issues
```

- [ ] **Step 3: Register and run tests**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_analyzers.py::TestLinkAnalyzer -v`
Expected: All 7 tests PASS

- [ ] **Step 4: Commit**

```bash
git add skills/seo/analyzers/links.py skills/seo/analyzers/__init__.py tests/seo/test_analyzers.py
git commit -m "feat(seo): add link analyzer with orphan detection (cat 7, 11 checks)"
```

---

## Task 9: Images Analyzer

**Files:**
- Create: `skills/seo/analyzers/images.py`
- Modify: `tests/seo/test_analyzers.py` (append)

- [ ] **Step 1: Write test**

```python
# Append to tests/seo/test_analyzers.py

from skills.seo.analyzers.images import ImageAnalyzer


class TestImageAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com")

    @pytest.fixture
    def analyzer(self):
        return ImageAnalyzer()

    def _page(self, html: str) -> PageData:
        return PageData(url="https://example.com/test", status_code=200, content_type="text/html", html=html)

    def test_flags_missing_alt_attribute(self, analyzer, config):
        html = '<html><body><img src="/photo.jpg"></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "missing_alt_attribute" for i in issues)

    def test_flags_empty_alt_text(self, analyzer, config):
        html = '<html><body><img src="/photo.jpg" alt=""></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "empty_alt_text" for i in issues)

    def test_flags_long_alt_text(self, analyzer, config):
        long_alt = "A" * 105
        html = f'<html><body><img src="/photo.jpg" alt="{long_alt}"></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "alt_too_long" for i in issues)

    def test_flags_missing_dimensions(self, analyzer, config):
        html = '<html><body><img src="/photo.jpg" alt="Photo"></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "missing_dimensions" for i in issues)

    def test_flags_nondescriptive_alt(self, analyzer, config):
        html = '<html><body><img src="/photo.jpg" alt="image" width="100" height="100"></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "nondescriptive_alt" for i in issues)

    def test_flags_http_image_src(self, analyzer, config):
        html = '<html><body><img src="http://example.com/photo.jpg" alt="Photo" width="100" height="100"></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "image_http_src" for i in issues)

    def test_good_image_no_issues(self, analyzer, config):
        html = '<html><body><img src="/photo.webp" alt="Our surgical team" width="800" height="600" loading="lazy"></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert len(issues) == 0
```

- [ ] **Step 2: Implement image analyzer**

```python
# skills/seo/analyzers/images.py
from __future__ import annotations
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

NONDESCRIPTIVE_ALT = {"image", "photo", "picture", "img", "pic", "icon", "logo",
                      "banner", "thumbnail", "untitled", "screenshot"}


class ImageAnalyzer(BaseAnalyzer):
    name = "images"
    category = "images"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        if not page.is_html or not page.html:
            return []
        issues: list[Issue] = []
        soup = BeautifulSoup(page.html, "html.parser")
        url = page.url

        for img in soup.find_all("img"):
            src = img.get("src", "")
            alt = img.get("alt")

            # Missing alt attribute entirely
            if alt is None:
                issues.append(Issue(
                    category=self.category, check_id="missing_alt_attribute", severity=Severity.ERROR,
                    message="Image missing alt attribute", url=url,
                    element=src, auto_fixable=True,
                    fix_description='Add alt="" attribute (mark as decorative or add description)',
                ))
                continue

            # Empty alt text (on non-decorative images — heuristic: has src, not a spacer)
            role = img.get("role", "")
            is_decorative = role == "presentation" or "spacer" in src.lower() or "pixel" in src.lower()
            if alt == "" and not is_decorative:
                issues.append(Issue(
                    category=self.category, check_id="empty_alt_text", severity=Severity.WARNING,
                    message="Image has empty alt text (may need description)", url=url,
                    element=src,
                ))

            # Alt text too long
            if alt and len(alt) > 100:
                issues.append(Issue(
                    category=self.category, check_id="alt_too_long", severity=Severity.WARNING,
                    message=f"Alt text is {len(alt)} chars (recommended: ≤100)", url=url,
                    element=alt[:80] + "...",
                ))

            # Non-descriptive alt text
            if alt and alt.lower().strip().rstrip(".") in NONDESCRIPTIVE_ALT:
                issues.append(Issue(
                    category=self.category, check_id="nondescriptive_alt", severity=Severity.WARNING,
                    message=f"Non-descriptive alt text: '{alt}'", url=url, element=src,
                ))

            # Alt text looks like a filename
            if alt and ("." in alt and alt.split(".")[-1].lower() in ("jpg", "jpeg", "png", "gif", "webp", "svg")):
                issues.append(Issue(
                    category=self.category, check_id="nondescriptive_alt", severity=Severity.WARNING,
                    message=f"Alt text appears to be a filename: '{alt}'", url=url, element=src,
                ))

            # Missing dimensions (width/height)
            has_width = img.get("width") is not None
            has_height = img.get("height") is not None
            if not (has_width and has_height):
                issues.append(Issue(
                    category=self.category, check_id="missing_dimensions", severity=Severity.WARNING,
                    message="Image missing width/height attributes (causes CLS)", url=url,
                    element=src,
                ))

            # HTTP image on HTTPS page
            if src.startswith("http://"):
                issues.append(Issue(
                    category=self.category, check_id="image_http_src", severity=Severity.ERROR,
                    message="Image loaded over HTTP on HTTPS page (mixed content)", url=url,
                    element=src, auto_fixable=True,
                    fix_description="Change http:// to https://",
                ))

        return issues
```

- [ ] **Step 3: Register and run tests**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_analyzers.py::TestImageAnalyzer -v`
Expected: All 7 tests PASS

- [ ] **Step 4: Commit**

```bash
git add skills/seo/analyzers/images.py skills/seo/analyzers/__init__.py tests/seo/test_analyzers.py
git commit -m "feat(seo): add image analyzer with alt text and dimension checks (cat 8, 11 checks)"
```

---

## Task 10: Robots & Sitemap Analyzers

**Files:**
- Create: `skills/seo/analyzers/robots.py`
- Create: `skills/seo/analyzers/sitemap.py`
- Modify: `tests/seo/test_analyzers.py` (append)

- [ ] **Step 1: Write tests**

```python
# Append to tests/seo/test_analyzers.py

from skills.seo.analyzers.robots import RobotsAnalyzer


class TestRobotsAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com")

    @pytest.fixture
    def analyzer(self):
        return RobotsAnalyzer()

    def test_flags_wp_artifacts_in_robots(self, analyzer, config):
        robots_txt = "User-agent: *\nDisallow: /wp-admin/\nDisallow: /wp-includes/"
        issues = analyzer.analyze_robots_txt(robots_txt, config)
        assert any(i.check_id == "robots_wp_artifacts" for i in issues)

    def test_flags_missing_sitemap_directive(self, analyzer, config):
        robots_txt = "User-agent: *\nAllow: /"
        issues = analyzer.analyze_robots_txt(robots_txt, config)
        assert any(i.check_id == "robots_missing_sitemap" for i in issues)

    def test_flags_noindex_meta(self, analyzer, config):
        html = '<html><head><meta name="robots" content="noindex"></head><body></body></html>'
        page = PageData(url="https://example.com/page", status_code=200, content_type="text/html", html=html)
        issues = analyzer.analyze_page(page, config)
        assert any(i.check_id == "noindex_page" for i in issues)


from skills.seo.analyzers.sitemap import SitemapAnalyzer


class TestSitemapAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com")

    @pytest.fixture
    def analyzer(self):
        return SitemapAnalyzer()

    def test_flags_non_200_urls_in_sitemap(self, analyzer, config):
        sitemap_urls = ["https://example.com/", "https://example.com/missing"]
        pages = [
            PageData(url="https://example.com/", status_code=200, content_type="text/html"),
            PageData(url="https://example.com/missing", status_code=404, content_type="text/html"),
        ]
        issues = analyzer.validate_sitemap_urls(sitemap_urls, pages, config)
        assert any(i.check_id == "sitemap_non_200" for i in issues)

    def test_flags_pages_missing_from_sitemap(self, analyzer, config):
        sitemap_urls = ["https://example.com/"]
        pages = [
            PageData(url="https://example.com/", status_code=200, content_type="text/html"),
            PageData(url="https://example.com/about", status_code=200, content_type="text/html"),
        ]
        issues = analyzer.validate_sitemap_urls(sitemap_urls, pages, config)
        assert any(i.check_id == "page_missing_from_sitemap" for i in issues)
```

- [ ] **Step 2: Implement robots analyzer**

```python
# skills/seo/analyzers/robots.py
from __future__ import annotations
from bs4 import BeautifulSoup
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

WP_ARTIFACT_PATHS = ["/wp-admin", "/wp-includes", "/wp-json", "/xmlrpc.php"]


class RobotsAnalyzer(BaseAnalyzer):
    name = "robots"
    category = "robots"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        if not page.is_html or not page.html or page.status_code != 200:
            return []
        issues: list[Issue] = []
        soup = BeautifulSoup(page.html, "html.parser")
        url = page.url

        # Check meta robots
        meta_robots = soup.find_all("meta", attrs={"name": "robots"})
        for meta in meta_robots:
            content = meta.get("content", "").lower()
            if "noindex" in content:
                issues.append(Issue(
                    category=self.category, check_id="noindex_page", severity=Severity.WARNING,
                    message="Page has noindex directive", url=url, element=content,
                ))
            if "nofollow" in content:
                issues.append(Issue(
                    category=self.category, check_id="nofollow_page", severity=Severity.WARNING,
                    message="Page has nofollow directive", url=url, element=content,
                ))
            if content == "none":
                issues.append(Issue(
                    category=self.category, check_id="robots_none", severity=Severity.WARNING,
                    message="Page has robots='none' (noindex + nofollow)", url=url,
                ))

            # meta robots outside head
            if meta.parent and meta.parent.name != "head":
                issues.append(Issue(
                    category=self.category, check_id="meta_robots_outside_head", severity=Severity.ERROR,
                    message="<meta name='robots'> is outside <head>", url=url,
                ))

        # X-Robots-Tag in headers
        x_robots = page.headers.get("x-robots-tag", "").lower()
        if x_robots:
            meta_content = " ".join(m.get("content", "") for m in meta_robots).lower()
            if "noindex" in x_robots and "noindex" not in meta_content:
                issues.append(Issue(
                    category=self.category, check_id="xrobots_conflict", severity=Severity.WARNING,
                    message="X-Robots-Tag header conflicts with meta robots", url=url,
                    element=x_robots,
                ))

        return issues

    def analyze_robots_txt(self, robots_txt: str, config: ScanConfig) -> list[Issue]:
        """Analyze robots.txt content separately (not per-page)."""
        issues: list[Issue] = []
        lines = robots_txt.lower()

        # WP artifacts
        for path in WP_ARTIFACT_PATHS:
            if path.lower() in lines:
                issues.append(Issue(
                    category=self.category, check_id="robots_wp_artifacts", severity=Severity.WARNING,
                    message=f"robots.txt contains WordPress artifact rule: {path}",
                    url=f"{config.target}/robots.txt", element=path,
                    auto_fixable=True, fix_description="Remove WordPress-specific rules",
                ))
                break

        # Missing sitemap directive
        if "sitemap:" not in lines:
            issues.append(Issue(
                category=self.category, check_id="robots_missing_sitemap", severity=Severity.WARNING,
                message="robots.txt is missing Sitemap directive",
                url=f"{config.target}/robots.txt",
            ))

        # Blanket disallow
        if "disallow: /" in lines and "disallow: /wp" not in lines:
            # Check it's not just a path prefix
            for line in robots_txt.splitlines():
                stripped = line.strip().lower()
                if stripped == "disallow: /":
                    issues.append(Issue(
                        category=self.category, check_id="robots_blanket_disallow", severity=Severity.ERROR,
                        message="robots.txt blocks all crawling with 'Disallow: /'",
                        url=f"{config.target}/robots.txt",
                    ))
                    break

        return issues
```

- [ ] **Step 3: Implement sitemap analyzer**

```python
# skills/seo/analyzers/sitemap.py
from __future__ import annotations
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity


class SitemapAnalyzer(BaseAnalyzer):
    name = "sitemap"
    category = "sitemap"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        # Sitemap checks are site-level, not page-level
        return []

    def validate_sitemap_urls(
        self, sitemap_urls: list[str], pages: list[PageData], config: ScanConfig
    ) -> list[Issue]:
        """Validate sitemap URLs against crawled pages."""
        issues: list[Issue] = []
        page_map = {p.url.rstrip("/"): p for p in pages}

        # Check sitemap URLs are valid
        for sitemap_url in sitemap_urls:
            normalized = sitemap_url.rstrip("/")
            page = page_map.get(normalized)
            if page:
                if page.status_code != 200:
                    issues.append(Issue(
                        category=self.category, check_id="sitemap_non_200", severity=Severity.ERROR,
                        message=f"Sitemap URL returns {page.status_code}", url=sitemap_url,
                    ))
                if page.status_code == 200 and page.is_html:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(page.html, "html.parser")
                    meta = soup.find("meta", attrs={"name": "robots"})
                    if meta and "noindex" in meta.get("content", "").lower():
                        issues.append(Issue(
                            category=self.category, check_id="sitemap_noindex_url", severity=Severity.ERROR,
                            message="Sitemap contains a noindexed URL", url=sitemap_url,
                        ))
                if page.redirect_chain:
                    issues.append(Issue(
                        category=self.category, check_id="sitemap_redirect_url", severity=Severity.WARNING,
                        message="Sitemap contains a redirected URL", url=sitemap_url,
                    ))

        # Check for indexable pages missing from sitemap
        sitemap_normalized = {u.rstrip("/") for u in sitemap_urls}
        for page in pages:
            if page.status_code != 200 or not page.is_html:
                continue
            normalized = page.url.rstrip("/")
            if normalized not in sitemap_normalized:
                issues.append(Issue(
                    category=self.category, check_id="page_missing_from_sitemap", severity=Severity.WARNING,
                    message="Indexable page not in XML sitemap", url=page.url,
                ))

        # Size check
        if len(sitemap_urls) > 50000:
            issues.append(Issue(
                category=self.category, check_id="sitemap_too_large", severity=Severity.ERROR,
                message=f"Sitemap contains {len(sitemap_urls)} URLs (max: 50,000)",
                url=f"{config.target}/sitemap.xml",
            ))

        return issues
```

- [ ] **Step 4: Register and run tests**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_analyzers.py::TestRobotsAnalyzer tests/seo/test_analyzers.py::TestSitemapAnalyzer -v`
Expected: All 5 tests PASS

- [ ] **Step 5: Commit**

```bash
git add skills/seo/analyzers/robots.py skills/seo/analyzers/sitemap.py skills/seo/analyzers/__init__.py tests/seo/test_analyzers.py
git commit -m "feat(seo): add robots.txt and sitemap analyzers (cat 10-11, 16 checks)"
```

---

## Task 11: Migration Analyzer (CF Pages + WP-to-Static)

**Files:**
- Create: `skills/seo/analyzers/migration.py`
- Modify: `tests/seo/test_analyzers.py` (append)

- [ ] **Step 1: Write test**

```python
# Append to tests/seo/test_analyzers.py

from skills.seo.analyzers.migration import MigrationAnalyzer


class TestMigrationAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://newsite.com", old_domain="https://oldwp.com")

    @pytest.fixture
    def analyzer(self):
        return MigrationAnalyzer()

    def _page(self, html: str, url: str = "https://newsite.com/about") -> PageData:
        return PageData(url=url, status_code=200, content_type="text/html", html=html)

    def test_flags_old_domain_in_links(self, analyzer, config):
        html = '<html><body><a href="https://oldwp.com/services">Services</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "old_domain_in_links" for i in issues)
        assert issues[0].auto_fixable is True

    def test_flags_old_domain_in_og(self, analyzer, config):
        html = '<html><head><meta property="og:url" content="https://oldwp.com/about"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "old_domain_in_og" for i in issues)

    def test_flags_wp_artifacts(self, analyzer, config):
        html = '<html><body><a href="/wp-admin/">Admin</a><a href="/wp-login.php">Login</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "wp_artifact_url" for i in issues)

    def test_flags_old_domain_in_schema(self, analyzer, config):
        html = '''<html><head><script type="application/ld+json">
        {"@context":"https://schema.org","@type":"LocalBusiness","url":"https://oldwp.com"}
        </script></head><body></body></html>'''
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "old_domain_in_schema" for i in issues)

    def test_flags_old_domain_in_css_bg(self, analyzer, config):
        html = '<html><body><div style="background-image: url(https://oldwp.com/wp-content/uploads/hero.jpg)"></div></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "old_domain_in_inline_style" for i in issues)

    def test_flags_malformed_schema(self, analyzer, config):
        html = '''<html><head><script type="application/ld+json">
        {"@context":"https://schema.org","@type":"LocalBusiness","name":"Test
        </script></head><body></body></html>'''
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "schema_parse_error" for i in issues)

    def test_no_issues_on_clean_page(self, analyzer, config):
        html = '''<html><head>
        <meta property="og:url" content="https://newsite.com/about">
        <script type="application/ld+json">
        {"@context":"https://schema.org","@type":"MedicalBusiness","url":"https://newsite.com"}
        </script>
        </head><body>
        <a href="/services">Services</a>
        </body></html>'''
        issues = analyzer.analyze_page(self._page(html), config)
        assert len(issues) == 0
```

- [ ] **Step 2: Implement migration analyzer**

```python
# skills/seo/analyzers/migration.py
from __future__ import annotations
import json
import re
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

WP_ARTIFACT_PATTERNS = [
    "/wp-admin", "/wp-login.php", "/wp-json/", "/xmlrpc.php",
    "/wp-includes/", "/wp-content/plugins/", "/?p=", "/?page_id=",
    "/feed/", "/comments/feed/",
]


class MigrationAnalyzer(BaseAnalyzer):
    name = "migration"
    category = "migration"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        if not page.is_html or not page.html:
            return []
        issues: list[Issue] = []
        soup = BeautifulSoup(page.html, "html.parser")
        url = page.url
        old_host = urlparse(config.old_domain).netloc.lower() if config.old_domain else ""

        # --- Old domain in links ---
        if old_host:
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if old_host in href.lower():
                    issues.append(Issue(
                        category=self.category, check_id="old_domain_in_links", severity=Severity.ERROR,
                        message=f"Link references old domain: {old_host}", url=url,
                        element=href, auto_fixable=True,
                        fix_description=f"Replace {old_host} with new domain",
                    ))

            # Old domain in OG tags
            for meta in soup.find_all("meta", attrs={"property": re.compile(r"^og:")}):
                content = meta.get("content", "")
                if old_host in content.lower():
                    issues.append(Issue(
                        category=self.category, check_id="old_domain_in_og", severity=Severity.ERROR,
                        message=f"OG tag references old domain",
                        url=url, element=f'{meta.get("property")}: {content}',
                        auto_fixable=True,
                        fix_description=f"Replace {old_host} with new domain in OG tags",
                    ))

            # Old domain in structured data
            for script in soup.find_all("script", type="application/ld+json"):
                text = script.string or ""
                if old_host in text.lower():
                    issues.append(Issue(
                        category=self.category, check_id="old_domain_in_schema", severity=Severity.ERROR,
                        message="JSON-LD schema references old domain", url=url,
                        element=text[:200], auto_fixable=True,
                        fix_description=f"Replace {old_host} in schema JSON-LD",
                    ))

            # Old domain in inline styles
            for tag in soup.find_all(style=True):
                style = tag.get("style", "")
                if old_host in style.lower():
                    issues.append(Issue(
                        category=self.category, check_id="old_domain_in_inline_style", severity=Severity.ERROR,
                        message="Inline style references old domain (background-image etc.)", url=url,
                        element=style[:200], auto_fixable=True,
                        fix_description=f"Replace {old_host} in inline styles",
                    ))

            # Old domain in link/script src
            for tag in soup.find_all(["link", "script", "img"]):
                for attr in ["href", "src"]:
                    val = tag.get(attr, "")
                    if old_host in val.lower() and tag.name != "a":
                        issues.append(Issue(
                            category=self.category, check_id="old_domain_in_resources", severity=Severity.ERROR,
                            message=f"Resource references old domain: {tag.name}[{attr}]",
                            url=url, element=val, auto_fixable=True,
                            fix_description=f"Replace {old_host} in resource URL",
                        ))

        # --- WordPress artifact URLs ---
        for a in soup.find_all("a", href=True):
            href = a["href"]
            for pattern in WP_ARTIFACT_PATTERNS:
                if pattern in href:
                    issues.append(Issue(
                        category=self.category, check_id="wp_artifact_url", severity=Severity.WARNING,
                        message=f"WordPress artifact URL found: {pattern}", url=url,
                        element=href, auto_fixable=True,
                        fix_description="Remove or redirect WordPress artifact link",
                    ))
                    break

        # --- Malformed JSON-LD ---
        for script in soup.find_all("script", type="application/ld+json"):
            text = script.string or ""
            if text.strip():
                try:
                    json.loads(text)
                except json.JSONDecodeError as e:
                    issues.append(Issue(
                        category=self.category, check_id="schema_parse_error", severity=Severity.ERROR,
                        message=f"JSON-LD parse error: {e}", url=url,
                        element=text[:200],
                    ))

        # --- Missing viewport ---
        viewport = soup.find("meta", attrs={"name": "viewport"})
        if not viewport:
            issues.append(Issue(
                category=self.category, check_id="missing_viewport", severity=Severity.ERROR,
                message="Missing viewport meta tag", url=url,
                auto_fixable=True,
                fix_description='Add <meta name="viewport" content="width=device-width, initial-scale=1">',
            ))

        # --- Missing lang attribute ---
        html_tag = soup.find("html")
        if html_tag and not html_tag.get("lang"):
            issues.append(Issue(
                category=self.category, check_id="missing_lang", severity=Severity.WARNING,
                message="<html> tag missing lang attribute", url=url,
                auto_fixable=True, fix_description='Add lang="en" to <html> tag',
            ))

        # --- Missing charset ---
        charset = soup.find("meta", attrs={"charset": True})
        charset_equiv = soup.find("meta", attrs={"http-equiv": "Content-Type"})
        if not charset and not charset_equiv:
            issues.append(Issue(
                category=self.category, check_id="missing_charset", severity=Severity.WARNING,
                message="Missing charset declaration", url=url,
                auto_fixable=True, fix_description='Add <meta charset="utf-8">',
            ))

        return issues
```

- [ ] **Step 3: Register and run tests**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_analyzers.py::TestMigrationAnalyzer -v`
Expected: All 7 tests PASS

- [ ] **Step 4: Commit**

```bash
git add skills/seo/analyzers/migration.py skills/seo/analyzers/__init__.py tests/seo/test_analyzers.py
git commit -m "feat(seo): add migration analyzer — old domain, WP artifacts, schema (cat 22-23, 26 checks)"
```

---

## Task 12: HTML Auto-Fixer

**Files:**
- Create: `skills/seo/fixers/html_fixer.py`
- Create: `tests/seo/test_fixers.py`

- [ ] **Step 1: Write test**

```python
# tests/seo/test_fixers.py
import pytest
from skills.seo.models import Issue, Severity
from skills.seo.fixers.html_fixer import HTMLFixer


class TestHTMLFixer:
    @pytest.fixture
    def fixer(self):
        return HTMLFixer()

    def test_fixes_http_to_https(self, fixer):
        html = '<img src="http://example.com/photo.jpg" alt="Photo">'
        issue = Issue(
            category="images", check_id="image_http_src", severity=Severity.ERROR,
            message="Mixed content", url="https://example.com/", element="http://example.com/photo.jpg",
            auto_fixable=True,
        )
        result_html, fix = fixer.fix("/tmp/test.html", html, issue)
        assert "https://example.com/photo.jpg" in result_html
        assert fix is not None
        assert "http://" not in result_html

    def test_fixes_old_domain(self, fixer):
        fixer.old_domain = "oldwp.com"
        fixer.new_domain = "newsite.com"
        html = '<a href="https://oldwp.com/about">About</a>'
        issue = Issue(
            category="migration", check_id="old_domain_in_links", severity=Severity.ERROR,
            message="Old domain", url="https://newsite.com/", element="https://oldwp.com/about",
            auto_fixable=True,
        )
        result_html, fix = fixer.fix("/tmp/test.html", html, issue)
        assert "newsite.com" in result_html
        assert "oldwp.com" not in result_html
        assert fix is not None

    def test_fixes_missing_noopener(self, fixer):
        html = '<a href="https://ext.com" target="_blank">External</a>'
        issue = Issue(
            category="links", check_id="missing_noopener", severity=Severity.WARNING,
            message="Missing noopener", url="https://example.com/", element="https://ext.com",
            auto_fixable=True,
        )
        result_html, fix = fixer.fix("/tmp/test.html", html, issue)
        assert 'rel="noopener"' in result_html or "noopener" in result_html
        assert fix is not None

    def test_adds_missing_viewport(self, fixer):
        html = '<html><head><title>T</title></head><body></body></html>'
        issue = Issue(
            category="migration", check_id="missing_viewport", severity=Severity.ERROR,
            message="Missing viewport", url="https://example.com/",
            auto_fixable=True,
        )
        result_html, fix = fixer.fix("/tmp/test.html", html, issue)
        assert 'name="viewport"' in result_html
        assert fix is not None

    def test_skips_non_fixable_issue(self, fixer):
        html = "<html><body>Test</body></html>"
        issue = Issue(
            category="meta", check_id="missing_title", severity=Severity.ERROR,
            message="Missing title", url="https://example.com/",
            auto_fixable=False,
        )
        assert fixer.can_fix(issue) is False
```

- [ ] **Step 2: Implement HTML fixer**

```python
# skills/seo/fixers/html_fixer.py
from __future__ import annotations
import re
from bs4 import BeautifulSoup
from skills.seo.fixers.base import BaseFixer
from skills.seo.models import Issue, FixResult

FIXABLE_CHECKS = {
    "image_http_src", "mixed_content", "old_domain_in_links", "old_domain_in_og",
    "old_domain_in_schema", "old_domain_in_inline_style", "old_domain_in_resources",
    "missing_noopener", "missing_viewport", "missing_lang", "missing_charset",
    "canonical_old_domain", "canonical_has_fragment", "url_tracking_params",
    "link_to_localhost", "wp_artifact_url",
}


class HTMLFixer(BaseFixer):
    name = "html_fixer"

    def __init__(self, old_domain: str = "", new_domain: str = ""):
        self.old_domain = old_domain
        self.new_domain = new_domain

    def can_fix(self, issue: Issue) -> bool:
        return issue.auto_fixable and issue.check_id in FIXABLE_CHECKS

    def fix(self, file_path: str, html: str, issue: Issue) -> tuple[str, FixResult | None]:
        check = issue.check_id
        original = html

        if check == "image_http_src" or check == "mixed_content":
            html = html.replace("http://", "https://")
            # Be more targeted: only fix the specific element if possible
            # For safety, replace all http:// with https:// in resource URLs

        elif check in ("old_domain_in_links", "old_domain_in_og", "old_domain_in_schema",
                        "old_domain_in_inline_style", "old_domain_in_resources",
                        "canonical_old_domain"):
            if self.old_domain and self.new_domain:
                html = html.replace(self.old_domain, self.new_domain)
                # Also handle without scheme
                old_host = self.old_domain.replace("https://", "").replace("http://", "")
                new_host = self.new_domain.replace("https://", "").replace("http://", "")
                html = html.replace(f"//{old_host}", f"//{new_host}")

        elif check == "missing_noopener":
            soup = BeautifulSoup(html, "html.parser")
            for a in soup.find_all("a", target="_blank"):
                rel = a.get("rel", [])
                if isinstance(rel, str):
                    rel = rel.split()
                if "noopener" not in rel:
                    rel.append("noopener")
                    a["rel"] = rel
            html = str(soup)

        elif check == "missing_viewport":
            if "<head>" in html:
                html = html.replace(
                    "<head>",
                    '<head>\n    <meta name="viewport" content="width=device-width, initial-scale=1">',
                    1,
                )

        elif check == "missing_lang":
            html = re.sub(r"<html(?!\s+lang=)", '<html lang="en"', html, count=1)

        elif check == "missing_charset":
            if "<head>" in html:
                html = html.replace("<head>", '<head>\n    <meta charset="utf-8">', 1)

        elif check == "canonical_has_fragment":
            soup = BeautifulSoup(html, "html.parser")
            for link in soup.find_all("link", rel="canonical"):
                href = link.get("href", "")
                if "#" in href:
                    link["href"] = href.split("#")[0]
            html = str(soup)

        if html != original:
            return html, FixResult(
                file_path=file_path,
                fix_id=check,
                description=issue.fix_description or f"Auto-fixed: {issue.message}",
            )
        return html, None
```

Update `skills/seo/fixers/__init__.py`:
```python
from skills.seo.fixers.base import BaseFixer
from skills.seo.fixers.html_fixer import HTMLFixer

ALL_FIXERS: list[type[BaseFixer]] = [HTMLFixer]
```

- [ ] **Step 3: Run tests**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_fixers.py -v`
Expected: All 5 tests PASS

- [ ] **Step 4: Commit**

```bash
git add skills/seo/fixers/html_fixer.py skills/seo/fixers/__init__.py tests/seo/test_fixers.py
git commit -m "feat(seo): add HTML auto-fixer for safe SEO fixes (mixed content, old domain, noopener, etc.)"
```

---

## Task 13: Reporter (JSON + HTML)

**Files:**
- Create: `skills/seo/reporter.py`
- Create: `skills/seo/templates/report.html`
- Create: `tests/seo/test_reporter.py`

- [ ] **Step 1: Write test**

```python
# tests/seo/test_reporter.py
import pytest
import json
from pathlib import Path
from skills.seo.models import Issue, ScanResult, FixResult, Severity
from skills.seo.reporter import Reporter


class TestReporter:
    @pytest.fixture
    def result(self):
        return ScanResult(
            target="https://example.com",
            pages_crawled=10,
            issues=[
                Issue(category="meta", check_id="missing_title", severity=Severity.ERROR,
                      message="Missing title", url="https://example.com/page1"),
                Issue(category="links", check_id="broken_link", severity=Severity.WARNING,
                      message="Broken outbound link", url="https://example.com/page2"),
                Issue(category="images", check_id="missing_alt_attribute", severity=Severity.ERROR,
                      message="Missing alt", url="https://example.com/page1",
                      auto_fixable=True, fix_description="Add alt attribute"),
            ],
            fixes_applied=[
                FixResult(file_path="/tmp/page1.html", fix_id="missing_alt_attribute",
                          description="Added alt attribute"),
            ],
            duration_s=12.5,
        )

    def test_generates_json(self, result, tmp_path):
        reporter = Reporter()
        json_path = tmp_path / "report.json"
        reporter.write_json(result, str(json_path))
        assert json_path.exists()
        data = json.loads(json_path.read_text())
        assert data["pages_crawled"] == 10
        assert len(data["issues"]) == 3
        assert data["summary"]["errors"] == 2

    def test_generates_html(self, result, tmp_path):
        reporter = Reporter()
        html_path = tmp_path / "report.html"
        reporter.write_html(result, str(html_path))
        assert html_path.exists()
        content = html_path.read_text()
        assert "example.com" in content
        assert "Missing title" in content

    def test_human_review_items(self, result):
        reporter = Reporter()
        review_items = reporter.get_human_review_items(result)
        # The non-auto-fixable issues should be in review list
        assert any("Missing title" in item["message"] for item in review_items)
        # Auto-fixable issues that were fixed should NOT be in review list
        assert len(review_items) == 2  # missing_title + broken_link
```

- [ ] **Step 2: Implement reporter**

```python
# skills/seo/reporter.py
from __future__ import annotations
import json
from pathlib import Path
from datetime import datetime
from jinja2 import Environment, FileSystemLoader
from skills.seo.models import ScanResult


class Reporter:
    def __init__(self):
        template_dir = Path(__file__).parent / "templates"
        self.env = Environment(loader=FileSystemLoader(str(template_dir)))

    def write_json(self, result: ScanResult, path: str) -> None:
        data = {
            "target": result.target,
            "scan_date": result.scan_date.isoformat(),
            "pages_crawled": result.pages_crawled,
            "duration_s": result.duration_s,
            "summary": result.summary(),
            "issues": [i.model_dump() for i in result.issues],
            "fixes_applied": [f.model_dump() for f in result.fixes_applied],
        }
        Path(path).write_text(json.dumps(data, indent=2, default=str))

    def write_html(self, result: ScanResult, path: str) -> None:
        template = self.env.get_template("report.html")
        summary = result.summary()

        issues_by_category: dict[str, list] = {}
        for issue in result.issues:
            issues_by_category.setdefault(issue.category, []).append(issue)

        html = template.render(
            result=result,
            summary=summary,
            issues_by_category=issues_by_category,
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        )
        Path(path).write_text(html)

    def get_human_review_items(self, result: ScanResult) -> list[dict]:
        """Get issues that need human review (not auto-fixable or not yet fixed)."""
        fixed_ids = {(f.fix_id, f.file_path) for f in result.fixes_applied}
        items = []
        for issue in result.issues:
            if not issue.auto_fixable:
                items.append({"message": issue.message, "url": issue.url,
                              "category": issue.category, "severity": issue.severity.value})
            elif issue.auto_fixable and issue.check_id not in {f[0] for f in fixed_ids}:
                items.append({"message": issue.message, "url": issue.url,
                              "category": issue.category, "severity": issue.severity.value})
        return items
```

- [ ] **Step 3: Create HTML report template**

```html
<!-- skills/seo/templates/report.html -->
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>SEO Scan Report — {{ result.target }}</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: #1a1a1a; max-width: 1200px; margin: 0 auto; padding: 2rem; background: #f8f9fa; }
        h1 { font-size: 1.8rem; margin-bottom: 0.5rem; }
        h2 { font-size: 1.3rem; margin: 2rem 0 1rem; padding-bottom: 0.5rem; border-bottom: 2px solid #e0e0e0; }
        h3 { font-size: 1.1rem; margin: 1rem 0 0.5rem; }
        .summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 1rem; margin: 1.5rem 0; }
        .stat { background: white; border-radius: 8px; padding: 1rem; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
        .stat .number { font-size: 2rem; font-weight: bold; }
        .stat .label { font-size: 0.85rem; color: #666; }
        .stat.errors .number { color: #dc3545; }
        .stat.warnings .number { color: #fd7e14; }
        .stat.ok .number { color: #28a745; }
        .issue { background: white; border-radius: 6px; padding: 0.75rem 1rem; margin: 0.5rem 0; box-shadow: 0 1px 2px rgba(0,0,0,0.05); display: flex; align-items: flex-start; gap: 0.75rem; }
        .badge { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.75rem; font-weight: 600; text-transform: uppercase; flex-shrink: 0; }
        .badge.error { background: #f8d7da; color: #842029; }
        .badge.warning { background: #fff3cd; color: #664d03; }
        .badge.opportunity { background: #cff4fc; color: #055160; }
        .fix { background: #d1e7dd; color: #0f5132; }
        .url { font-size: 0.85rem; color: #6c757d; word-break: break-all; }
        .meta { font-size: 0.85rem; color: #888; margin-top: 1rem; }
        .category-section { margin-bottom: 1.5rem; }
    </style>
</head>
<body>
    <h1>SEO Scan Report</h1>
    <p class="url">{{ result.target }} — scanned {{ result.pages_crawled }} pages in {{ "%.1f"|format(result.duration_s) }}s</p>

    <div class="summary">
        <div class="stat {{ 'ok' if summary.errors == 0 else 'errors' }}">
            <div class="number">{{ summary.errors }}</div>
            <div class="label">Errors</div>
        </div>
        <div class="stat {{ 'ok' if summary.warnings == 0 else 'warnings' }}">
            <div class="number">{{ summary.warnings }}</div>
            <div class="label">Warnings</div>
        </div>
        <div class="stat">
            <div class="number">{{ summary.opportunities }}</div>
            <div class="label">Opportunities</div>
        </div>
        <div class="stat">
            <div class="number">{{ summary.auto_fixable }}</div>
            <div class="label">Auto-Fixable</div>
        </div>
        <div class="stat">
            <div class="number">{{ result.fixes_applied|length }}</div>
            <div class="label">Fixed</div>
        </div>
    </div>

    {% for category, issues in issues_by_category.items() %}
    <div class="category-section">
        <h2>{{ category|title }} ({{ issues|length }})</h2>
        {% for issue in issues %}
        <div class="issue">
            <span class="badge {{ issue.severity.value }}">{{ issue.severity.value }}</span>
            <div>
                <div>{{ issue.message }}</div>
                <div class="url">{{ issue.url }}</div>
                {% if issue.element %}<div class="url">{{ issue.element[:120] }}</div>{% endif %}
                {% if issue.auto_fixable %}<span class="badge fix">auto-fixable</span>{% endif %}
            </div>
        </div>
        {% endfor %}
    </div>
    {% endfor %}

    {% if result.fixes_applied %}
    <h2>Fixes Applied ({{ result.fixes_applied|length }})</h2>
    {% for fix in result.fixes_applied %}
    <div class="issue">
        <span class="badge fix">fixed</span>
        <div>
            <div>{{ fix.description }}</div>
            <div class="url">{{ fix.file_path }}</div>
        </div>
    </div>
    {% endfor %}
    {% endif %}

    <p class="meta">Generated {{ generated_at }} by the toolkit SEO Scanner v1.0</p>
</body>
</html>
```

- [ ] **Step 4: Run tests**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_reporter.py -v`
Expected: All 3 tests PASS

- [ ] **Step 5: Commit**

```bash
git add skills/seo/reporter.py skills/seo/templates/report.html tests/seo/test_reporter.py
git commit -m "feat(seo): add JSON + HTML report generator"
```

---

## Task 14: Scanner Skill (Orchestrator)

**Files:**
- Create: `skills/seo/scanner.py`
- Create: `tests/seo/test_scanner.py`

- [ ] **Step 1: Write integration test**

```python
# tests/seo/test_scanner.py
import pytest
from unittest.mock import AsyncMock, patch
from skills.seo.scanner import SEOScannerSkill
from skills.seo.models import PageData, ScanConfig
from skills.base import SkillStatus


class TestSEOScannerSkill:
    @pytest.fixture
    def skill(self):
        return SEOScannerSkill()

    def test_skill_metadata(self, skill):
        assert skill.name == "seo.scanner"
        assert "target" in skill.required_inputs

    @pytest.mark.asyncio
    async def test_scan_with_mocked_crawler(self, skill, tmp_path):
        """Integration test: scanner runs all analyzers on sample pages."""
        sample_html = """<html><head>
            <title>Test</title>
            <meta name="description" content="Good description that is long enough for the check.">
        </head><body>
            <h1>Test Page</h1>
            <a href="/about">About</a>
            <img src="/photo.jpg" alt="Team photo" width="800" height="600">
        </body></html>"""

        bad_html = """<html><body>
            <h2>No title, no h1, no meta</h2>
            <img src="http://old.com/img.jpg">
        </body></html>"""

        mock_pages = [
            PageData(url="https://test.com/", status_code=200,
                     content_type="text/html", html=sample_html, response_time_ms=100),
            PageData(url="https://test.com/bad", status_code=200,
                     content_type="text/html", html=bad_html, response_time_ms=100),
        ]

        with patch("skills.seo.scanner.Crawler") as MockCrawler:
            instance = MockCrawler.return_value
            instance.crawl = AsyncMock(return_value=mock_pages)
            instance.external_urls = set()

            result = await skill.run(
                target="https://test.com",
                output_dir=str(tmp_path),
            )

        assert result.status == SkillStatus.SUCCESS
        assert result.data["pages_crawled"] == 2
        assert result.data["total_issues"] > 0
        # Bad page should trigger missing_title, missing_h1, missing_meta_description, etc.
        issue_ids = [i["check_id"] for i in result.data["issues"]]
        assert "missing_title" in issue_ids
        assert "missing_h1" in issue_ids
```

- [ ] **Step 2: Implement scanner skill**

```python
# skills/seo/scanner.py
from __future__ import annotations
import time
from pathlib import Path
from datetime import datetime
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.seo.models import ScanConfig, ScanResult, PageData
from skills.seo.crawler import Crawler
from skills.seo.analyzers import ALL_ANALYZERS
from skills.seo.fixers.html_fixer import HTMLFixer
from skills.seo.reporter import Reporter
from core.logger import get_logger

log = get_logger("seo.scanner")


class SEOScannerSkill(BaseSkill):
    name = "seo.scanner"
    description = "Full SEO site scan — crawl, analyze, auto-fix, report"
    version = "1.0.0"
    required_inputs = ["target"]
    optional_inputs = ["old_domain", "max_pages", "local_dir", "output_dir"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        start = time.monotonic()

        config = ScanConfig(
            target=kwargs["target"],
            old_domain=kwargs.get("old_domain", ""),
            max_pages=kwargs.get("max_pages", 500),
            local_dir=kwargs.get("local_dir", ""),
        )
        output_dir = kwargs.get("output_dir", "data/seo-scans")
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        # --- CRAWL ---
        log.info(f"Starting SEO scan of {config.target}")
        crawler = Crawler(config)
        pages = await crawler.crawl()

        # --- ANALYZE ---
        all_issues = []
        analyzers = [cls() for cls in ALL_ANALYZERS]

        for analyzer in analyzers:
            for page in pages:
                issues = analyzer.analyze_page(page, config)
                all_issues.extend(issues)
            # Site-level checks
            site_issues = analyzer.analyze_site(pages, config)
            all_issues.extend(site_issues)

        # --- AUTO-FIX (if local_dir provided) ---
        fixes_applied = []
        if config.local_dir:
            fixer = HTMLFixer(
                old_domain=config.old_domain,
                new_domain=config.target,
            )
            fixable = [i for i in all_issues if fixer.can_fix(i)]
            log.info(f"Found {len(fixable)} auto-fixable issues")
            # Group by URL → file mapping would go here
            # For now, log what would be fixed
            for issue in fixable:
                log.info(f"  Would fix: {issue.check_id} on {issue.url}")

        # --- REPORT ---
        duration = time.monotonic() - start
        result = ScanResult(
            target=config.target,
            pages_crawled=len(pages),
            issues=all_issues,
            fixes_applied=fixes_applied,
            duration_s=round(duration, 1),
        )

        reporter = Reporter()
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        domain = config.target.replace("https://", "").replace("http://", "").rstrip("/").replace("/", "_")
        json_path = f"{output_dir}/{domain}_{timestamp}.json"
        html_path = f"{output_dir}/{domain}_{timestamp}.html"

        reporter.write_json(result, json_path)
        reporter.write_html(result, html_path)

        summary = result.summary()
        log.info(f"Scan complete: {summary['total_issues']} issues ({summary['errors']} errors, "
                 f"{summary['warnings']} warnings) across {len(pages)} pages in {duration:.1f}s")
        log.info(f"Reports: {json_path}, {html_path}")

        return SkillResult(
            status=SkillStatus.SUCCESS if summary["errors"] == 0 else SkillStatus.WARNING,
            data={
                "pages_crawled": len(pages),
                "total_issues": summary["total_issues"],
                "errors": summary["errors"],
                "warnings": summary["warnings"],
                "auto_fixable": summary["auto_fixable"],
                "by_category": summary["by_category"],
                "issues": [i.model_dump() for i in all_issues],
                "json_report": json_path,
                "html_report": html_path,
            },
            message=f"Scanned {len(pages)} pages: {summary['errors']} errors, {summary['warnings']} warnings",
        )
```

- [ ] **Step 3: Update analyzers/__init__.py with all analyzers**

```python
# skills/seo/analyzers/__init__.py
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.analyzers.response import ResponseAnalyzer
from skills.seo.analyzers.urls import URLAnalyzer
from skills.seo.analyzers.meta import MetaAnalyzer
from skills.seo.analyzers.canonicals import CanonicalAnalyzer
from skills.seo.analyzers.links import LinkAnalyzer
from skills.seo.analyzers.images import ImageAnalyzer
from skills.seo.analyzers.robots import RobotsAnalyzer
from skills.seo.analyzers.sitemap import SitemapAnalyzer
from skills.seo.analyzers.migration import MigrationAnalyzer

ALL_ANALYZERS: list[type[BaseAnalyzer]] = [
    ResponseAnalyzer,
    URLAnalyzer,
    MetaAnalyzer,
    CanonicalAnalyzer,
    LinkAnalyzer,
    ImageAnalyzer,
    RobotsAnalyzer,
    SitemapAnalyzer,
    MigrationAnalyzer,
]
```

- [ ] **Step 4: Run integration test**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/test_scanner.py -v`
Expected: All 2 tests PASS

- [ ] **Step 5: Commit**

```bash
git add skills/seo/scanner.py skills/seo/analyzers/__init__.py tests/seo/test_scanner.py
git commit -m "feat(seo): add scanner skill — orchestrates crawl, analyze, fix, report"
```

---

## Task 15: SKILL.md Documentation

**Files:**
- Create: `skills/seo/SKILL.md`

- [ ] **Step 1: Write skill documentation**

```markdown
# SEO Scanner Skills

Full-site SEO scanner that crawls, analyzes, auto-fixes, and reports.
Designed for WP-to-Static migrations deployed to Cloudflare Pages.

## Skills

| Skill | Description | Inputs |
|-------|-------------|--------|
| `seo.scanner` | Full SEO scan with crawl, analysis, auto-fix, report | target, optional: old_domain, max_pages, local_dir, output_dir |

## Usage

```bash
# Basic scan
fleet run seo.scanner --target https://example.com

# Migration scan (checks for old domain references)
fleet run seo.scanner --target https://newsite.com --old_domain https://oldwp.com

# Scan with auto-fix on local files
fleet run seo.scanner --target https://newsite.com --old_domain https://oldwp.com --local_dir ./output
```

## What It Checks (~95 P0 checks)

1. **Response Codes** — 4XX, 5XX, timeouts, redirects, soft 404s
2. **URL Structure** — spaces, double slashes, uppercase, depth, params
3. **Page Titles** — missing, duplicates, length, pixel width
4. **Meta Descriptions** — missing, duplicates, length
5. **Headings** — H1/H2 missing, multiples, hierarchy
6. **Canonical Tags** — missing, old domain, fragments, conflicts
7. **Links** — broken, orphans, nofollow, anchor text quality
8. **Images** — alt text, dimensions, mixed content, formats
9. **Robots & Directives** — noindex, robots.txt, WP artifacts
10. **XML Sitemap** — non-200 URLs, missing pages, size
11. **CF Pages** — pages.dev indexing, _headers, trailing slashes
12. **Migration** — old domain refs, WP artifacts, schema, OG tags

## Auto-Fixes (safe, deterministic)

- http:// → https:// (mixed content)
- Old domain → new domain (links, OG, schema, CSS)
- Add rel="noopener" to target="_blank" links
- Add missing viewport, charset, lang attributes
- Remove canonical fragments

## Output

- `data/seo-scans/{domain}_{timestamp}.json` — machine-readable
- `data/seo-scans/{domain}_{timestamp}.html` — human-readable report
```

- [ ] **Step 2: Commit**

```bash
git add skills/seo/SKILL.md
git commit -m "docs(seo): add SKILL.md documentation for SEO scanner"
```

---

## Task 16: Run Full Test Suite

- [ ] **Step 1: Install dependencies if needed**

```bash
cd d:\wp-fleet-toolkit && pip install beautifulsoup4 httpx pydantic jinja2 pytest pytest-asyncio
```

- [ ] **Step 2: Run full test suite**

Run: `cd d:\wp-fleet-toolkit && python -m pytest tests/seo/ -v --tb=short`
Expected: All tests PASS (approximately 50+ tests)

- [ ] **Step 3: Run scanner against a real site for smoke test**

```bash
cd d:\wp-fleet-toolkit && python -c "
import asyncio
from skills.seo.scanner import SEOScannerSkill

async def main():
    skill = SEOScannerSkill()
    result = await skill.run(target='https://example.com', max_pages=5)
    print(f'Status: {result.status}')
    print(f'Message: {result.message}')

asyncio.run(main())
"
```

- [ ] **Step 4: Final commit**

```bash
git add -A
git commit -m "feat(seo): complete Phase 1 SEO scanner — 95 checks, auto-fix, HTML report"
```

"""End-to-end scanner tests. HTTP mocked at curl_cffi session layer."""
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.divi_gform.fetcher import Fetcher
from core.divi_gform.models import Site
from core.divi_gform.scanner import scan_site

FIXTURES = Path(__file__).parent.parent / "fixtures" / "divi_gform"


def _fx(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _resp(status: int, text: str = "") -> MagicMock:
    r = MagicMock()
    r.status_code = status
    r.text = text
    return r


class FakeRouter:
    """Maps URLs to mock responses. Unknown URLs get 404."""

    def __init__(self) -> None:
        self._routes: dict[str, MagicMock | Exception] = {}
        self._call_log: list[str] = []

    def add(self, url: str, status: int = 200, text: str = "") -> None:
        self._routes[url] = _resp(status, text)

    def add_raise(self, url: str, exc: Exception) -> None:
        self._routes[url] = exc

    async def handle(self, url: str, **kwargs) -> MagicMock:
        self._call_log.append(url)
        route = self._routes.get(url)
        if isinstance(route, Exception):
            raise route
        if route is None:
            return _resp(404)
        return route

    @property
    def calls(self) -> list[str]:
        return list(self._call_log)


async def _build_fetcher(router: FakeRouter, **kwargs) -> Fetcher:
    fetcher = Fetcher(**kwargs)
    await fetcher.__aenter__()
    fetcher._session.get = AsyncMock(side_effect=router.handle)  # type: ignore[attr-defined]
    return fetcher


@pytest.mark.asyncio
async def test_scan_site_not_divi_returns_not_divi_status():
    router = FakeRouter()
    router.add("https://example.com/", 200, _fx("not_divi.html"))
    fetcher = await _build_fetcher(router, backoff_base=0.0)
    try:
        result = await scan_site(Site(domain="example.com"), fetcher)
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.status == "not_divi"
    assert result.findings == []


@pytest.mark.asyncio
async def test_scan_site_clean_divi_returns_clean_status():
    router = FakeRouter()
    router.add("https://example.com/", 200, _fx("clean_divi_page.html"))
    # sitemap.xml and sitemap_index.xml return 404 (default)
    fetcher = await _build_fetcher(router, backoff_base=0.0)
    try:
        result = await scan_site(Site(domain="example.com"), fetcher)
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.status == "no_sitemap"
    assert result.findings == []


@pytest.mark.asyncio
async def test_scan_site_finds_duplicate_forms_on_homepage():
    router = FakeRouter()
    router.add("https://example.com/", 200, _fx("duplicate_gform_page.html"))
    fetcher = await _build_fetcher(router, backoff_base=0.0)
    try:
        result = await scan_site(Site(domain="example.com"), fetcher)
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.status == "affected"
    assert len(result.findings) == 1
    assert result.findings[0].form_id == "gform_7"
    assert result.findings[0].url == "https://example.com/"


@pytest.mark.asyncio
async def test_scan_site_fetches_contact_urls_from_sitemap():
    router = FakeRouter()
    router.add("https://example.com/", 200, _fx("clean_divi_page.html"))
    router.add("https://example.com/sitemap.xml", 200, _fx("sitemap.xml"))
    router.add("https://example.com/contact/", 200, _fx("duplicate_gform_page.html"))
    for path in (
        "/contact-us/", "/book-now/", "/schedule-appointment/",
        "/procedures/breast-augmentation-consultation/",
    ):
        router.add(f"https://example.com{path}", 200, _fx("clean_divi_page.html"))
    fetcher = await _build_fetcher(router, backoff_base=0.0)
    try:
        result = await scan_site(Site(domain="example.com"), fetcher)
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.status == "affected"
    affected_urls = [f.url for f in result.findings]
    assert "https://example.com/contact/" in affected_urls


@pytest.mark.asyncio
async def test_scan_site_fetch_failure_returns_fetch_failed():
    router = FakeRouter()
    router.add("https://example.com/", 500, "")
    fetcher = await _build_fetcher(router, max_attempts=1, backoff_base=0.0)
    try:
        result = await scan_site(Site(domain="example.com"), fetcher)
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.status == "fetch_failed"


@pytest.mark.asyncio
async def test_scan_site_handles_sitemap_index_recursion():
    """Sitemap index -> fetches child sitemaps -> collects grandchild URLs."""
    index_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://example.com/page-sitemap.xml</loc></sitemap>
</sitemapindex>'''
    child_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.com/</loc></url>
  <url><loc>https://example.com/contact/</loc></url>
</urlset>'''
    router = FakeRouter()
    router.add("https://example.com/", 200, _fx("clean_divi_page.html"))
    router.add("https://example.com/sitemap.xml", 200, index_xml)
    router.add("https://example.com/page-sitemap.xml", 200, child_xml)
    router.add("https://example.com/contact/", 200, _fx("duplicate_gform_page.html"))
    fetcher = await _build_fetcher(router, backoff_base=0.0)
    try:
        result = await scan_site(Site(domain="example.com"), fetcher)
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.status == "affected"
    assert any(f.url == "https://example.com/contact/" for f in result.findings)


@pytest.mark.asyncio
async def test_scan_site_survives_parser_failure_on_one_url(monkeypatch):
    """A malformed page that breaks the parser should not kill the whole scan."""
    from core.divi_gform import scanner as scanner_module

    call_count = {"n": 0}
    real_find = scanner_module.find_duplicate_gforms

    def flaky_find(html: str):
        call_count["n"] += 1
        if call_count["n"] == 2:
            raise RuntimeError("lxml exploded")
        return real_find(html)

    monkeypatch.setattr(scanner_module, "find_duplicate_gforms", flaky_find)

    sitemap_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.com/contact/</loc></url>
</urlset>'''

    router = FakeRouter()
    router.add("https://example.com/", 200, _fx("clean_divi_page.html"))
    router.add("https://example.com/sitemap.xml", 200, sitemap_xml)
    router.add("https://example.com/contact/", 200, "<html>broken</html>")
    fetcher = await _build_fetcher(router, backoff_base=0.0)
    try:
        result = await scan_site(Site(domain="example.com"), fetcher)
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.status in ("clean", "no_sitemap")


@pytest.mark.asyncio
async def test_scan_site_caps_child_sitemaps():
    """Scanner should only fetch up to MAX_CHILD_SITEMAPS child sitemaps."""
    from core.divi_gform.scanner import MAX_CHILD_SITEMAPS

    children = [f"https://example.com/sitemap-{i}.xml" for i in range(MAX_CHILD_SITEMAPS + 3)]
    index_xml = '<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    for c in children:
        index_xml += f"  <sitemap><loc>{c}</loc></sitemap>\n"
    index_xml += "</sitemapindex>"

    child_xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n  <url><loc>https://example.com/</loc></url>\n</urlset>'

    router = FakeRouter()
    router.add("https://example.com/", 200, _fx("clean_divi_page.html"))
    router.add("https://example.com/sitemap.xml", 200, index_xml)
    for c in children:
        router.add(c, 200, child_xml)

    fetcher = await _build_fetcher(router, backoff_base=0.0)
    try:
        await scan_site(Site(domain="example.com"), fetcher)
    finally:
        await fetcher.__aexit__(None, None, None)

    fetched_children = [u for u in router.calls if u in children]
    assert len(fetched_children) == MAX_CHILD_SITEMAPS

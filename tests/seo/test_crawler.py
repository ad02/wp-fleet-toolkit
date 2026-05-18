import pytest
import asyncio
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

    @pytest.mark.asyncio
    async def test_is_internal(self, config):
        crawler = Crawler(config)
        assert crawler.is_internal("https://example.com/about") is True
        assert crawler.is_internal("https://example.com/blog/post") is True
        assert crawler.is_internal("https://other.com/page") is False

    @pytest.mark.asyncio
    async def test_should_crawl_skips_files(self, config):
        crawler = Crawler(config)
        assert crawler.should_crawl("https://example.com/about") is True
        assert crawler.should_crawl("https://example.com/file.pdf") is False
        assert crawler.should_crawl("https://example.com/video.mp4") is False
        assert crawler.should_crawl("mailto:test@test.com") is False
        assert crawler.should_crawl("javascript:void(0)") is False

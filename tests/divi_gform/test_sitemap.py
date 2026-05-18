"""Tests for sitemap parsing and URL filtering."""
from pathlib import Path

import pytest

from core.divi_gform.sitemap import parse_sitemap_urls, filter_contact_urls, select_urls_to_scan, is_sitemap_index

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

    def test_rejects_facebook(self):
        assert filter_contact_urls(["https://example.com/facebook-reviews/"]) == []

    def test_rejects_ebook(self):
        assert filter_contact_urls(["https://example.com/ebook-download/"]) == []

    def test_rejects_bookkeeping(self):
        assert filter_contact_urls(["https://example.com/bookkeeping/"]) == []

    def test_accepts_book_now(self):
        assert filter_contact_urls(["https://example.com/book-now/"]) == ["https://example.com/book-now/"]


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


class TestIsSitemapIndex:
    def test_detects_sitemap_index(self):
        xml = '''<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://example.com/page-sitemap.xml</loc></sitemap>
</sitemapindex>'''
        assert is_sitemap_index(xml) is True

    def test_returns_false_for_urlset(self):
        xml = '''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.com/</loc></url>
</urlset>'''
        assert is_sitemap_index(xml) is False

    def test_returns_false_on_invalid_xml(self):
        assert is_sitemap_index("<not xml") is False

    def test_returns_false_on_empty(self):
        assert is_sitemap_index("") is False


class TestParseSitemapIndexReturnsChildUrls:
    def test_parse_returns_child_sitemap_urls_from_index(self):
        xml = '''<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://example.com/page-sitemap.xml</loc></sitemap>
  <sitemap><loc>https://example.com/post-sitemap.xml</loc></sitemap>
</sitemapindex>'''
        urls = parse_sitemap_urls(xml)
        assert "https://example.com/page-sitemap.xml" in urls
        assert "https://example.com/post-sitemap.xml" in urls

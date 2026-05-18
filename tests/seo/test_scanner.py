"""
Integration tests for the SEO Scanner + Reporter.

Uses a mock crawler (no real HTTP) to verify the full pipeline:
    mock pages → Scanner.scan() → ScanResult → Reporter
"""
import asyncio
import json
import pytest
from skills.seo.models import PageData, ScanConfig, ScanResult, Severity
from skills.seo.scanner import Scanner
from skills.seo.reporter import Reporter


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_pages() -> list[PageData]:
    """Return a small set of mock pages with known issues embedded."""
    home = PageData(
        url="https://example.com/",
        status_code=200,
        content_type="text/html",
        response_time_ms=120,
        html="""<!DOCTYPE html>
<html>
<head>
  <title>Home — Example</title>
  <meta name="description" content="Welcome to Example.">
  <link rel="canonical" href="https://example.com/">
</head>
<body>
  <h1>Welcome</h1>
  <a href="/about/">About us</a>
  <a href="https://external.com" target="_blank">Visit us</a>
  <img src="http://example.com/photo.jpg" alt="Photo" width="800" height="600">
</body>
</html>""",
    )
    about = PageData(
        url="https://example.com/about/",
        status_code=200,
        content_type="text/html",
        response_time_ms=90,
        html="""<!DOCTYPE html>
<html>
<head>
  <title>About — Example</title>
  <meta name="description" content="About our team.">
  <link rel="canonical" href="https://example.com/about/">
</head>
<body>
  <h1>About</h1>
  <p>Our team is great.</p>
  <a href="/">Home</a>
  <!-- WP artifact leftover -->
  <a href="/wp-admin/">Admin</a>
</body>
</html>""",
    )
    missing = PageData(
        url="https://example.com/missing/",
        status_code=404,
        content_type="text/html",
        response_time_ms=50,
        html="",
    )
    return [home, about, missing]


def run_scan(config: ScanConfig, pages: list[PageData]) -> ScanResult:
    """Run scanner synchronously with pre-supplied pages."""
    scanner = Scanner(config)
    return asyncio.run(scanner.scan(pages=pages))


# ---------------------------------------------------------------------------
# Scanner integration tests
# ---------------------------------------------------------------------------

class TestScannerIntegration:
    @pytest.fixture
    def config(self):
        return ScanConfig(target="https://example.com")

    @pytest.fixture
    def pages(self):
        return _make_pages()

    @pytest.fixture
    def result(self, config, pages):
        return run_scan(config, pages)

    def test_pages_crawled_count(self, result, pages):
        assert result.pages_crawled == len(pages)

    def test_target_recorded(self, result, config):
        assert result.target == config.target

    def test_detects_4xx_issue(self, result):
        ids = [i.check_id for i in result.issues]
        assert "internal_4xx" in ids

    def test_detects_http_image(self, result):
        ids = [i.check_id for i in result.issues]
        assert "image_http_src" in ids

    def test_detects_missing_noopener(self, result):
        ids = [i.check_id for i in result.issues]
        assert "missing_noopener" in ids

    def test_detects_wp_artifact(self, result):
        ids = [i.check_id for i in result.issues]
        assert "wp_artifact_url" in ids

    def test_issue_list_nonempty(self, result):
        assert len(result.issues) > 0

    def test_all_issues_have_url(self, result):
        for issue in result.issues:
            assert issue.url, f"Issue {issue.check_id} has no URL"

    def test_summary_counts(self, result):
        s = result.summary()
        assert s["total_issues"] == len(result.issues)
        assert s["pages_crawled"] == result.pages_crawled
        assert s["errors"] + s["warnings"] + s["opportunities"] <= s["total_issues"]

    def test_duration_set(self, result):
        assert result.duration_s >= 0


# ---------------------------------------------------------------------------
# Reporter tests
# ---------------------------------------------------------------------------

class TestReporter:
    @pytest.fixture
    def result(self):
        config = ScanConfig(target="https://example.com")
        return run_scan(config, _make_pages())

    @pytest.fixture
    def reporter(self, result):
        return Reporter(result)

    # JSON output
    def test_to_json_is_valid(self, reporter):
        json_str = reporter.to_json()
        data = json.loads(json_str)
        assert "target" in data
        assert "issues" in data
        assert isinstance(data["issues"], list)

    def test_json_contains_all_issues(self, reporter, result):
        data = json.loads(reporter.to_json())
        assert len(data["issues"]) == len(result.issues)

    # Text summary
    def test_text_summary_contains_target(self, reporter, result):
        text = reporter.to_text()
        assert result.target in text

    def test_text_summary_contains_counts(self, reporter, result):
        text = reporter.to_text()
        s = result.summary()
        assert str(s["total_issues"]) in text

    def test_text_summary_contains_categories(self, reporter, result):
        text = reporter.to_text()
        s = result.summary()
        for cat in s["by_category"]:
            assert cat in text

    def test_issues_text_returns_string(self, reporter):
        text = reporter.to_issues_text()
        assert isinstance(text, str)

    def test_issues_text_filter_by_severity(self, reporter, result):
        errors_only = reporter.to_issues_text(severity_filter="error")
        for issue in result.issues:
            if issue.severity == Severity.ERROR:
                assert issue.check_id in errors_only or issue.url in errors_only

    # HTML output (minimal fallback, no Jinja2 template required)
    def test_html_contains_target(self, reporter, result):
        html = reporter.to_html()
        assert result.target in html

    def test_html_contains_issues(self, reporter, result):
        html = reporter.to_html()
        # At minimum the issue check_ids should appear somewhere in the table
        for issue in result.issues[:3]:
            assert issue.check_id in html or issue.url in html

    def test_html_is_valid_structure(self, reporter):
        html = reporter.to_html()
        assert "<html" in html
        assert "</html>" in html

    # Grouping helpers
    def test_group_by_severity_has_all_keys(self, reporter):
        groups = reporter._group_by_severity()
        for sev in Severity:
            assert sev.value in groups

    def test_group_by_category_matches_issues(self, reporter, result):
        groups = reporter._group_by_category()
        total = sum(len(v) for v in groups.values())
        assert total == len(result.issues)


# ---------------------------------------------------------------------------
# Scanner with old_domain config
# ---------------------------------------------------------------------------

class TestScannerWithOldDomain:
    def test_detects_canonical_pointing_to_old_domain(self):
        config = ScanConfig(target="https://newsite.com", old_domain="https://oldwp.com")
        pages = [
            PageData(
                url="https://newsite.com/",
                status_code=200,
                content_type="text/html",
                html='<html><head><link rel="canonical" href="https://oldwp.com/"></head><body><a href="/about/">About</a></body></html>',
            )
        ]
        result = run_scan(config, pages)
        ids = [i.check_id for i in result.issues]
        assert "canonical_old_domain" in ids

    def test_detects_link_to_old_domain(self):
        config = ScanConfig(target="https://newsite.com", old_domain="https://oldwp.com")
        pages = [
            PageData(
                url="https://newsite.com/",
                status_code=200,
                content_type="text/html",
                html='<html><body><a href="https://oldwp.com/services/">Services</a></body></html>',
            )
        ]
        result = run_scan(config, pages)
        ids = [i.check_id for i in result.issues]
        assert "link_to_old_domain" in ids

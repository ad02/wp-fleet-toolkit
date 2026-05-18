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

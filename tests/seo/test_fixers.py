import pytest
from skills.seo.models import Issue, Severity, ScanConfig
from skills.seo.fixers.html_fixer import HtmlFixer, FIXABLE_CHECK_IDS


def _issue(check_id: str, auto_fixable: bool = True) -> Issue:
    return Issue(
        category="test",
        check_id=check_id,
        severity=Severity.WARNING,
        message="Test issue",
        url="https://example.com/page/",
        auto_fixable=auto_fixable,
    )


class TestHtmlFixer:
    @pytest.fixture
    def fixer(self):
        return HtmlFixer(target="https://example.com")

    # ----------------------------------------------------------
    # can_fix
    # ----------------------------------------------------------
    def test_can_fix_returns_true_for_fixable_ids(self, fixer):
        for check_id in FIXABLE_CHECK_IDS:
            issue = _issue(check_id, auto_fixable=True)
            assert fixer.can_fix(issue), f"Expected can_fix=True for {check_id}"

    def test_can_fix_returns_false_if_not_auto_fixable(self, fixer):
        issue = _issue("missing_robots_directive", auto_fixable=False)
        assert not fixer.can_fix(issue)

    def test_can_fix_returns_false_for_unknown_id(self, fixer):
        issue = _issue("unknown_check_id", auto_fixable=True)
        assert not fixer.can_fix(issue)

    # ----------------------------------------------------------
    # Fix 1: Add missing robots meta
    # ----------------------------------------------------------
    def test_adds_missing_robots_meta(self, fixer):
        html = "<html><head><title>Test</title></head><body>Hello</body></html>"
        issue = _issue("missing_robots_directive")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is not None
        assert 'name="robots"' in new_html
        assert 'content="index, follow"' in new_html

    def test_does_not_duplicate_existing_robots_meta(self, fixer):
        html = '<html><head><meta name="robots" content="noindex"></head><body></body></html>'
        issue = _issue("missing_robots_directive")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is None  # No change needed
        assert new_html.count('name="robots"') == 1

    # ----------------------------------------------------------
    # Fix 2: Fix relative canonical
    # ----------------------------------------------------------
    def test_fixes_relative_canonical(self, fixer):
        html = '<html><head><link rel="canonical" href="/about/"></head><body></body></html>'
        issue = _issue("relative_canonical")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is not None
        assert "https://example.com/about/" in new_html

    def test_leaves_absolute_canonical_unchanged(self, fixer):
        html = '<html><head><link rel="canonical" href="https://example.com/about/"></head><body></body></html>'
        issue = _issue("relative_canonical")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is None

    def test_relative_canonical_requires_target(self):
        fixer_no_target = HtmlFixer(target="")
        html = '<html><head><link rel="canonical" href="/about/"></head><body></body></html>'
        issue = _issue("relative_canonical")
        new_html, result = fixer_no_target.fix("test.html", html, issue)
        assert result is None  # Can't fix without target

    # ----------------------------------------------------------
    # Fix 3: Add rel="noopener" to target="_blank" links
    # ----------------------------------------------------------
    def test_adds_noopener_to_blank_links(self, fixer):
        html = '<html><body><a href="https://external.com" target="_blank">Visit</a></body></html>'
        issue = _issue("missing_noopener")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is not None
        assert "noopener" in new_html

    def test_does_not_change_links_without_blank(self, fixer):
        html = '<html><body><a href="https://external.com">Visit</a></body></html>'
        issue = _issue("missing_noopener")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is None

    def test_adds_noreferrer_along_with_noopener(self, fixer):
        html = '<html><body><a href="https://external.com" target="_blank">Visit</a></body></html>'
        issue = _issue("missing_noopener")
        new_html, result = fixer.fix("test.html", html, issue)
        assert "noreferrer" in new_html

    # ----------------------------------------------------------
    # Fix 4: Fix HTTP image src to HTTPS
    # ----------------------------------------------------------
    def test_fixes_http_image_src(self, fixer):
        html = '<html><body><img src="http://example.com/photo.jpg" alt="x"></body></html>'
        issue = _issue("image_http_src")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is not None
        assert "https://example.com/photo.jpg" in new_html
        assert "http://example.com/photo.jpg" not in new_html

    def test_does_not_change_https_image_src(self, fixer):
        html = '<html><body><img src="https://example.com/photo.jpg" alt="x"></body></html>'
        issue = _issue("image_http_src")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is None

    # ----------------------------------------------------------
    # Fix 5: Remove tracking params from internal links
    # ----------------------------------------------------------
    def test_strips_utm_params_from_internal_links(self, fixer):
        html = '<html><body><a href="/page/?utm_source=email&utm_medium=newsletter">Page</a></body></html>'
        issue = _issue("tracking_params_internal")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is not None
        assert "utm_source" not in new_html
        assert "utm_medium" not in new_html

    def test_preserves_non_tracking_params(self, fixer):
        html = '<html><body><a href="/search/?q=rhinoplasty&utm_source=email">Search</a></body></html>'
        issue = _issue("tracking_params_internal")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is not None
        assert "q=rhinoplasty" in new_html
        assert "utm_source" not in new_html

    def test_does_not_touch_external_links(self, fixer):
        html = '<html><body><a href="https://external.com/?utm_source=email">External</a></body></html>'
        issue = _issue("tracking_params_internal")
        new_html, result = fixer.fix("test.html", html, issue)
        assert result is None

    # ----------------------------------------------------------
    # fix_all: batch apply
    # ----------------------------------------------------------
    def test_fix_all_applies_multiple_fixes(self, fixer):
        html = (
            "<html><head><title>Test</title></head><body>"
            '<img src="http://example.com/photo.jpg" alt="x">'
            '<a href="https://ext.com" target="_blank">Visit</a>'
            "</body></html>"
        )
        issues = [
            _issue("missing_robots_directive"),
            _issue("missing_noopener"),
            _issue("image_http_src"),
        ]
        new_html, fix_results = fixer.fix_all("test.html", html, issues)
        assert len(fix_results) == 3
        assert 'name="robots"' in new_html
        assert "noopener" in new_html
        assert "https://example.com/photo.jpg" in new_html

    def test_fix_all_skips_non_fixable_issues(self, fixer):
        html = "<html><head><title>Test</title></head><body></body></html>"
        issues = [
            _issue("unknown_check", auto_fixable=False),
        ]
        new_html, fix_results = fixer.fix_all("test.html", html, issues)
        assert len(fix_results) == 0
        assert new_html == html

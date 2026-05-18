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


# --- URL Analyzer ---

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


# --- Meta Analyzer ---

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
        html = "<html><head><title>OK Title Here For Testing</title></head><body><h1>H</h1></body></html>"
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "missing_meta_description" for i in issues)

    def test_flags_multiple_descriptions(self, analyzer, config):
        html = '<html><head><title>T</title><meta name="description" content="A"><meta name="description" content="B"></head><body><h1>H</h1></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "multiple_meta_descriptions" for i in issues)

    def test_flags_missing_h1(self, analyzer, config):
        html = '<html><head><title>T</title><meta name="description" content="Good desc here for testing purposes"></head><body><h2>Sub</h2></body></html>'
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
            <title>About Us — Example Medical Practice in Houston TX</title>
            <meta name="description" content="Learn about Example Medical Practice, our board-certified surgeons, and our commitment to patient care in Houston, Texas.">
        </head><body>
            <h1>About Our Practice</h1>
            <h2>Our Team</h2>
            <h3>Dr. Smith</h3>
        </body></html>"""
        issues = analyzer.analyze_page(self._page(html), config)
        assert len(issues) == 0


# --- Canonical Analyzer ---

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


# --- Links Analyzer ---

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


# --- Images Analyzer ---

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


# --- Migration Analyzer ---

from skills.seo.analyzers.migration import MigrationAnalyzer


class TestMigrationAnalyzer:
    @pytest.fixture
    def config(self):
        return ScanConfig(
            target="https://newsite.com",
            old_domain="https://oldwp.com",
        )

    @pytest.fixture
    def analyzer(self):
        return MigrationAnalyzer()

    def _page(self, html: str, url: str = "https://newsite.com/about/") -> PageData:
        return PageData(url=url, status_code=200, content_type="text/html", html=html)

    # ----------------------------------------------------------
    # URL-level checks
    # ----------------------------------------------------------
    def test_flags_php_html_extension_in_url(self, analyzer, config):
        page = PageData(
            url="https://newsite.com/contact.php.html",
            status_code=200, content_type="text/html", html="<html></html>",
        )
        issues = analyzer.analyze_page(page, config)
        assert any(i.check_id == "php_html_extension" for i in issues)

    # ----------------------------------------------------------
    # Canonical / OG checks
    # ----------------------------------------------------------
    def test_flags_canonical_old_domain(self, analyzer, config):
        html = '<html><head><link rel="canonical" href="https://oldwp.com/about/"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "canonical_old_domain" for i in issues)

    def test_flags_canonical_staging_in_production(self, analyzer, config):
        html = '<html><head><link rel="canonical" href="https://newsite.pages.dev/about/"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "canonical_staging_in_production" for i in issues)

    def test_flags_og_url_old_domain(self, analyzer, config):
        html = '<html><head><meta property="og:url" content="https://oldwp.com/about/"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "og_url_old_domain" for i in issues)

    def test_flags_og_url_staging_in_production(self, analyzer, config):
        html = '<html><head><meta property="og:url" content="https://newsite.pages.dev/about/"></head><body></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "og_url_staging_in_production" for i in issues)

    # ----------------------------------------------------------
    # WP artifact paths
    # ----------------------------------------------------------
    def test_flags_wp_admin_link(self, analyzer, config):
        html = '<html><body><a href="/wp-admin/dashboard">Login</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "wp_artifact_url" for i in issues)

    def test_flags_wp_content_link(self, analyzer, config):
        html = '<html><body><img src="/wp-content/uploads/photo.jpg" alt="x" width="100" height="100"></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "wp_artifact_url" for i in issues)

    def test_flags_wp_json_link(self, analyzer, config):
        html = '<html><body><script src="/wp-json/v2/posts"></script></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "wp_artifact_url" for i in issues)

    # ----------------------------------------------------------
    # WP query-param URLs
    # ----------------------------------------------------------
    def test_flags_wp_query_param_url(self, analyzer, config):
        html = '<html><body><a href="/?p=123">Old post</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "wp_query_param_url" for i in issues)

    def test_flags_page_id_query_param(self, analyzer, config):
        html = '<html><body><a href="/?page_id=456">Old page</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "wp_query_param_url" for i in issues)

    # ----------------------------------------------------------
    # Old domain / staging links
    # ----------------------------------------------------------
    def test_flags_link_to_old_domain(self, analyzer, config):
        html = '<html><body><a href="https://oldwp.com/services/">Services</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "link_to_old_domain" for i in issues)

    def test_flags_link_to_staging_in_production(self, analyzer, config):
        html = '<html><body><a href="https://newsite.pages.dev/about/">About</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "link_to_staging" for i in issues)

    # ----------------------------------------------------------
    # .php.html links
    # ----------------------------------------------------------
    def test_flags_php_html_link(self, analyzer, config):
        html = '<html><body><a href="/contact.php.html">Contact</a></body></html>'
        issues = analyzer.analyze_page(self._page(html), config)
        assert any(i.check_id == "php_html_link" for i in issues)

    # ----------------------------------------------------------
    # Site-wide: robots + sitemap
    # ----------------------------------------------------------
    def test_flags_missing_robots_txt(self, analyzer, config):
        pages = [
            PageData(url="https://newsite.com/", status_code=200, content_type="text/html", html="<html></html>"),
        ]
        issues = analyzer.analyze_site(pages, config)
        assert any(i.check_id == "missing_robots_txt" for i in issues)

    def test_no_missing_robots_when_present(self, analyzer, config):
        pages = [
            PageData(url="https://newsite.com/", status_code=200, content_type="text/html"),
            PageData(url="https://newsite.com/robots.txt", status_code=200, content_type="text/plain"),
        ]
        issues = analyzer.analyze_site(pages, config)
        assert not any(i.check_id == "missing_robots_txt" for i in issues)

    def test_flags_missing_sitemap(self, analyzer, config):
        pages = [
            PageData(url="https://newsite.com/", status_code=200, content_type="text/html"),
        ]
        issues = analyzer.analyze_site(pages, config)
        assert any(i.check_id == "missing_sitemap" for i in issues)

    def test_no_missing_sitemap_when_present(self, analyzer, config):
        pages = [
            PageData(url="https://newsite.com/", status_code=200, content_type="text/html"),
            PageData(url="https://newsite.com/sitemap.xml", status_code=200, content_type="text/xml"),
        ]
        issues = analyzer.analyze_site(pages, config)
        assert not any(i.check_id == "missing_sitemap" for i in issues)

    # ----------------------------------------------------------
    # Clean page: no issues
    # ----------------------------------------------------------
    def test_clean_page_no_issues(self, analyzer):
        config = ScanConfig(target="https://newsite.com")
        html = (
            '<html><head>'
            '<link rel="canonical" href="https://newsite.com/about/">'
            '<meta property="og:url" content="https://newsite.com/about/">'
            '</head><body>'
            '<a href="/services/">Services</a>'
            '</body></html>'
        )
        page = PageData(url="https://newsite.com/about/", status_code=200,
                        content_type="text/html", html=html)
        issues = analyzer.analyze_page(page, config)
        assert len(issues) == 0

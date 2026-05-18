# skills/seo/analyzers/migration.py
"""
Cat 22-23: WP-to-Static and Cloudflare Pages migration checks.
Detects leftover WordPress artifacts, stale domain references, and migration issues.
"""
from __future__ import annotations
import re
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

# WP artifact paths in href/src attributes
WP_ARTIFACT_PATTERNS = [
    r"/wp-admin/",
    r"/wp-login\.php",
    r"/wp-content/",
    r"/wp-json/",
    r"/wp-includes/",
]

# WP query-param patterns (URLs with ?p=, ?page_id=, ?cat=, etc.)
WP_QUERY_PARAMS = re.compile(
    r"[?&](p|page_id|cat|tag|author|feed|attachment_id|preview|preview_id)=\d*", re.IGNORECASE
)

# .php.html leftovers (e.g. contact.php.html)
PHP_HTML_PATTERN = re.compile(r"\.php\.html", re.IGNORECASE)

# Staging domain patterns (common CF Pages staging suffixes)
STAGING_SUFFIXES = [".pages.dev", ".workers.dev", ".netlify.app", ".vercel.app"]


def _is_staging_url(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return any(host.endswith(s) for s in STAGING_SUFFIXES)


def _contains_wp_artifact(url: str) -> str | None:
    """Return the matching pattern or None."""
    for pat in WP_ARTIFACT_PATTERNS:
        if re.search(pat, url, re.IGNORECASE):
            return pat
    return None


class MigrationAnalyzer(BaseAnalyzer):
    name = "migration"
    category = "migration"

    # ------------------------------------------------------------------ #
    # Per-page checks
    # ------------------------------------------------------------------ #
    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        issues: list[Issue] = []

        # Check 1: .php.html file-extension leftover in the URL itself
        if PHP_HTML_PATTERN.search(page.url):
            issues.append(Issue(
                category=self.category, check_id="php_html_extension",
                severity=Severity.ERROR,
                message=f"URL ends with .php.html — leftover from WP-to-static conversion",
                url=page.url,
                element=page.url,
            ))

        if not page.is_html or not page.html:
            return issues

        soup = BeautifulSoup(page.html, "html.parser")
        page_is_production = not _is_staging_url(page.url)

        # ---- canonical / OG / link href checks ----
        old_domain = config.old_domain.rstrip("/") if config.old_domain else ""

        # Check 2: canonical pointing to old WP domain
        canonical_tag = soup.find("link", rel=lambda r: r and "canonical" in r)
        if canonical_tag:
            canon_href = canonical_tag.get("href", "")
            if old_domain and canon_href.startswith(old_domain):
                issues.append(Issue(
                    category=self.category, check_id="canonical_old_domain",
                    severity=Severity.ERROR,
                    message=f"Canonical URL points to old WordPress domain: {canon_href}",
                    url=page.url, element=canon_href,
                ))
            # Check 3: canonical pointing to staging URL in production
            if page_is_production and _is_staging_url(canon_href):
                issues.append(Issue(
                    category=self.category, check_id="canonical_staging_in_production",
                    severity=Severity.ERROR,
                    message=f"Canonical points to staging URL on production site: {canon_href}",
                    url=page.url, element=canon_href,
                ))

        # Check 4: OG URL pointing to old WP domain
        og_url_tag = soup.find("meta", property="og:url")
        if og_url_tag:
            og_url = og_url_tag.get("content", "")
            if old_domain and og_url.startswith(old_domain):
                issues.append(Issue(
                    category=self.category, check_id="og_url_old_domain",
                    severity=Severity.ERROR,
                    message=f"og:url points to old WordPress domain: {og_url}",
                    url=page.url, element=og_url,
                ))
            if page_is_production and _is_staging_url(og_url):
                issues.append(Issue(
                    category=self.category, check_id="og_url_staging_in_production",
                    severity=Severity.ERROR,
                    message=f"og:url points to staging URL on production site: {og_url}",
                    url=page.url, element=og_url,
                ))

        # ---- link href / script src / img src / anchor href checks ----
        # Check 5: WP artifact URLs in HTML attributes
        tag_attr_pairs = (
            [("a", "href"), ("link", "href"), ("script", "src"),
             ("img", "src"), ("form", "action"), ("iframe", "src")]
        )
        seen_artifacts: set[str] = set()
        for tag_name, attr in tag_attr_pairs:
            for tag in soup.find_all(tag_name, **{attr: True}):
                val = tag.get(attr, "").strip()
                if not val:
                    continue
                absolute = urljoin(page.url, val)
                pattern = _contains_wp_artifact(absolute)
                if pattern and absolute not in seen_artifacts:
                    seen_artifacts.add(absolute)
                    issues.append(Issue(
                        category=self.category, check_id="wp_artifact_url",
                        severity=Severity.ERROR,
                        message=f"HTML references a WordPress artifact path: {absolute}",
                        url=page.url, element=val,
                    ))

        # Check 6: WP query-parameter URLs in anchor hrefs
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if WP_QUERY_PARAMS.search(href):
                issues.append(Issue(
                    category=self.category, check_id="wp_query_param_url",
                    severity=Severity.WARNING,
                    message=f"Link uses WordPress query-parameter URL format: {href}",
                    url=page.url, element=href,
                ))

        # Check 7: Internal links pointing to old WP domain
        if old_domain:
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                if href.startswith(old_domain):
                    issues.append(Issue(
                        category=self.category, check_id="link_to_old_domain",
                        severity=Severity.ERROR,
                        message=f"Link points to old WordPress domain: {href}",
                        url=page.url, element=href,
                    ))

        # Check 8: Internal links pointing to staging URL in production
        if page_is_production:
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                if _is_staging_url(href):
                    issues.append(Issue(
                        category=self.category, check_id="link_to_staging",
                        severity=Severity.ERROR,
                        message=f"Production page links to staging URL: {href}",
                        url=page.url, element=href,
                    ))

        # Check 9: .php.html leftovers in anchor hrefs
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if PHP_HTML_PATTERN.search(href):
                issues.append(Issue(
                    category=self.category, check_id="php_html_link",
                    severity=Severity.WARNING,
                    message=f"Link contains .php.html extension leftover: {href}",
                    url=page.url, element=href,
                ))

        return issues

    # ------------------------------------------------------------------ #
    # Site-wide checks (robots.txt, sitemap)
    # ------------------------------------------------------------------ #
    def analyze_site(self, pages: list[PageData], config: ScanConfig) -> list[Issue]:
        issues: list[Issue] = []
        target = config.target.rstrip("/")

        # Build a map of URL → PageData for quick lookup
        url_map: dict[str, PageData] = {p.url: p for p in pages}
        url_map.update({p.url.rstrip("/"): p for p in pages})

        # Check 10: Missing robots.txt
        robots_url = f"{target}/robots.txt"
        robots_found = any(
            p.url.rstrip("/") == robots_url.rstrip("/") and p.status_code == 200
            for p in pages
        )
        if not robots_found:
            issues.append(Issue(
                category=self.category, check_id="missing_robots_txt",
                severity=Severity.WARNING,
                message="robots.txt not found or returned non-200",
                url=robots_url,
            ))

        # Check 11: Missing sitemap
        sitemap_urls = [
            f"{target}/sitemap.xml",
            f"{target}/sitemap_index.xml",
        ]
        sitemap_found = any(
            p.url.rstrip("/") in [s.rstrip("/") for s in sitemap_urls] and p.status_code == 200
            for p in pages
        )
        if not sitemap_found:
            issues.append(Issue(
                category=self.category, check_id="missing_sitemap",
                severity=Severity.WARNING,
                message="sitemap.xml not found in crawled pages",
                url=f"{target}/sitemap.xml",
            ))

        return issues

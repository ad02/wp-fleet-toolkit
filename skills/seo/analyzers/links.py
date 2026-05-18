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

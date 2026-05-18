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

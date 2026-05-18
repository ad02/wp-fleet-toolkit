from __future__ import annotations
from urllib.parse import urlparse, parse_qs
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
                   "fbclid", "gclid", "mc_cid", "mc_eid", "msclkid"}


class URLAnalyzer(BaseAnalyzer):
    name = "urls"
    category = "urls"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        issues: list[Issue] = []
        url = page.url
        parsed = urlparse(url)
        path = parsed.path

        # Spaces
        if " " in url or "%20" in url:
            issues.append(Issue(
                category=self.category, check_id="url_contains_space", severity=Severity.ERROR,
                message="URL contains spaces", url=url, auto_fixable=True,
                fix_description="Replace spaces with hyphens",
            ))

        # Double slashes in path
        if "//" in path:
            issues.append(Issue(
                category=self.category, check_id="url_double_slashes", severity=Severity.ERROR,
                message="URL path contains consecutive slashes", url=url, auto_fixable=True,
                fix_description="Remove duplicate slashes",
            ))

        # Uppercase in path
        if path != path.lower():
            issues.append(Issue(
                category=self.category, check_id="url_uppercase", severity=Severity.WARNING,
                message="URL path contains uppercase characters", url=url, auto_fixable=True,
                fix_description="Convert URL path to lowercase",
            ))

        # Underscores
        if "_" in path:
            issues.append(Issue(
                category=self.category, check_id="url_underscores", severity=Severity.OPPORTUNITY,
                message="URL uses underscores instead of hyphens", url=url,
            ))

        # Too long
        if len(url) > 115:
            issues.append(Issue(
                category=self.category, check_id="url_too_long", severity=Severity.OPPORTUNITY,
                message=f"URL is {len(url)} characters (recommended: under 115)", url=url,
            ))

        # Repetitive path
        segments = [s for s in path.split("/") if s]
        if len(segments) != len(set(segments)):
            issues.append(Issue(
                category=self.category, check_id="url_repetitive_path", severity=Severity.WARNING,
                message="URL path has repetitive segments", url=url,
            ))

        # Query parameters
        if parsed.query:
            params = parse_qs(parsed.query)
            tracking_found = set(params.keys()) & TRACKING_PARAMS
            if tracking_found:
                issues.append(Issue(
                    category=self.category, check_id="url_tracking_params", severity=Severity.WARNING,
                    message=f"URL contains tracking parameters: {', '.join(tracking_found)}",
                    url=url, auto_fixable=True,
                    fix_description="Remove tracking parameters from internal links",
                ))
            non_tracking = set(params.keys()) - TRACKING_PARAMS
            if non_tracking:
                issues.append(Issue(
                    category=self.category, check_id="url_has_params", severity=Severity.WARNING,
                    message=f"URL contains query parameters: {', '.join(non_tracking)}",
                    url=url,
                ))

        # Deep URL (> 4 levels)
        if len(segments) > 4:
            issues.append(Issue(
                category=self.category, check_id="url_deep", severity=Severity.OPPORTUNITY,
                message=f"URL depth is {len(segments)} levels (recommended: 4 or fewer)", url=url,
            ))

        return issues

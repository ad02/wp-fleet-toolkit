from __future__ import annotations
import re
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

SOFT_404_PATTERNS = [
    re.compile(r"page\s+not\s+found", re.IGNORECASE),
    re.compile(r"404\s+error", re.IGNORECASE),
    re.compile(r"not\s+found", re.IGNORECASE),
    re.compile(r"no\s+longer\s+exists", re.IGNORECASE),
    re.compile(r"does\s*n.t\s+exist", re.IGNORECASE),
]


class ResponseAnalyzer(BaseAnalyzer):
    name = "response"
    category = "response"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        issues: list[Issue] = []
        url = page.url

        # No response
        if page.status_code == 0:
            issues.append(Issue(
                category=self.category, check_id="no_response", severity=Severity.ERROR,
                message="Page returned no response (timeout or connection error)", url=url,
            ))
            return issues

        # 4XX errors
        if 400 <= page.status_code < 500:
            issues.append(Issue(
                category=self.category, check_id="internal_4xx", severity=Severity.ERROR,
                message=f"Page returns {page.status_code}", url=url,
            ))

        # 5XX errors
        if 500 <= page.status_code < 600:
            issues.append(Issue(
                category=self.category, check_id="internal_5xx", severity=Severity.ERROR,
                message=f"Page returns {page.status_code} server error", url=url,
            ))

        # Redirect detected
        if page.redirect_chain and len(page.redirect_chain) >= 1:
            issues.append(Issue(
                category=self.category, check_id="internal_redirect", severity=Severity.WARNING,
                message=f"Page redirected ({len(page.redirect_chain)} hop(s)): {' → '.join(page.redirect_chain)}",
                url=url,
            ))

        # Redirect chain (2+ hops)
        if page.redirect_chain and len(page.redirect_chain) >= 2:
            issues.append(Issue(
                category=self.category, check_id="redirect_chain", severity=Severity.WARNING,
                message=f"Redirect chain with {len(page.redirect_chain)} hops",
                url=url, element=" → ".join(page.redirect_chain),
            ))

        # Slow response
        if page.response_time_ms > 2000:
            issues.append(Issue(
                category=self.category, check_id="slow_response", severity=Severity.WARNING,
                message=f"Slow response: {page.response_time_ms}ms (threshold: 2000ms)", url=url,
            ))

        # Soft 404 detection
        if page.status_code == 200 and page.is_html and page.html:
            text = re.sub(r"<[^>]+>", " ", page.html[:5000])
            for pattern in SOFT_404_PATTERNS:
                if pattern.search(text):
                    issues.append(Issue(
                        category=self.category, check_id="soft_404", severity=Severity.WARNING,
                        message="Page returns 200 but content suggests a 404 (soft 404)",
                        url=url, element=pattern.pattern,
                    ))
                    break

        return issues

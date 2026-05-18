# skills/seo/fixers/html_fixer.py
"""
Safe auto-fixes applied to local HTML files.

Fixes implemented:
1. Add missing <meta name="robots" content="index, follow">
2. Fix relative canonical URLs to absolute
3. Add missing rel="noopener" to external target="_blank" links
4. Fix HTTP image src to HTTPS
5. Remove tracking params from internal links
"""
from __future__ import annotations
import re
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode, urljoin
from bs4 import BeautifulSoup
from skills.seo.fixers.base import BaseFixer
from skills.seo.models import Issue, FixResult

# Tracking params to strip from internal links
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term",
    "utm_content", "fbclid", "gclid", "mc_cid", "mc_eid",
    "_ga", "_gl", "msclkid",
}

FIXABLE_CHECK_IDS = {
    "missing_robots_directive",
    "relative_canonical",
    "missing_noopener",
    "image_http_src",
    "tracking_params_internal",
}


class HtmlFixer(BaseFixer):
    name = "html_fixer"

    def __init__(self, target: str = ""):
        self.target = target.rstrip("/") if target else ""

    def can_fix(self, issue: Issue) -> bool:
        return issue.auto_fixable and issue.check_id in FIXABLE_CHECK_IDS

    def fix(self, file_path: str, html: str, issue: Issue) -> tuple[str, FixResult | None]:
        if issue.check_id == "missing_robots_directive":
            return self._add_robots_meta(file_path, html, issue)
        if issue.check_id == "relative_canonical":
            return self._fix_relative_canonical(file_path, html, issue)
        if issue.check_id == "missing_noopener":
            return self._add_noopener(file_path, html, issue)
        if issue.check_id == "image_http_src":
            return self._fix_http_image(file_path, html, issue)
        if issue.check_id == "tracking_params_internal":
            return self._strip_tracking_params(file_path, html, issue)
        return html, None

    # ----------------------------------------------------------
    # Fix 1: Add missing robots meta tag
    # ----------------------------------------------------------
    def _add_robots_meta(self, file_path: str, html: str, issue: Issue) -> tuple[str, FixResult | None]:
        soup = BeautifulSoup(html, "html.parser")
        # Skip if already present
        existing = soup.find("meta", attrs={"name": re.compile(r"^robots$", re.I)})
        if existing:
            return html, None
        head = soup.find("head")
        if not head:
            return html, None
        new_tag = soup.new_tag("meta", attrs={"name": "robots", "content": "index, follow"})
        head.insert(0, new_tag)
        return str(soup), FixResult(
            file_path=file_path,
            fix_id="missing_robots_directive",
            description='Added <meta name="robots" content="index, follow">',
            old_value="(missing)",
            new_value='<meta name="robots" content="index, follow">',
        )

    # ----------------------------------------------------------
    # Fix 2: Fix relative canonical to absolute
    # ----------------------------------------------------------
    def _fix_relative_canonical(self, file_path: str, html: str, issue: Issue) -> tuple[str, FixResult | None]:
        soup = BeautifulSoup(html, "html.parser")
        canon = soup.find("link", rel=lambda r: r and "canonical" in r)
        if not canon:
            return html, None
        href = canon.get("href", "")
        if not href or href.startswith(("http://", "https://")):
            return html, None
        if not self.target:
            return html, None
        absolute = urljoin(self.target + "/", href.lstrip("/"))
        old_href = href
        canon["href"] = absolute
        return str(soup), FixResult(
            file_path=file_path,
            fix_id="relative_canonical",
            description=f"Fixed relative canonical to absolute URL",
            old_value=old_href,
            new_value=absolute,
        )

    # ----------------------------------------------------------
    # Fix 3: Add rel="noopener" to target="_blank" links
    # ----------------------------------------------------------
    def _add_noopener(self, file_path: str, html: str, issue: Issue) -> tuple[str, FixResult | None]:
        soup = BeautifulSoup(html, "html.parser")
        changed = False
        for a in soup.find_all("a", target="_blank"):
            rel = a.get("rel", [])
            if isinstance(rel, str):
                rel = rel.split()
            if "noopener" not in rel:
                rel_new = list(rel) + ["noopener"]
                if "noreferrer" not in rel_new:
                    rel_new.append("noreferrer")
                a["rel"] = " ".join(rel_new)
                changed = True
        if not changed:
            return html, None
        return str(soup), FixResult(
            file_path=file_path,
            fix_id="missing_noopener",
            description='Added rel="noopener noreferrer" to all target="_blank" links',
            old_value="target=\"_blank\" without noopener",
            new_value='rel="noopener noreferrer"',
        )

    # ----------------------------------------------------------
    # Fix 4: Fix HTTP image src to HTTPS
    # ----------------------------------------------------------
    def _fix_http_image(self, file_path: str, html: str, issue: Issue) -> tuple[str, FixResult | None]:
        soup = BeautifulSoup(html, "html.parser")
        changed = False
        for img in soup.find_all("img", src=True):
            src = img["src"]
            if src.startswith("http://"):
                img["src"] = src.replace("http://", "https://", 1)
                changed = True
        # Also fix srcset
        for img in soup.find_all("img", srcset=True):
            srcset = img["srcset"]
            if "http://" in srcset:
                img["srcset"] = srcset.replace("http://", "https://")
                changed = True
        if not changed:
            return html, None
        return str(soup), FixResult(
            file_path=file_path,
            fix_id="image_http_src",
            description="Fixed HTTP image src(s) to HTTPS",
            old_value="http://...",
            new_value="https://...",
        )

    # ----------------------------------------------------------
    # Fix 5: Remove tracking params from internal links
    # ----------------------------------------------------------
    def _strip_tracking_params(self, file_path: str, html: str, issue: Issue) -> tuple[str, FixResult | None]:
        if not self.target:
            return html, None
        target_host = urlparse(self.target).netloc.lower()
        soup = BeautifulSoup(html, "html.parser")
        changed = False
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            parsed = urlparse(href)
            # Only touch internal links (same host, or relative)
            if parsed.netloc and parsed.netloc.lower() != target_host:
                continue
            if not parsed.query:
                continue
            params = parse_qs(parsed.query, keep_blank_values=True)
            filtered = {k: v for k, v in params.items() if k.lower() not in TRACKING_PARAMS}
            if len(filtered) == len(params):
                continue  # Nothing to strip
            new_query = urlencode(filtered, doseq=True)
            new_parsed = parsed._replace(query=new_query)
            a["href"] = urlunparse(new_parsed)
            changed = True
        if not changed:
            return html, None
        return str(soup), FixResult(
            file_path=file_path,
            fix_id="tracking_params_internal",
            description="Removed tracking parameters from internal links",
            old_value="?utm_source=...",
            new_value="(tracking params removed)",
        )

    # ----------------------------------------------------------
    # Batch-fix: apply ALL fixable issues to an HTML string
    # ----------------------------------------------------------
    def fix_all(self, file_path: str, html: str, issues: list[Issue]) -> tuple[str, list[FixResult]]:
        """Apply all auto-fixable issues to the HTML. Returns (modified_html, applied_fixes)."""
        results: list[FixResult] = []
        current_html = html
        for issue in issues:
            if self.can_fix(issue):
                current_html, result = self.fix(file_path, current_html, issue)
                if result:
                    results.append(result)
        return current_html, results

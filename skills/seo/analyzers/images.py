# skills/seo/analyzers/images.py
from __future__ import annotations
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity

NONDESCRIPTIVE_ALT = {"image", "photo", "picture", "img", "pic", "icon", "logo",
                      "banner", "thumbnail", "untitled", "screenshot"}


class ImageAnalyzer(BaseAnalyzer):
    name = "images"
    category = "images"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        if not page.is_html or not page.html:
            return []
        issues: list[Issue] = []
        soup = BeautifulSoup(page.html, "html.parser")
        url = page.url

        for img in soup.find_all("img"):
            src = img.get("src", "")
            alt = img.get("alt")

            # Missing alt attribute entirely
            if alt is None:
                issues.append(Issue(
                    category=self.category, check_id="missing_alt_attribute", severity=Severity.ERROR,
                    message="Image missing alt attribute", url=url,
                    element=src, auto_fixable=True,
                    fix_description='Add alt="" attribute (mark as decorative or add description)',
                ))
                continue

            # Empty alt text (on non-decorative images — heuristic: has src, not a spacer)
            role = img.get("role", "")
            is_decorative = role == "presentation" or "spacer" in src.lower() or "pixel" in src.lower()
            if alt == "" and not is_decorative:
                issues.append(Issue(
                    category=self.category, check_id="empty_alt_text", severity=Severity.WARNING,
                    message="Image has empty alt text (may need description)", url=url,
                    element=src,
                ))

            # Alt text too long
            if alt and len(alt) > 100:
                issues.append(Issue(
                    category=self.category, check_id="alt_too_long", severity=Severity.WARNING,
                    message=f"Alt text is {len(alt)} chars (recommended: ≤100)", url=url,
                    element=alt[:80] + "...",
                ))

            # Non-descriptive alt text
            if alt and alt.lower().strip().rstrip(".") in NONDESCRIPTIVE_ALT:
                issues.append(Issue(
                    category=self.category, check_id="nondescriptive_alt", severity=Severity.WARNING,
                    message=f"Non-descriptive alt text: '{alt}'", url=url, element=src,
                ))

            # Alt text looks like a filename
            if alt and ("." in alt and alt.split(".")[-1].lower() in ("jpg", "jpeg", "png", "gif", "webp", "svg")):
                issues.append(Issue(
                    category=self.category, check_id="nondescriptive_alt", severity=Severity.WARNING,
                    message=f"Alt text appears to be a filename: '{alt}'", url=url, element=src,
                ))

            # Missing dimensions (width/height)
            has_width = img.get("width") is not None
            has_height = img.get("height") is not None
            if not (has_width and has_height):
                issues.append(Issue(
                    category=self.category, check_id="missing_dimensions", severity=Severity.WARNING,
                    message="Image missing width/height attributes (causes CLS)", url=url,
                    element=src,
                ))

            # HTTP image on HTTPS page
            if src.startswith("http://"):
                issues.append(Issue(
                    category=self.category, check_id="image_http_src", severity=Severity.ERROR,
                    message="Image loaded over HTTP on HTTPS page (mixed content)", url=url,
                    element=src, auto_fixable=True,
                    fix_description="Change http:// to https://",
                ))

        return issues

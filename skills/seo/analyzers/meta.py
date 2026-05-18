from __future__ import annotations
from bs4 import BeautifulSoup
from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.models import Issue, PageData, ScanConfig, Severity


class MetaAnalyzer(BaseAnalyzer):
    name = "meta"
    category = "meta"

    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        if not page.is_html or not page.html:
            return []
        issues: list[Issue] = []
        soup = BeautifulSoup(page.html, "html.parser")
        url = page.url

        # --- TITLES ---
        titles = soup.find_all("title")
        if not titles:
            issues.append(Issue(
                category=self.category, check_id="missing_title", severity=Severity.ERROR,
                message="Page is missing a <title> tag", url=url,
            ))
        elif len(titles) > 1:
            issues.append(Issue(
                category=self.category, check_id="multiple_titles", severity=Severity.ERROR,
                message=f"Page has {len(titles)} <title> tags", url=url,
            ))

        title_text = titles[0].get_text(strip=True) if titles else ""
        if title_text:
            if len(title_text) > 60:
                issues.append(Issue(
                    category=self.category, check_id="title_too_long", severity=Severity.WARNING,
                    message=f"Title is {len(title_text)} chars (recommended: ≤60)", url=url,
                    element=title_text,
                ))
            if len(title_text) < 30:
                issues.append(Issue(
                    category=self.category, check_id="title_too_short", severity=Severity.WARNING,
                    message=f"Title is {len(title_text)} chars (recommended: ≥30)", url=url,
                    element=title_text,
                ))

        # --- META DESCRIPTIONS ---
        descs = soup.find_all("meta", attrs={"name": "description"})
        if not descs:
            issues.append(Issue(
                category=self.category, check_id="missing_meta_description", severity=Severity.WARNING,
                message="Page is missing a meta description", url=url,
            ))
        elif len(descs) > 1:
            issues.append(Issue(
                category=self.category, check_id="multiple_meta_descriptions", severity=Severity.ERROR,
                message=f"Page has {len(descs)} meta descriptions", url=url,
            ))

        if descs:
            desc_text = descs[0].get("content", "")
            if len(desc_text) > 155:
                issues.append(Issue(
                    category=self.category, check_id="meta_desc_too_long", severity=Severity.WARNING,
                    message=f"Meta description is {len(desc_text)} chars (recommended: ≤155)",
                    url=url, element=desc_text,
                ))
            if desc_text and len(desc_text) < 70:
                issues.append(Issue(
                    category=self.category, check_id="meta_desc_too_short", severity=Severity.WARNING,
                    message=f"Meta description is {len(desc_text)} chars (recommended: ≥70)",
                    url=url, element=desc_text,
                ))

        # --- HEADINGS ---
        h1s = soup.find_all("h1")
        if not h1s:
            issues.append(Issue(
                category=self.category, check_id="missing_h1", severity=Severity.ERROR,
                message="Page has no H1 tag", url=url,
            ))
        elif len(h1s) > 1:
            issues.append(Issue(
                category=self.category, check_id="multiple_h1", severity=Severity.WARNING,
                message=f"Page has {len(h1s)} H1 tags", url=url,
                element=" | ".join(h.get_text(strip=True) for h in h1s),
            ))

        h1_text = h1s[0].get_text(strip=True) if h1s else ""
        if h1_text and len(h1_text) > 70:
            issues.append(Issue(
                category=self.category, check_id="h1_too_long", severity=Severity.WARNING,
                message=f"H1 is {len(h1_text)} chars (recommended: ≤70)", url=url, element=h1_text,
            ))

        # Title same as H1
        if title_text and h1_text and title_text.strip().lower() == h1_text.strip().lower():
            issues.append(Issue(
                category=self.category, check_id="title_same_as_h1", severity=Severity.WARNING,
                message="Title tag is identical to H1", url=url, element=title_text,
            ))

        # Non-sequential headings
        all_headings = soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
        prev_level = 0
        for heading in all_headings:
            level = int(heading.name[1])
            if prev_level > 0 and level > prev_level + 1:
                issues.append(Issue(
                    category=self.category, check_id="non_sequential_headings", severity=Severity.WARNING,
                    message=f"Heading jumps from H{prev_level} to H{level}", url=url,
                    element=heading.get_text(strip=True),
                ))
                break
            prev_level = level

        # Empty headings
        for heading in all_headings:
            if not heading.get_text(strip=True):
                issues.append(Issue(
                    category=self.category, check_id="empty_heading", severity=Severity.WARNING,
                    message=f"Empty {heading.name.upper()} tag", url=url,
                ))

        return issues

    def analyze_site(self, pages: list[PageData], config: ScanConfig) -> list[Issue]:
        """Check for duplicate titles, descriptions, H1s across pages."""
        issues: list[Issue] = []
        titles: dict[str, list[str]] = {}
        descriptions: dict[str, list[str]] = {}

        for page in pages:
            if not page.is_html or not page.html or page.status_code != 200:
                continue
            soup = BeautifulSoup(page.html, "html.parser")

            title_tag = soup.find("title")
            if title_tag:
                text = title_tag.get_text(strip=True)
                if text:
                    titles.setdefault(text, []).append(page.url)

            desc_tag = soup.find("meta", attrs={"name": "description"})
            if desc_tag:
                text = desc_tag.get("content", "").strip()
                if text:
                    descriptions.setdefault(text, []).append(page.url)

        for text, urls in titles.items():
            if len(urls) > 1:
                issues.append(Issue(
                    category=self.category, check_id="duplicate_titles", severity=Severity.WARNING,
                    message=f"Duplicate title found on {len(urls)} pages",
                    url=urls[0], element=f"{text} — also on: {', '.join(urls[1:])}",
                ))

        for text, urls in descriptions.items():
            if len(urls) > 1:
                issues.append(Issue(
                    category=self.category, check_id="duplicate_meta_descriptions", severity=Severity.WARNING,
                    message=f"Duplicate meta description on {len(urls)} pages",
                    url=urls[0], element=f"{text[:80]}... — also on: {', '.join(urls[1:])}",
                ))

        return issues

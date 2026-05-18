# skills/seo/scanner.py
"""
Main SEO Scanner orchestrator.

Pipeline: ScanConfig → Crawler → Analyzers (per-page + site-wide) → Fixers → ScanResult
"""
from __future__ import annotations
import asyncio
import time
from skills.seo.models import ScanConfig, ScanResult, PageData
from skills.seo.crawler import Crawler
from skills.seo.analyzers import ALL_ANALYZERS
from skills.seo.fixers import ALL_FIXERS
from skills.seo.fixers.html_fixer import HtmlFixer

try:
    from core.logger import get_logger
    log = get_logger("seo.scanner")
except ImportError:
    import logging
    log = logging.getLogger("seo.scanner")


class Scanner:
    """
    Orchestrates the full SEO scan pipeline.

    Usage:
        config = ScanConfig(target="https://example.com", old_domain="https://old.example.com")
        scanner = Scanner(config)
        result = asyncio.run(scanner.scan())
    """

    def __init__(self, config: ScanConfig):
        self.config = config
        # Instantiate all analyzers
        self._analyzers = [cls() for cls in ALL_ANALYZERS]
        # Instantiate fixers
        self._fixers = [
            cls(target=config.target) if cls is HtmlFixer else cls()  # type: ignore[call-arg]
            for cls in ALL_FIXERS
        ]

    # ----------------------------------------------------------
    # Main entry point
    # ----------------------------------------------------------
    async def scan(self, pages: list[PageData] | None = None) -> ScanResult:
        """
        Run the full scan pipeline.

        Args:
            pages: Optional pre-crawled pages (skip HTTP crawl). Used in tests.

        Returns:
            ScanResult with all issues and (optional) fixes.
        """
        start = time.monotonic()
        result = ScanResult(target=self.config.target)

        # Step 1: Crawl (or use pre-supplied pages)
        if pages is None:
            log.info(f"Starting crawl of {self.config.target}")
            crawler = Crawler(self.config)
            pages = await crawler.crawl()
        result.pages_crawled = len(pages)
        log.info(f"Crawled {len(pages)} pages")

        # Step 2: Per-page analysis
        for page in pages:
            for analyzer in self._analyzers:
                try:
                    page_issues = analyzer.analyze_page(page, self.config)
                    result.issues.extend(page_issues)
                except Exception as exc:
                    log.warning(f"Analyzer {analyzer.name} failed on {page.url}: {exc}")

        # Step 3: Site-wide analysis (cross-page checks)
        for analyzer in self._analyzers:
            try:
                site_issues = analyzer.analyze_site(pages, self.config)
                result.issues.extend(site_issues)
            except Exception as exc:
                log.warning(f"Site analyzer {analyzer.name} failed: {exc}")

        log.info(f"Found {len(result.issues)} issues total")

        # Step 4: Auto-fix local HTML files (if local_dir is configured)
        if self.config.local_dir and self._fixers:
            result.fixes_applied = self._apply_fixes(pages, result)

        result.duration_s = round(time.monotonic() - start, 2)
        return result

    # ----------------------------------------------------------
    # Fix application
    # ----------------------------------------------------------
    def _apply_fixes(self, pages: list[PageData], result: ScanResult) -> list:
        """Apply auto-fixers to local HTML files. Returns list of FixResult."""
        import os
        from pathlib import Path

        local_dir = Path(self.config.local_dir)
        all_fix_results = []

        # Group issues by URL
        issues_by_url: dict[str, list] = {}
        for issue in result.issues:
            issues_by_url.setdefault(issue.url, []).append(issue)

        for page in pages:
            if not page.is_html:
                continue
            # Derive local file path from URL
            url_path = page.url.replace(self.config.target.rstrip("/"), "").lstrip("/")
            if not url_path or url_path.endswith("/"):
                url_path = url_path + "index.html"
            local_path = local_dir / url_path

            if not local_path.exists():
                continue

            try:
                original_html = local_path.read_text(encoding="utf-8")
            except Exception as exc:
                log.warning(f"Could not read {local_path}: {exc}")
                continue

            page_issues = issues_by_url.get(page.url, [])
            if not page_issues:
                continue

            # Apply all fixers in sequence
            current_html = original_html
            for fixer in self._fixers:
                if hasattr(fixer, "fix_all"):
                    current_html, fixes = fixer.fix_all(str(local_path), current_html, page_issues)
                    all_fix_results.extend(fixes)

            # Write back only if changed
            if current_html != original_html:
                try:
                    local_path.write_text(current_html, encoding="utf-8")
                    log.info(f"Fixed {local_path}")
                except Exception as exc:
                    log.warning(f"Could not write {local_path}: {exc}")

        return all_fix_results

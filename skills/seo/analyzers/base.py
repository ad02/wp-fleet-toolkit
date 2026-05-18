from __future__ import annotations
from abc import ABC, abstractmethod
from skills.seo.models import Issue, PageData, ScanConfig


class BaseAnalyzer(ABC):
    """Base class for all SEO analyzers."""
    name: str = ""
    category: str = ""

    @abstractmethod
    def analyze_page(self, page: PageData, config: ScanConfig) -> list[Issue]:
        """Analyze a single page, return issues found."""
        pass

    def analyze_site(self, pages: list[PageData], config: ScanConfig) -> list[Issue]:
        """Analyze cross-page issues (duplicates, orphans, etc). Override if needed."""
        return []

from __future__ import annotations
from abc import ABC, abstractmethod
from skills.seo.models import Issue, FixResult


class BaseFixer(ABC):
    """Base class for auto-fixers that modify local HTML files."""
    name: str = ""

    @abstractmethod
    def can_fix(self, issue: Issue) -> bool:
        """Return True if this fixer handles the given issue."""
        pass

    @abstractmethod
    def fix(self, file_path: str, html: str, issue: Issue) -> tuple[str, FixResult | None]:
        """Apply fix to HTML content. Return (modified_html, fix_result) or (html, None) if no change."""
        pass

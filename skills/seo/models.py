from __future__ import annotations
from enum import Enum
from pydantic import BaseModel, Field
from datetime import datetime


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    OPPORTUNITY = "opportunity"
    INFO = "info"


class Issue(BaseModel):
    category: str
    check_id: str
    severity: Severity
    message: str
    url: str
    element: str = ""
    auto_fixable: bool = False
    fix_description: str = ""


class PageData(BaseModel):
    url: str
    status_code: int
    content_type: str = ""
    response_time_ms: int = 0
    html: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    redirect_chain: list[str] = Field(default_factory=list)
    final_url: str = ""

    @property
    def is_html(self) -> bool:
        return "text/html" in self.content_type


class ScanConfig(BaseModel):
    target: str
    old_domain: str = ""
    max_pages: int = 500
    timeout_s: int = 30
    follow_external: bool = False
    check_images: bool = True
    concurrent_requests: int = 10
    local_dir: str = ""  # Path to local HTML files for auto-fixing
    user_agent: str = "Fleet-SEO-Scanner/1.0"


class FixResult(BaseModel):
    file_path: str
    fix_id: str
    description: str
    old_value: str = ""
    new_value: str = ""


class ScanResult(BaseModel):
    target: str
    scan_date: datetime = Field(default_factory=datetime.now)
    pages_crawled: int = 0
    issues: list[Issue] = Field(default_factory=list)
    fixes_applied: list[FixResult] = Field(default_factory=list)
    duration_s: float = 0.0

    def summary(self) -> dict:
        by_severity = {}
        by_category: dict[str, int] = {}
        for issue in self.issues:
            by_severity[issue.severity.value] = by_severity.get(issue.severity.value, 0) + 1
            by_category[issue.category] = by_category.get(issue.category, 0) + 1
        return {
            "total_issues": len(self.issues),
            "errors": by_severity.get("error", 0),
            "warnings": by_severity.get("warning", 0),
            "opportunities": by_severity.get("opportunity", 0),
            "by_category": by_category,
            "auto_fixable": sum(1 for i in self.issues if i.auto_fixable),
            "pages_crawled": self.pages_crawled,
        }

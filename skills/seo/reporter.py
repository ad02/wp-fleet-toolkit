# skills/seo/reporter.py
"""
Report generation for SEO scan results.

Outputs:
- JSON report (ScanResult.model_dump())
- Text summary (console-friendly)
- HTML report via Jinja2 (if template available)
"""
from __future__ import annotations
import json
from pathlib import Path
from skills.seo.models import ScanResult, Severity


class Reporter:
    """Generates reports from a ScanResult."""

    def __init__(self, result: ScanResult):
        self.result = result

    # ----------------------------------------------------------
    # JSON report
    # ----------------------------------------------------------
    def to_json(self, indent: int = 2) -> str:
        """Return full scan result as a JSON string."""
        data = self.result.model_dump(mode="json")
        return json.dumps(data, indent=indent, default=str)

    def save_json(self, path: str | Path) -> Path:
        """Write JSON report to disk and return the path."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_json(), encoding="utf-8")
        return out

    # ----------------------------------------------------------
    # Text summary
    # ----------------------------------------------------------
    def to_text(self) -> str:
        """Return a human-readable text summary."""
        r = self.result
        s = r.summary()
        lines: list[str] = [
            "=" * 60,
            f"SEO Scan Report — {r.target}",
            f"Scanned: {r.scan_date.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Duration: {r.duration_s}s  |  Pages crawled: {s['pages_crawled']}",
            "=" * 60,
            f"Total issues : {s['total_issues']}",
            f"  Errors     : {s['errors']}",
            f"  Warnings   : {s['warnings']}",
            f"  Opportun.  : {s['opportunities']}",
            f"  Auto-fix   : {s['auto_fixable']}",
            "",
            "Issues by category:",
        ]
        for cat, count in sorted(s["by_category"].items(), key=lambda x: -x[1]):
            lines.append(f"  {cat:<20} {count:>4}")

        if r.fixes_applied:
            lines.append("")
            lines.append(f"Fixes applied: {len(r.fixes_applied)}")
            for fix in r.fixes_applied:
                lines.append(f"  [{fix.fix_id}] {fix.description} — {fix.file_path}")

        lines.append("=" * 60)
        return "\n".join(lines)

    def print_summary(self) -> None:
        """Print text summary to stdout."""
        print(self.to_text())

    # ----------------------------------------------------------
    # Detailed issue list (text)
    # ----------------------------------------------------------
    def to_issues_text(self, severity_filter: str | None = None) -> str:
        """Return a detailed list of issues, optionally filtered by severity."""
        issues = self.result.issues
        if severity_filter:
            issues = [i for i in issues if i.severity.value == severity_filter]

        if not issues:
            return "No issues found.\n"

        lines: list[str] = []
        for issue in issues:
            sev = issue.severity.value.upper()
            lines.append(f"[{sev}] {issue.check_id} — {issue.url}")
            lines.append(f"       {issue.message}")
            if issue.element:
                lines.append(f"       Element: {issue.element[:120]}")
            if issue.auto_fixable:
                lines.append(f"       Fix: {issue.fix_description}")
            lines.append("")
        return "\n".join(lines)

    # ----------------------------------------------------------
    # HTML report (Jinja2)
    # ----------------------------------------------------------
    def to_html(self) -> str:
        """Render an HTML report. Falls back to plain text if Jinja2 unavailable."""
        template_path = Path(__file__).parent / "templates" / "report.html"
        try:
            from jinja2 import Environment, FileSystemLoader, select_autoescape
            env = Environment(
                loader=FileSystemLoader(str(template_path.parent)),
                autoescape=select_autoescape(["html"]),
            )
            template = env.get_template("report.html")
            return template.render(
                result=self.result,
                summary=self.result.summary(),
                severity=Severity,
                issues_by_severity=self._group_by_severity(),
                issues_by_category=self._group_by_category(),
            )
        except (ImportError, Exception):
            # Fall back to minimal HTML if Jinja2 or template not available
            return self._minimal_html()

    def save_html(self, path: str | Path) -> Path:
        """Write HTML report to disk and return the path."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_html(), encoding="utf-8")
        return out

    # ----------------------------------------------------------
    # Helpers
    # ----------------------------------------------------------
    def _group_by_severity(self) -> dict[str, list]:
        groups: dict[str, list] = {s.value: [] for s in Severity}
        for issue in self.result.issues:
            groups[issue.severity.value].append(issue)
        return groups

    def _group_by_category(self) -> dict[str, list]:
        groups: dict[str, list] = {}
        for issue in self.result.issues:
            groups.setdefault(issue.category, []).append(issue)
        return groups

    def _minimal_html(self) -> str:
        s = self.result.summary()
        rows = ""
        for issue in self.result.issues:
            rows += (
                f"<tr><td>{issue.severity.value}</td>"
                f"<td>{issue.category}</td>"
                f"<td>{issue.check_id}</td>"
                f"<td>{issue.url}</td>"
                f"<td>{issue.message}</td></tr>\n"
            )
        return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>SEO Report — {self.result.target}</title>
<style>body{{font-family:sans-serif;margin:2rem}}table{{border-collapse:collapse;width:100%}}
th,td{{border:1px solid #ccc;padding:6px 10px;text-align:left}}
th{{background:#f0f0f0}}</style></head>
<body>
<h1>SEO Scan Report</h1>
<p><strong>Target:</strong> {self.result.target}</p>
<p><strong>Pages crawled:</strong> {s['pages_crawled']} &nbsp;
   <strong>Total issues:</strong> {s['total_issues']} &nbsp;
   <strong>Errors:</strong> {s['errors']} &nbsp;
   <strong>Warnings:</strong> {s['warnings']}</p>
<table>
<tr><th>Severity</th><th>Category</th><th>Check ID</th><th>URL</th><th>Message</th></tr>
{rows}
</table>
</body></html>"""

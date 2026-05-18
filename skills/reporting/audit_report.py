from datetime import datetime
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.reporting.renderer import ReportRenderer
from core.logger import get_logger

log = get_logger("reporting.audit_report")


class AuditReportSkill(BaseSkill):
    name = "reporting.audit_report"
    description = "Generate company-branded infrastructure audit report (HTML + PDF)"
    required_inputs = ["target"]
    optional_inputs = ["data"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        data = kwargs.get("data", {})

        report_data = {
            "report_date": datetime.now().strftime("%B %d, %Y"),
            "target": target,
            "summary": data.get("summary", f"Infrastructure audit for {target}. Run audit skills to populate with real data."),
            "sites_audited": data.get("sites_audited", 0),
            "checks_passed": data.get("checks_passed", 0),
            "issues_found": data.get("issues_found", 0),
            "compliance_pct": data.get("compliance_pct", 0),
            "checks": data.get("checks", []),
        }

        try:
            renderer = ReportRenderer()
            html = renderer.render_html("audit.html", report_data)
            filename = f"{target}-audit-{datetime.now().strftime('%Y-%m-%d')}"
            raw_paths = renderer.save(html, "data/reports", filename, pdf=False)
            paths = {
                "html_path": str(raw_paths["html"]) if "html" in raw_paths else None,
                "pdf_path": str(raw_paths["pdf"]) if "pdf" in raw_paths else None,
            }

            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={"paths": paths, "report_type": "audit", "target": target},
                message=f"Audit report saved: {paths.get('html_path', 'unknown')}",
            )
        except Exception as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Report generation failed: {e}",
                errors=[str(e)],
            )

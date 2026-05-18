from datetime import datetime
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.reporting.renderer import ReportRenderer
from core.logger import get_logger

log = get_logger("reporting.monthly_report")


class MonthlyReportSkill(BaseSkill):
    name = "reporting.monthly_report"
    description = "Generate company-branded monthly operations report (HTML + PDF)"
    required_inputs = ["target"]
    optional_inputs = ["month", "data"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        month = kwargs.get("month", datetime.now().strftime("%B %Y"))
        data = kwargs.get("data", {})

        # If no pre-gathered data, use defaults/placeholders
        report_data = {
            "report_date": month,
            "month": month,
            "summary": data.get("summary", f"Monthly operations report for {target}. Run infrastructure skills to populate with real data."),
            "total_installs": data.get("total_installs", 0),
            "total_zones": data.get("total_zones", 0),
            "account_count": data.get("account_count", 0),
            "compliance_pct": data.get("compliance_pct", 0),
            "critical_issues": data.get("critical_issues", 0),
            "drift_items": data.get("drift_items", []),
            "action_items": data.get("action_items", []),
        }

        try:
            renderer = ReportRenderer()
            html = renderer.render_html("monthly.html", report_data)
            filename = f"{target}-{datetime.now().strftime('%Y-%m')}-monthly"
            raw_paths = renderer.save(html, "data/reports", filename, pdf=False)
            paths = {
                "html_path": str(raw_paths["html"]) if "html" in raw_paths else None,
                "pdf_path": str(raw_paths["pdf"]) if "pdf" in raw_paths else None,
            }

            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={"paths": paths, "report_type": "monthly", "target": target, "month": month},
                message=f"Monthly report saved: {paths.get('html_path', 'unknown')}",
            )
        except Exception as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Report generation failed: {e}",
                errors=[str(e)],
            )

from datetime import datetime
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.reporting.renderer import ReportRenderer
from core.logger import get_logger

log = get_logger("reporting.performance_report")


class PerformanceReportSkill(BaseSkill):
    name = "reporting.performance_report"
    description = "Generate before/after performance comparison report (HTML + PDF)"
    required_inputs = ["target"]
    optional_inputs = ["data", "period"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        period = kwargs.get("period", "7 days")
        data = kwargs.get("data", {})

        report_data = {
            "report_date": datetime.now().strftime("%B %d, %Y"),
            "target": target,
            "period": period,
            "summary": data.get("summary", f"Performance comparison for {target} over {period}."),
            "metrics": data.get("metrics", []),
            "findings": data.get("findings", []),
        }

        try:
            renderer = ReportRenderer()
            html = renderer.render_html("performance.html", report_data)
            filename = f"{target}-performance-{datetime.now().strftime('%Y-%m-%d')}.html"
            saved = renderer.save(html, "data/reports", filename, pdf=False)
            html_path = saved.get("html", "")

            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={"paths": {"html_path": str(html_path)}, "report_type": "performance", "target": target},
                message=f"Performance report saved: {html_path}",
            )
        except Exception as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Report generation failed: {e}",
                errors=[str(e)],
            )

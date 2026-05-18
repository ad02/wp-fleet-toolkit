from datetime import datetime
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.reporting.renderer import ReportRenderer
from core.logger import get_logger

log = get_logger("reporting.executive_summary")


class ExecutiveSummarySkill(BaseSkill):
    name = "reporting.executive_summary"
    description = "Generate 1-page company-branded executive summary for clients"
    required_inputs = ["target"]
    optional_inputs = ["data"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        data = kwargs.get("data", {})

        report_data = {
            "report_date": datetime.now().strftime("%B %d, %Y"),
            "target": target,
            "summary": data.get("summary", f"Executive summary for {target}."),
            "kpis": data.get("kpis", []),
            "highlights": data.get("highlights", []),
            "action_items": data.get("action_items", []),
        }

        try:
            renderer = ReportRenderer()
            html = renderer.render_html("executive.html", report_data)
            filename = f"{target}-executive-{datetime.now().strftime('%Y-%m-%d')}.html"
            saved = renderer.save(html, "data/reports", filename, pdf=False)
            html_path = saved.get("html", "")

            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={"paths": {"html_path": str(html_path)}, "report_type": "executive", "target": target},
                message=f"Executive summary saved: {html_path}",
            )
        except Exception as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Report generation failed: {e}",
                errors=[str(e)],
            )

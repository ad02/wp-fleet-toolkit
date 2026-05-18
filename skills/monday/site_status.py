import os
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.monday.client import get_monday_client
from core.logger import get_logger

log = get_logger("monday.site_status")

STATUS_MAPPING = {
    "Working on it": "active",
    "Done": "active",
    "Notice to Cancel": "cancelling",
    "Cancelled": "cancelled",
    "Stuck": "issue",
}


class MondaySiteStatusSkill(BaseSkill):
    name = "monday.site_status"
    description = "Get site status from Monday.com (active, cancelling, cancelled)"
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]

        client = get_monday_client()
        if client is None:
            return SkillResult(
                status=SkillStatus.WARNING,
                data={"domain": target, "status": "unknown"},
                message="Monday.com API token not set — status unavailable",
            )

        board_id = os.environ.get("MONDAY_BOARD_ID", "0")

        query = """
        query ($boardId: [ID!]) {
          boards(ids: $boardId) {
            items_page(limit: 500) {
              items {
                name
                column_values {
                  id
                  text
                }
              }
            }
          }
        }
        """

        try:
            result = await client.query(query, variables={"boardId": [board_id]})
            items = (
                result.get("data", {})
                .get("boards", [{}])[0]
                .get("items_page", {})
                .get("items", [])
            )

            for item in items:
                cols = {c["id"]: c["text"] for c in item.get("column_values", [])}
                domain = cols.get("text0", "")
                if domain.lower() == target.lower():
                    raw_status = cols.get("status", "")
                    mapped_status = STATUS_MAPPING.get(raw_status, "unknown")
                    client_name = cols.get("text1", item.get("name", ""))
                    return SkillResult(
                        status=SkillStatus.SUCCESS,
                        data={
                            "domain": target,
                            "status": mapped_status,
                            "raw_status": raw_status,
                            "client_name": client_name,
                            "board_id": board_id,
                        },
                        message=f"{target}: {mapped_status}",
                    )

            return SkillResult(
                status=SkillStatus.WARNING,
                data={"domain": target, "status": "not_found"},
                message=f"{target} not found in Monday.com board",
            )

        except Exception as e:
            log.error(f"Monday.com query failed: {e}")
            return SkillResult(
                status=SkillStatus.WARNING,
                data={"domain": target, "status": "unknown"},
                message=f"Monday.com unavailable: {e}",
            )

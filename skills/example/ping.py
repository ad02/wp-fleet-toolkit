import httpx
from skills.base import BaseSkill, SkillResult, SkillStatus


class PingSkill(BaseSkill):
    name = "example.ping"
    description = "HTTP ping a website and return status code + response time"
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        url = f"https://{target}" if not target.startswith("http") else target

        try:
            async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
                resp = await client.get(url)
            status_code = resp.status_code
            elapsed = resp.elapsed.total_seconds() if resp.elapsed else 0

            if status_code >= 500:
                return SkillResult(
                    status=SkillStatus.WARNING,
                    data={"status_code": status_code, "response_time": elapsed, "url": url},
                    message=f"{target} returned {status_code}",
                )
            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={"status_code": status_code, "response_time": elapsed, "url": url},
                message=f"{target} is up ({status_code}, {elapsed:.2f}s)",
            )
        except httpx.HTTPError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"{target} is unreachable",
                errors=[str(e)],
                suggestions=["Check DNS", "Check if site is up"],
            )

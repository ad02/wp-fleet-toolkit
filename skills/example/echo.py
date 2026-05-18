from skills.base import BaseSkill, SkillResult, SkillStatus


class EchoSkill(BaseSkill):
    name = "example.echo"
    description = "Echo back all inputs — useful for testing agent orchestration"

    async def run(self, **kwargs) -> SkillResult:
        return SkillResult(
            status=SkillStatus.SUCCESS,
            data=dict(kwargs),
            message=f"Echoed {len(kwargs)} inputs",
        )

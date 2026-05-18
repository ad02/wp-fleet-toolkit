from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.wpengine.client import get_wpe_client
from core.errors import APIError
from core.logger import get_logger

log = get_logger("wpengine.cache_manage")


class CacheManageSkill(BaseSkill):
    name = "wpengine.cache_manage"
    description = "Purge all cache types for a WP Engine install"
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]

        try:
            client = get_wpe_client()
            install = await client.get_install_by_name(target)

            if install is None:
                return SkillResult(
                    status=SkillStatus.FAILURE,
                    message=f"Install '{target}' not found in WP Engine",
                    errors=[f"No install named '{target}' found"],
                )

            install_id = install["id"]
            log.info(f"Purging all cache for install '{target}' (id={install_id})")

            await client.post(f"/installs/{install_id}/purge_cache")

            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={"install": target, "install_id": install_id},
                message=f"{target}: cache purged successfully",
            )

        except APIError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Cache purge failed for '{target}': {e}",
                errors=[str(e)],
            )

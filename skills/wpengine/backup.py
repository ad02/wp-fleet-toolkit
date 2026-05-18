from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.wpengine.client import get_wpe_client
from core.config import ToolkitConfig
from core.errors import APIError
from core.logger import get_logger

log = get_logger("wpengine.backup")


def _resolve_install_name(target: str, config: ToolkitConfig) -> str:
    """If target looks like a domain, resolve it to an install name via sites.json."""
    if "." in target:
        site = config.get_site(target)
        if site and site.get("wpe_install"):
            return site["wpe_install"]
    return target


class BackupSkill(BaseSkill):
    name = "wpengine.backup"
    description = "List or create WP Engine backups for an install"
    required_inputs = ["target"]
    optional_inputs = ["action"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        action = kwargs.get("action", "list")

        config = ToolkitConfig()
        install_name = _resolve_install_name(target, config)

        try:
            client = get_wpe_client()
            install = await client.get_install_by_name(install_name)
        except APIError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"WPE API error looking up install '{install_name}': {e}",
                errors=[str(e)],
            )

        if not install:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Install '{install_name}' not found in WP Engine",
                errors=[f"No install named '{install_name}' found"],
            )

        install_id = install["id"]

        try:
            if action == "create":
                log.info(f"Creating backup for install '{install_name}' ({install_id})")
                result_data = await client.post(
                    f"/installs/{install_id}/backups",
                    json={"description": "Fleet Ops backup"},
                )
                return SkillResult(
                    status=SkillStatus.SUCCESS,
                    data={"install": install_name, "backup": result_data},
                    message=f"{install_name}: backup created successfully",
                )
            else:
                # action == "list" (default)
                log.info(f"Listing backups for install '{install_name}' ({install_id})")
                result_data = await client.get(f"/installs/{install_id}/backups")
                backups = result_data.get("results", [])
                return SkillResult(
                    status=SkillStatus.SUCCESS,
                    data={"install": install_name, "backups": backups, "count": len(backups)},
                    message=f"{install_name}: found {len(backups)} backup(s)",
                )

        except APIError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Backup {action} failed for '{install_name}': {e}",
                errors=[str(e)],
            )

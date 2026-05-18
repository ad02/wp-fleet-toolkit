from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.wpengine.client import get_wpe_client
from core.config import ToolkitConfig
from core.logger import get_logger

log = get_logger("wpengine.install_info")


def _format_install(inst: dict) -> dict:
    return {
        "name": inst.get("name"),
        "environment": inst.get("environment"),
        "php_version": inst.get("php_version"),
        "primary_domain": inst.get("primary_domain"),
        "status": inst.get("status"),
        "account": inst.get("account", {}).get("id"),
    }


class InstallInfoSkill(BaseSkill):
    name = "wpengine.install_info"
    description = "List WP Engine installs for an account, a specific install, or all installs"
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        target = kwargs.get("target", "").strip()

        try:
            client = get_wpe_client()
            config = ToolkitConfig()

            # Account-based or "all" lookup: get installs via API
            if target == "all" or "account" in target:
                if target == "all":
                    installs = await client.get_installs()
                else:
                    # target is an account name — look up account id from config
                    account_cfg = config.get_account(target)
                    account_id = account_cfg.get("id") if account_cfg else None
                    installs = await client.get_installs(account_id=account_id or None)

                    # If no installs returned (likely because account_id is blank), filter
                    # client-side by cross-referencing sites.json install names
                    if not installs and account_id is None:
                        all_installs = await client.get_installs()
                        site_installs = {
                            s["wpe_install"]
                            for s in config.get_sites_by_account(target)
                            if s.get("wpe_install")
                        }
                        installs = [i for i in all_installs if i.get("name") in site_installs]

                formatted = [_format_install(i) for i in installs]
                return SkillResult(
                    status=SkillStatus.SUCCESS,
                    data={"installs": formatted, "count": len(formatted)},
                    message=f"Found {len(formatted)} install(s)"
                    + (f" for account '{target}'" if target != "all" else ""),
                )

            # Single install lookup by name
            install = await client.get_install_by_name(target)
            if install is None:
                return SkillResult(
                    status=SkillStatus.SUCCESS,
                    data={"installs": [], "count": 0},
                    message=f"No install found with name '{target}'",
                )

            formatted = [_format_install(install)]
            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={"installs": formatted, "count": 1},
                message=f"Found install '{target}'",
            )

        except Exception as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"install_info failed: {e}",
                errors=[str(e)],
            )

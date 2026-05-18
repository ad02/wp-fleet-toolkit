# skills/wpengine/plugin_audit.py
"""Plugin audit skill — compares installed plugins against standards from required-plugins.yml."""
import yaml
from pathlib import Path

from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.wordpress.mainwp_client import get_mainwp_client, _reset_client as _reset_mainwp
from core.logger import get_logger

log = get_logger("wpengine.plugin_audit")


def _is_active(value) -> bool:
    """Normalise active flag: 1, '1', True → active. 0, '0', False → inactive."""
    if isinstance(value, bool):
        return value
    try:
        return int(value) == 1
    except (ValueError, TypeError):
        return False


def _load_standards(base_dir: Path) -> dict:
    """Load required-plugins.yml from data/standards/."""
    standards_path = base_dir / "data" / "standards" / "required-plugins.yml"
    with open(standards_path, "r") as fh:
        return yaml.safe_load(fh)


class PluginAuditSkill(BaseSkill):
    name = "wpengine.plugin_audit"
    description = "Audit installed plugins against required/banned standards from required-plugins.yml"
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]

        # --- 1. Check MainWP configured ---
        client = get_mainwp_client()
        if client is None:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message="MainWP is not configured — set MAINWP_URL and MAINWP_API_KEY",
                errors=["MainWP client not configured"],
            )

        # --- 2. Fetch plugins ---
        log.info(f"Fetching plugins for target='{target}'")
        try:
            # target can be a site_id (int-like) or we fetch all plugins
            if str(target).isdigit():
                plugins = await client.get_site_plugins(int(target))
            else:
                plugins = await client.get_all_plugins()
        except Exception as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Failed to fetch plugins: {e}",
                errors=[str(e)],
            )

        # --- 3. Load standards ---
        try:
            base_dir = Path.cwd()
            standards = _load_standards(base_dir)
        except FileNotFoundError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"standards file not found: {e}",
                errors=[str(e)],
            )

        required = {p["slug"]: p for p in standards.get("required", [])}
        banned = {p["slug"]: p for p in standards.get("banned", [])}

        # --- 4. Build plugin index ---
        installed_slugs = {p["slug"]: p for p in plugins}

        # --- 5. Compare ---
        missing_required = []
        for slug, info in required.items():
            if slug not in installed_slugs:
                missing_required.append({"slug": slug, "name": info.get("name", slug), "category": info.get("category", "")})

        banned_installed = []
        for slug, info in banned.items():
            if slug in installed_slugs:
                plugin = installed_slugs[slug]
                banned_installed.append({
                    "slug": slug,
                    "name": plugin.get("name", slug),
                    "version": plugin.get("version", ""),
                    "reason": info.get("reason", ""),
                })

        deactivated = []
        for slug, plugin in installed_slugs.items():
            if not _is_active(plugin.get("active", 0)):
                deactivated.append({
                    "slug": slug,
                    "name": plugin.get("name", slug),
                    "version": plugin.get("version", ""),
                })

        non_standard = []
        for slug, plugin in installed_slugs.items():
            if slug not in required and slug not in banned:
                non_standard.append({
                    "slug": slug,
                    "name": plugin.get("name", slug),
                    "version": plugin.get("version", ""),
                    "active": _is_active(plugin.get("active", 0)),
                })

        # --- 6. Build result ---
        data = {
            "target": target,
            "plugin_count": len(plugins),
            "missing_required": missing_required,
            "banned_installed": banned_installed,
            "deactivated": deactivated,
            "non_standard": non_standard,
        }

        warnings = []
        if missing_required:
            slugs = ", ".join(p["slug"] for p in missing_required)
            warnings.append(f"Missing required plugins: {slugs}")
        if banned_installed:
            items = ", ".join(f"{p['slug']} ({p['reason']})" for p in banned_installed)
            warnings.append(f"Banned plugins installed: {items}")

        if warnings:
            status = SkillStatus.WARNING
            message = f"{target}: plugin audit issues — " + "; ".join(warnings)
        else:
            status = SkillStatus.SUCCESS
            message = f"{target}: all required plugins present, no banned plugins found ({len(plugins)} plugins audited)"

        return SkillResult(status=status, data=data, message=message)

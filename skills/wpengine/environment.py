import re
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.wpengine.client import get_wpe_client
from core.errors import APIError
from core.logger import get_logger

log = get_logger("wpengine.environment")

# Suffixes that indicate a non-production environment
_STAGING_SUFFIXES = ("stg", "staging", "dev", "development", "test")


def _base_name(install_name: str) -> str:
    """Strip staging/dev suffixes to get the canonical site base name.

    Examples:
        drjonesstg   → drjones
        drjones-stg  → drjones
        drjonesdev   → drjones
        drjones      → drjones
    """
    name = install_name.lower()
    # Try dash/underscore-separated suffix first (e.g. "drjones-stg")
    for suffix in _STAGING_SUFFIXES:
        if re.search(rf"[-_]{suffix}$", name):
            return re.sub(rf"[-_]{suffix}$", "", name)
    # Try bare suffix concatenation (e.g. "drjonesstg")
    for suffix in _STAGING_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)]
    return name


def _compare_installs(prod: dict, other: dict) -> list[str]:
    """Return a list of human-readable diff strings between two installs."""
    diffs = []

    fields = {
        "php_version": "PHP version",
        "status": "Status",
        "wp_version": "WP version",
    }
    for field, label in fields.items():
        prod_val = prod.get(field) or "unknown"
        other_val = other.get(field) or "unknown"
        if prod_val != other_val:
            diffs.append(
                f"{label}: production={prod_val}, {other.get('environment', 'other')}={other_val}"
            )
    return diffs


class EnvironmentSkill(BaseSkill):
    name = "wpengine.environment"
    description = (
        "Compare WP Engine production vs staging/development environments for a site. "
        "Checks PHP version, WP version, and status for drift."
    )
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"].strip().lower()

        # --- 1. Fetch all installs ---
        try:
            client = get_wpe_client()
            all_installs = await client.get_installs()
        except APIError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"WPE API error: {e}",
                errors=[str(e)],
            )

        # --- 2. Find the target install (by exact name or base name) ---
        # First, try exact match
        target_install = next(
            (i for i in all_installs if i.get("name", "").lower() == target), None
        )

        if target_install is None:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Install '{target}' not found in WP Engine",
                errors=[f"No install named '{target}' found"],
            )

        # --- 3. Derive the canonical base name and find all related installs ---
        site_base = _base_name(target_install["name"])
        account_id = (target_install.get("account") or {}).get("id")

        # Gather every install whose base name matches (same account preferred)
        related = []
        for inst in all_installs:
            if inst.get("name", "").lower() == target_install["name"].lower():
                continue  # skip the install itself
            inst_base = _base_name(inst["name"])
            if inst_base == site_base:
                related.append(inst)

        # --- 4. Identify the canonical production install ---
        # Prefer the install whose `environment` field is "production", otherwise
        # use the one whose name has no suffix (i.e. is the base name itself).
        def is_prod(inst: dict) -> bool:
            env = (inst.get("environment") or "").lower()
            return env == "production" or inst.get("name", "").lower() == site_base

        prod_inst = target_install if is_prod(target_install) else None
        if prod_inst is None:
            prod_inst = next((i for i in related if is_prod(i)), target_install)

        # Other related installs (staging, dev, …)
        others = [i for i in [target_install] + related if i is not prod_inst]

        if not others:
            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={
                    "site": site_base,
                    "production": _summarise(prod_inst),
                    "others": [],
                    "diffs": [],
                },
                message=f"'{site_base}' has a single environment only (no staging/dev found)",
            )

        # --- 5. Compare each non-prod install against production ---
        all_diffs: list[str] = []
        others_summary = []
        for other in others:
            diffs = _compare_installs(prod_inst, other)
            all_diffs.extend(diffs)
            others_summary.append({**_summarise(other), "diffs": diffs})

        data = {
            "site": site_base,
            "production": _summarise(prod_inst),
            "others": others_summary,
            "diffs": all_diffs,
        }

        if all_diffs:
            diff_lines = "; ".join(all_diffs)
            return SkillResult(
                status=SkillStatus.WARNING,
                data=data,
                message=f"Environment drift detected for '{site_base}': {diff_lines}",
            )

        env_names = ", ".join(o["environment"] for o in others_summary)
        return SkillResult(
            status=SkillStatus.SUCCESS,
            data=data,
            message=f"'{site_base}' environments match (production + {env_names})",
        )


def _summarise(inst: dict) -> dict:
    return {
        "name": inst.get("name"),
        "environment": inst.get("environment"),
        "php_version": inst.get("php_version"),
        "wp_version": inst.get("wp_version"),
        "status": inst.get("status"),
        "primary_domain": inst.get("primary_domain"),
        "account_id": (inst.get("account") or {}).get("id"),
    }

from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.wpengine.client import get_wpe_client
from core.config import ToolkitConfig
from core.errors import APIError
from core.logger import get_logger

log = get_logger("wpengine.cpu_monitor")

# Thresholds
REQ_VISIT_WARNING = 50
REQ_VISIT_CRITICAL = 100
AUTOLOADED_WARNING = 1_048_576       # 1 MB
DB_SIZE_WARNING = 2_147_483_648     # 2 GB


def _safe_int(val) -> int:
    """Parse WPE usage values that may be returned as the string "null"."""
    if val is None or val == "null" or val == "":
        return 0
    return int(val)


class CPUMonitorSkill(BaseSkill):
    name = "wpengine.cpu_monitor"
    description = (
        "Fetch WP Engine usage metrics for an account and flag CPU killers: "
        "high req/visit ratio, bloated autoloaded data, and oversized databases."
    )
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]

        # Resolve account name → account_id
        config = ToolkitConfig()
        account = config.get_account(target)
        if account and account.get("id"):
            account_id = account["id"]
            log.info(f"Resolved account '{target}' → id '{account_id}'")
        else:
            # Fall back: treat target as account_id directly
            account_id = target
            log.info(f"Account '{target}' not found in config, using as account_id directly")

        try:
            client = get_wpe_client()
            data = await client.get(f"/accounts/{account_id}/usage")
        except APIError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Failed to fetch usage for account '{target}': {e}",
                errors=[str(e)],
            )

        env_metrics = data.get("environment_metrics", [])
        environments = []
        warnings = []
        critical = []

        for env in env_metrics:
            env_name = env.get("environment_name", "unknown")
            metrics_list = env.get("metrics", [])

            if not metrics_list:
                environments.append({"name": env_name, "metrics": None})
                continue

            # Use the most recent metric entry (first in list)
            m = metrics_list[0]
            visits = _safe_int(m.get("visit_count"))
            requests = _safe_int(m.get("request_origin_count"))
            autoloaded = _safe_int(m.get("autoloaded_bytes"))
            db_bytes = _safe_int(m.get("storage_database_bytes"))
            db_tables = _safe_int(m.get("database_tables_count"))

            ratio = round(requests / visits, 1) if visits > 0 else None

            env_entry = {
                "name": env_name,
                "date": m.get("date"),
                "visit_count": visits,
                "request_origin_count": requests,
                "req_visit_ratio": ratio,
                "autoloaded_bytes": autoloaded,
                "storage_database_bytes": db_bytes,
                "database_tables_count": db_tables,
                "flags": [],
            }

            # Flag: req/visit ratio
            if ratio is not None:
                if ratio > REQ_VISIT_CRITICAL:
                    env_entry["flags"].append(
                        f"CRITICAL: req/visit ratio {ratio} > {REQ_VISIT_CRITICAL}"
                    )
                    critical.append(env_name)
                elif ratio > REQ_VISIT_WARNING:
                    env_entry["flags"].append(
                        f"WARNING: req/visit ratio {ratio} > {REQ_VISIT_WARNING}"
                    )
                    warnings.append(env_name)

            # Flag: autoloaded bytes
            if autoloaded > AUTOLOADED_WARNING:
                env_entry["flags"].append(
                    f"WARNING: autoloaded_bytes {autoloaded:,} > {AUTOLOADED_WARNING:,} (1 MB)"
                )
                if env_name not in warnings and env_name not in critical:
                    warnings.append(env_name)

            # Flag: database size
            if db_bytes > DB_SIZE_WARNING:
                env_entry["flags"].append(
                    f"WARNING: storage_database_bytes {db_bytes:,} > {DB_SIZE_WARNING:,} (2 GB)"
                )
                if env_name not in warnings and env_name not in critical:
                    warnings.append(env_name)

            environments.append(env_entry)

        flagged = list(dict.fromkeys(critical + warnings))  # unique, critical first

        if critical:
            overall_status = SkillStatus.WARNING  # treat critical flags as WARNING result level
            summary = (
                f"Account '{target}': {len(environments)} environment(s) checked. "
                f"CRITICAL issues on: {', '.join(critical)}. "
                f"Flagged: {', '.join(flagged)}."
            )
        elif warnings:
            overall_status = SkillStatus.WARNING
            summary = (
                f"Account '{target}': {len(environments)} environment(s) checked. "
                f"Flagged sites: {', '.join(flagged)}."
            )
        else:
            overall_status = SkillStatus.SUCCESS
            summary = (
                f"Account '{target}': {len(environments)} environment(s) checked. "
                "No issues detected."
            )

        return SkillResult(
            status=overall_status,
            data={
                "account": target,
                "account_id": account_id,
                "environments": environments,
                "flagged": flagged,
            },
            message=summary,
        )

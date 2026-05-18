from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.wpengine.client import get_wpe_client
from skills.wpengine.ssh import WPESSHClient
from core.config import ToolkitConfig
from core.errors import APIError
from core.logger import get_logger

log = get_logger("wpengine.site_health")

HIGH_ORIGIN_REQUESTS_THRESHOLD = 10_000  # requests/day


def _parse_php_errors(log_text: str) -> tuple[int, int]:
    """Parse PHP error log text. Returns (fatal_count, total_error_count)."""
    fatal_count = 0
    total_count = 0
    for line in log_text.splitlines():
        if not line.strip():
            continue
        if "PHP Fatal error" in line or "PHP Fatal" in line:
            fatal_count += 1
            total_count += 1
        elif "PHP Warning" in line or "PHP Notice" in line or "PHP Deprecated" in line:
            total_count += 1
    return fatal_count, total_count


def _find_account_for_install(install_name: str, config: ToolkitConfig) -> str | None:
    """Look up the WPE account ID for a given install name via sites.json."""
    sites = config.get_active_sites()
    for site in sites:
        if site.get("wpe_install") == install_name:
            account_name = site.get("wpe_account")
            if account_name:
                account_data = config.get_account(account_name)
                if account_data and account_data.get("id"):
                    return account_data["id"]
            return None
    return None


class SiteHealthSkill(BaseSkill):
    name = "wpengine.site_health"
    description = "Check WP Engine install health: versions, usage metrics, PHP errors"
    required_inputs = ["target"]
    optional_inputs = ["log_lines"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        log_lines = int(kwargs.get("log_lines", 100))

        # --- 1. Get install info from WPE API ---
        try:
            client = get_wpe_client()
            install = await client.get_install_by_name(target)
        except APIError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"WPE API error looking up install '{target}': {e}",
                errors=[str(e)],
            )

        if not install:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Install '{target}' not found in WP Engine",
                errors=[f"No install named '{target}' found"],
            )

        install_id = install["id"]
        install_status = install.get("status", "unknown")
        php_version = install.get("php_version", "unknown")
        primary_domain = install.get("primary_domain", "")
        account_id_from_install = install.get("account", {}).get("id", "")

        # --- 2. Try usage metrics ---
        usage_data: dict | None = None
        latest_origin_requests: int | None = None

        config = ToolkitConfig()
        account_id = _find_account_for_install(target, config) or account_id_from_install

        if account_id:
            try:
                usage_resp = await client.get(f"/accounts/{account_id}/usage")
                env_metrics = usage_resp.get("environment_metrics", [])
                for env in env_metrics:
                    if env.get("environment_name") == target:
                        metrics = env.get("metrics", [])
                        if metrics:
                            # Use most recent day
                            most_recent = metrics[0]
                            latest_origin_requests = most_recent.get("request_origin_count")
                            usage_data = {
                                "date": most_recent.get("date"),
                                "visit_count": most_recent.get("visit_count"),
                                "origin_requests": latest_origin_requests,
                                "autoloaded_bytes": most_recent.get("autoloaded_bytes"),
                                "storage_database_bytes": most_recent.get("storage_database_bytes"),
                            }
                        break
            except APIError as e:
                log.warning(f"Could not fetch usage metrics for account {account_id}: {e}")

        # --- 3. Try SSH for PHP error log ---
        fatal_count = 0
        error_count = 0
        ssh_status = "unavailable"
        ssh_log_path = f"~/sites/{target}/wp-content/debug.log"

        try:
            ssh = WPESSHClient(install_name=target)
            log_text = await ssh.tail_log(ssh_log_path, lines=log_lines)
            fatal_count, error_count = _parse_php_errors(log_text)
            ssh_status = "ok"
            log.info(f"SSH log check for {target}: {fatal_count} fatals, {error_count} total errors")
        except APIError as e:
            log.warning(f"SSH unavailable for {target}: {e}")
            ssh_status = "unavailable"
        except Exception as e:
            log.warning(f"SSH check failed for {target}: {e}")
            ssh_status = "unavailable"

        # --- 4. Determine health status ---
        health_status = "good"
        warnings = []

        if install_status != "active":
            health_status = "critical"
            warnings.append(f"Install status is '{install_status}' (expected 'active')")

        if fatal_count > 0:
            health_status = "critical"
            warnings.append(f"{fatal_count} PHP fatal error(s) found in error log")

        if health_status != "critical":
            if latest_origin_requests is not None and latest_origin_requests > HIGH_ORIGIN_REQUESTS_THRESHOLD:
                health_status = "warning"
                warnings.append(
                    f"High origin requests: {latest_origin_requests:,}/day "
                    f"(threshold: {HIGH_ORIGIN_REQUESTS_THRESHOLD:,})"
                )
            if error_count > 0 and ssh_status == "ok":
                if health_status == "good":
                    health_status = "warning"
                warnings.append(f"{error_count} PHP error(s) found in error log")

        # --- 5. Build result ---
        data = {
            "install": {
                "name": target,
                "id": install_id,
                "status": install_status,
                "php_version": php_version,
                "primary_domain": primary_domain,
            },
            "usage": usage_data,
            "ssh_status": ssh_status,
            "error_count": error_count,
            "fatal_count": fatal_count,
            "health_status": health_status,
            "warnings": warnings,
        }

        if health_status == "critical":
            status = SkillStatus.WARNING
            message = f"{target}: CRITICAL — {'; '.join(warnings)}"
        elif health_status == "warning":
            status = SkillStatus.WARNING
            message = f"{target}: WARNING — {'; '.join(warnings)}"
        else:
            status = SkillStatus.SUCCESS
            message = f"{target}: healthy (PHP {php_version}, status={install_status})"

        return SkillResult(status=status, data=data, message=message)

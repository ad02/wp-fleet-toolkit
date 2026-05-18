"""WordPress security scan skill — runs 4 checks via SSH + WP-CLI."""
from dataclasses import dataclass

from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.wpengine.ssh import WPESSHClient, SSHResult
from core.errors import APIError
from core.logger import get_logger

log = get_logger("wordpress.security_scan")

ADMIN_COUNT_WARN_THRESHOLD = 2
SAFE_FILE_PERMISSIONS = {"440", "400"}


@dataclass
class CheckResult:
    name: str
    passed: bool
    details: str


async def _check_core_checksums(ssh: WPESSHClient) -> CheckResult:
    """Check 1: wp core verify-checksums — exit_code 0 = pass."""
    result: SSHResult = await ssh.wp_cli("core verify-checksums")
    passed = result.exit_code == 0
    details = result.stdout.strip() or result.stderr.strip() or ("ok" if passed else "checksum mismatch detected")
    return CheckResult(name="core_checksums", passed=passed, details=details)


async def _check_debug_mode(ssh: WPESSHClient) -> CheckResult:
    """Check 2: WP_DEBUG should be disabled."""
    result: SSHResult = await ssh.wp_cli(
        "eval 'echo defined(\"WP_DEBUG\") && WP_DEBUG ? \"enabled\" : \"disabled\";'"
    )
    debug_state = result.stdout.strip().lower()
    passed = debug_state == "disabled"
    details = f"WP_DEBUG is {debug_state}" if debug_state else result.stderr.strip() or "unknown"
    return CheckResult(name="debug_mode", passed=passed, details=details)


async def _check_file_permissions(ssh: WPESSHClient, install_name: str) -> CheckResult:
    """Check 3: wp-config.php should have permissions 440 or 400."""
    result: SSHResult = await ssh.exec(
        f"stat -c '%a' ~/sites/{install_name}/wp-config.php"
    )
    perms = result.stdout.strip()
    passed = perms in SAFE_FILE_PERMISSIONS
    if passed:
        details = f"wp-config.php permissions: {perms} (secure)"
    else:
        details = f"wp-config.php permissions: {perms} (expected 440 or 400)"
    return CheckResult(name="file_permissions", passed=passed, details=details)


async def _check_admin_count(ssh: WPESSHClient) -> CheckResult:
    """Check 4: warn if more than 2 administrator accounts."""
    result: SSHResult = await ssh.wp_cli(
        "user list --role=administrator --format=count"
    )
    try:
        count = int(result.stdout.strip())
    except ValueError:
        return CheckResult(
            name="admin_count",
            passed=False,
            details=f"Could not parse admin count: {result.stdout.strip()!r}",
        )
    passed = count <= ADMIN_COUNT_WARN_THRESHOLD
    details = f"{count} administrator account(s) found"
    if not passed:
        details += f" (warning: more than {ADMIN_COUNT_WARN_THRESHOLD})"
    return CheckResult(name="admin_count", passed=passed, details=details)


class SecurityScanSkill(BaseSkill):
    name = "wordpress.security_scan"
    description = (
        "Run 4 security checks on a WordPress install via SSH + WP-CLI: "
        "core checksums, debug mode, file permissions, admin count"
    )
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target: str = kwargs["target"]

        try:
            ssh = WPESSHClient(install_name=target)
        except APIError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"SSH connection failed for '{target}': {e}",
                errors=[str(e)],
            )

        checks: list[CheckResult] = []

        try:
            checks.append(await _check_core_checksums(ssh))
            checks.append(await _check_debug_mode(ssh))
            checks.append(await _check_file_permissions(ssh, target))
            checks.append(await _check_admin_count(ssh))
        except APIError as e:
            log.error(f"SSH command failed for '{target}': {e}")
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"SSH connection failed for '{target}': {e}",
                errors=[str(e)],
            )

        passed_count = sum(1 for c in checks if c.passed)
        total = len(checks)
        all_passed = passed_count == total

        data = {
            "target": target,
            "checks": [
                {"name": c.name, "passed": c.passed, "details": c.details}
                for c in checks
            ],
            "passed_count": passed_count,
            "total_checks": total,
        }

        if all_passed:
            status = SkillStatus.SUCCESS
            message = f"{target}: all checks passed ({passed_count}/{total} checks passed)"
        else:
            status = SkillStatus.WARNING
            failed = [c.name for c in checks if not c.passed]
            message = (
                f"{target}: security issues found — "
                f"{passed_count}/{total} checks passed, failed: {', '.join(failed)}"
            )

        return SkillResult(status=status, data=data, message=message)

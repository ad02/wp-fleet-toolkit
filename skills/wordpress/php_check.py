"""wordpress.php_check — Tail and analyse the PHP error log for a WP Engine install."""
import re
from collections import Counter

from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.wpengine.ssh import WPESSHClient, SSHResult
from core.errors import APIError
from core.logger import get_logger

log = get_logger("wordpress.php_check")

# Ordered from most-severe to least so the first match wins
_SEVERITY_PATTERNS = [
    ("fatal",      re.compile(r"PHP Fatal error", re.IGNORECASE)),
    ("warning",    re.compile(r"PHP Warning",      re.IGNORECASE)),
    ("notice",     re.compile(r"PHP Notice",        re.IGNORECASE)),
    ("deprecated", re.compile(r"PHP Deprecated",   re.IGNORECASE)),
]

_PLUGIN_RE = re.compile(r"/wp-content/plugins/([^/]+)/")


def _classify_line(line: str) -> str | None:
    """Return the severity label for a log line, or None if it is not a PHP error."""
    for label, pattern in _SEVERITY_PATTERNS:
        if pattern.search(line):
            return label
    return None


def _extract_plugin(line: str) -> str | None:
    """Return the plugin slug embedded in a file path, or None."""
    m = _PLUGIN_RE.search(line)
    return m.group(1) if m else None


def _parse_log(text: str) -> dict:
    """Parse raw log text and return aggregated counts, top errors, and plugins."""
    counts: Counter = Counter()
    # Map severity → list of (plugin | None, line)
    errors_by_severity: dict[str, list[dict]] = {
        "fatal": [], "warning": [], "notice": [], "deprecated": []
    }
    plugins_seen: set[str] = set()

    for line in text.splitlines():
        if not line.strip():
            continue
        severity = _classify_line(line)
        if severity is None:
            continue
        counts[severity] += 1
        plugin = _extract_plugin(line)
        if plugin:
            plugins_seen.add(plugin)
        errors_by_severity[severity].append({
            "plugin": plugin,
            "line": line.strip(),
        })

    # Keep at most 5 examples per severity to avoid huge payloads
    top_errors = {}
    for sev, entries in errors_by_severity.items():
        if entries:
            top_errors[sev] = entries[:5]

    return {
        "counts": {
            "fatal":      counts["fatal"],
            "warning":    counts["warning"],
            "notice":     counts["notice"],
            "deprecated": counts["deprecated"],
            "total":      sum(counts.values()),
        },
        "plugins": sorted(plugins_seen),
        "top_errors": top_errors,
    }


class PHPCheckSkill(BaseSkill):
    name = "wordpress.php_check"
    description = "Tail the PHP error log on a WP Engine install and report errors by severity"
    required_inputs = ["target"]
    optional_inputs = ["lines"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        lines = int(kwargs.get("lines", 200))

        ssh = WPESSHClient(install_name=target)

        # --- 1. Attempt to read debug.log via SSH ---
        primary_path = f"~/sites/{target}/wp-content/debug.log"
        log_text: str = ""
        log_path_used: str = ""

        try:
            result: SSHResult = await ssh.exec(f"tail -n {lines} {primary_path}")
            if result.success and result.stdout.strip():
                log_text = result.stdout
                log_path_used = primary_path
            else:
                log.info(
                    f"debug.log empty/missing for {target}, trying ini_get(error_log)"
                )
                # --- 2. Fallback: ask PHP where the error log is ---
                wp_result: SSHResult = await ssh.wp_cli(
                    "eval 'echo ini_get(\"error_log\");'"
                )
                if wp_result.success and wp_result.stdout.strip():
                    fallback_path = wp_result.stdout.strip()
                    fb_result: SSHResult = await ssh.exec(
                        f"tail -n {lines} {fallback_path}"
                    )
                    if fb_result.success:
                        log_text = fb_result.stdout
                        log_path_used = fallback_path
        except APIError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"SSH connection failed for '{target}': {e}",
                errors=[str(e)],
            )

        # --- 3. Parse ---
        parsed = _parse_log(log_text)
        counts = parsed["counts"]
        plugins = parsed["plugins"]
        top_errors = parsed["top_errors"]

        # --- 4. Determine result status ---
        if counts["total"] == 0:
            return SkillResult(
                status=SkillStatus.SUCCESS,
                message=f"{target}: no PHP errors found in log",
                data={
                    "target": target,
                    "log_path": log_path_used or primary_path,
                    "counts": counts,
                    "plugins": plugins,
                    "top_errors": top_errors,
                },
            )

        summary_parts = []
        if counts["fatal"]:
            summary_parts.append(f"{counts['fatal']} fatal(s)")
        if counts["warning"]:
            summary_parts.append(f"{counts['warning']} warning(s)")
        if counts["notice"]:
            summary_parts.append(f"{counts['notice']} notice(s)")
        if counts["deprecated"]:
            summary_parts.append(f"{counts['deprecated']} deprecated")

        plugin_note = f" — plugins: {', '.join(plugins)}" if plugins else ""
        message = f"{target}: {', '.join(summary_parts)}{plugin_note}"

        return SkillResult(
            status=SkillStatus.WARNING,
            message=message,
            data={
                "target": target,
                "log_path": log_path_used or primary_path,
                "counts": counts,
                "plugins": plugins,
                "top_errors": top_errors,
            },
        )

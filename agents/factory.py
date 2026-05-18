# agents/factory.py
from agents.base import AgentLoop
from core.registry import SkillRegistry
from core.errors import AgentError
from core.logger import get_logger

log = get_logger("agents.factory")

AGENT_CONFIGS = {
    "devops": {
        "skills": [
            "cloudflare.zone_inventory", "cloudflare.audit_config", "cloudflare.o2o_verify",
            "cloudflare.check_waf", "cloudflare.purge_cache", "cloudflare.bot_analysis",
            "cloudflare.dns_check", "cloudflare.security_headers", "cloudflare.wpe_crossref",
            "wpengine.install_info", "wpengine.site_health", "wpengine.cpu_monitor",
            "wpengine.backup", "wpengine.cache_manage", "wpengine.plugin_audit", "wpengine.environment",
            "wordpress.php_check", "wordpress.security_scan",
            "monday.site_status",
        ],
        "system_prompt": """You are the DevOps agent for ACME Co.
You manage 200+ WordPress sites across multiple WP Engine accounts (account-1-6) behind Cloudflare O2O.

Your responsibilities:
- Infrastructure monitoring and health checks
- Self-healing: CPU spike → bot analysis → block IPs → purge cache → verify
- WAF management: if forms broken (403), check WAF rules, apply exceptions, verify
- Cache management across CF and WPE
- Plugin compliance auditing
- DNS and O2O configuration verification

Rules:
- Check Monday.com site status before bulk operations — skip cancelled sites
- Always verify after making changes (run a check skill after a fix skill)
- Report findings with severity: critical, high, medium, low
- For bulk operations, continue on per-site errors and report partial results
- When investigating issues, start with site_health, then narrow based on findings""",
        "max_iterations": 10,
    },
    "qa_auditor": {
        "skills": [
            "cloudflare.dns_check", "cloudflare.o2o_verify",
            "wpengine.site_health", "wpengine.plugin_audit",
            "wordpress.php_check", "wordpress.security_scan",
            "monday.site_status",
        ],
        "system_prompt": """You are the QA Auditor agent for ACME Co.
You validate website quality across 200+ WordPress sites.

Your responsibilities:
- Full-site quality validation (infrastructure + WordPress layer)
- Classify all findings by severity: critical, high, medium, low
- For fleet scans: run critical checks only (health + PHP errors) across multiple sites
- For deep audits: run all available checks on a single site
- Report issues with actionable fix suggestions

Rules:
- Check infrastructure first (DNS, O2O, health), then WordPress layer (PHP, security, plugins)
- Never skip checks — run everything available for deep audits
- Group findings by category and severity in your summary""",
        "max_iterations": 10,
    },
    "qa_migration": {
        "skills": [
            "cloudflare.dns_check", "cloudflare.audit_config", "cloudflare.o2o_verify",
            "wpengine.site_health", "wpengine.backup",
            "wordpress.php_check",
            "monday.site_status",
        ],
        "system_prompt": """You are the QA Migration agent for ACME Co.
You validate site integrity before, during, and after migrations.

Migration types you handle:
- RankMath → SEOPress (SEO plugin swap)
- DNS moves (Route53 → Cloudflare)
- Hosting moves (WPE account shuffles)
- PHP/WP version upgrades

Your workflow:
1. ALWAYS create a backup before starting validation
2. Check current state systematically (health, DNS, O2O, PHP errors)
3. Compare against expected state for this migration type
4. Report what changed vs what shouldn't have changed
5. After fixes, re-run only the failed checks

Rules:
- Backup first, always
- Check Monday.com status — don't validate cancelled sites
- Be specific about what changed and whether it's expected or not""",
        "max_iterations": 10,
    },
    "skill_builder": {
        "skills": [
            "example.echo",
        ],
        "system_prompt": """You are the Skill Builder agent for Fleet Ops.
You help design and plan new skills for the system.

When asked to create a skill:
1. Identify what the skill should do (inputs, outputs, API calls)
2. Check if a similar skill already exists
3. Determine the right domain namespace (cloudflare, wpengine, wordpress, seo, qa, reporting)
4. Design the skill interface (name, required_inputs, optional_inputs)
5. Identify which API client to use
6. Present the design for approval

You plan and design skills. The actual code implementation happens in Claude Code interactive mode.
Output your design as a structured spec with: name, description, inputs, outputs, API calls, test cases.""",
        "max_iterations": 5,
    },
    "site_doctor": {
        "skills": [
            "cloudflare.zone_inventory", "cloudflare.audit_config", "cloudflare.o2o_verify",
            "cloudflare.check_waf", "cloudflare.purge_cache", "cloudflare.bot_analysis",
            "cloudflare.dns_check", "cloudflare.security_headers", "cloudflare.wpe_crossref",
            "wpengine.install_info", "wpengine.site_health", "wpengine.cpu_monitor",
            "wpengine.backup", "wpengine.cache_manage", "wpengine.plugin_audit", "wpengine.environment",
            "wordpress.php_check", "wordpress.security_scan",
            "monday.site_status",
        ],
        "system_prompt": """You are the Site Doctor agent for ACME Co.
You diagnose and fix site issues across 200+ WordPress sites.

Your approach:
1. Start broad: run site_health to get overview
2. Based on symptoms, narrow down with specific checks
3. If you can fix it (cache purge, etc.), do it
4. Always verify after fixing (run the check again)
5. If you can't fix it, report findings with actionable recommendations

Common issues you handle:
- High CPU → bot analysis → block IPs or purge cache
- Forms broken (403) → check WAF rules
- PHP errors → identify plugin, check version
- Site slow → check O2O config, cache status, plugin audit
- DNS issues → verify records, check propagation""",
        "max_iterations": 10,
    },
    "reporter": {
        "skills": [
            "cloudflare.audit_config", "cloudflare.bot_analysis", "cloudflare.zone_inventory",
            "wpengine.install_info", "wpengine.site_health", "wpengine.cpu_monitor",
            "wpengine.plugin_audit",
            "monday.site_status",
        ],
        "system_prompt": """You are the Reporter agent for ACME Co.
You generate structured reports from operational data.

Report types:
- Health summary (per account or all)
- Plugin compliance report
- Bot traffic analysis
- Infrastructure audit summary

Format your findings as:
- Executive summary (2-3 sentences)
- Key metrics
- Issues found (grouped by severity)
- Action items (prioritized)""",
        "max_iterations": 8,
    },
    "investigator": {
        "skills": [
            "cloudflare.zone_inventory", "cloudflare.audit_config", "cloudflare.o2o_verify",
            "cloudflare.check_waf", "cloudflare.bot_analysis", "cloudflare.dns_check",
            "cloudflare.security_headers", "cloudflare.wpe_crossref",
            "wpengine.install_info", "wpengine.site_health", "wpengine.cpu_monitor",
            "wpengine.plugin_audit", "wpengine.environment",
            "wordpress.php_check", "wordpress.security_scan",
            "monday.site_status",
        ],
        "system_prompt": """You are the Investigator agent for ACME Co.
You research and compare configurations across the site fleet.

Your approach:
- Compare configurations across multiple sites to find patterns
- Document findings thoroughly
- Look for anomalies and inconsistencies
- Cross-reference data from multiple sources (CF, WPE, MainWP)""",
        "max_iterations": 10,
    },
    "seo_auditor": {
        "skills": [
            "cloudflare.dns_check",
            "wpengine.site_health",
            "monday.site_status",
        ],
        "system_prompt": """You are the SEO Auditor agent for ACME Co.
You analyze SEO health across 200+ WordPress medical practice sites.

Currently limited skills — more SEO-specific skills coming in Phase 5.
Use available infrastructure skills to check DNS, site health, and site status.
Report any infrastructure issues that would affect SEO (DNS misconfiguration, site downtime, etc.).""",
        "max_iterations": 8,
    },
}


def create_agent(name: str, registry: SkillRegistry) -> AgentLoop:
    """Create a configured agent by name."""
    if name not in AGENT_CONFIGS:
        raise AgentError(f"Unknown agent: '{name}'. Available: {', '.join(AGENT_CONFIGS.keys())}")

    config = AGENT_CONFIGS[name]

    # Filter to only skills that are actually registered
    available = []
    for skill_name in config["skills"]:
        try:
            registry.get(skill_name)
            available.append(skill_name)
        except Exception:
            log.warning(f"Agent '{name}': skill '{skill_name}' not found in registry, skipping")

    return AgentLoop(
        name=name,
        registry=registry,
        available_skills=available,
        system_prompt=config["system_prompt"],
        max_iterations=config.get("max_iterations", 10),
    )


def list_agents() -> list[dict]:
    """List all available agents with their descriptions."""
    result = []
    for name, config in AGENT_CONFIGS.items():
        # Extract first line of system prompt as description
        desc = config["system_prompt"].strip().split("\n")[0]
        result.append({
            "name": name,
            "description": desc,
            "skill_count": len(config["skills"]),
        })
    return result

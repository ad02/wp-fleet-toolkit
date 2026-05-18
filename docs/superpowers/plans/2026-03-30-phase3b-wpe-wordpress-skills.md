# Phase 3B: WPE + WordPress Domain Skills — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build 9 skills for WP Engine infrastructure management, WordPress plugin audits, PHP diagnostics, and security scanning — completing the infrastructure skill layer.

**Architecture:** Each skill extends BaseSkill, uses WPEngineClient/MainWPClient/WPESSHClient from Phase 3A, returns SkillResult. Follows exact patterns from Phase 2 CF skills.

**Tech Stack:** Python 3.11+, httpx, paramiko, respx, pytest-asyncio

---

### Task 1: wpengine.install_info

**Files:**
- Create: `skills/wpengine/install_info.py`
- Create: `tests/test_skills/test_wpe_install_info.py`

**Skill:** name="wpengine.install_info", required_inputs=["target"]
- Target: account name (account-3), install name, or "all"
- Gets installs via WPE API, optionally with domains
- Returns: list of installs with name, environment, php_version, primary_domain, status

**Tests (4):**
1. Single account → list installs for that account
2. All accounts → list all installs
3. Single install by name → single result
4. Empty/not found → SUCCESS with empty list

---

### Task 2: wpengine.site_health

**Files:**
- Create: `skills/wpengine/site_health.py`
- Create: `tests/test_skills/test_wpe_site_health.py`

**Skill:** name="wpengine.site_health", required_inputs=["target"]
- Gets install info from WPE API (versions, status)
- Gets usage metrics from WPE Usage API if available
- Optionally checks PHP error log via SSH (if SSH available)
- Combines into health summary: good/warning/critical

**Tests (5):**
1. Healthy site (all good) → SUCCESS
2. Site with high origin requests → WARNING
3. Site with PHP fatals in log → WARNING with error count
4. SSH unavailable → still returns API data, SSH section marked "unavailable"
5. Install not found → FAILURE

---

### Task 3: wpengine.cpu_monitor

**Files:**
- Create: `skills/wpengine/cpu_monitor.py`
- Create: `tests/test_skills/test_wpe_cpu_monitor.py`

**Skill:** name="wpengine.cpu_monitor", required_inputs=["target"]
- Calls WPE Usage API: GET /accounts/{id}/usage
- Calculates req/visit ratio per environment
- Flags: req/visit > 50 = warning, > 100 = critical; autoload > 1MB = warning; DB > 2GB = warning
- Handles "null" string values in WPE response (not JSON null)

**Tests (5):**
1. Normal metrics → SUCCESS, no flags
2. High req/visit ratio → WARNING with flagged sites
3. High autoloaded bytes → WARNING
4. Large database → WARNING
5. Null string values in response → handled gracefully, not crash

---

### Task 4: wpengine.backup

**Files:**
- Create: `skills/wpengine/backup.py`
- Create: `tests/test_skills/test_wpe_backup.py`

**Skill:** name="wpengine.backup", required_inputs=["target"], optional_inputs=["action"]
- action="list" (default): GET /installs/{id}/backups
- action="create": POST /installs/{id}/backups with description

**Tests (4):**
1. List backups → SUCCESS with backup list
2. Create backup → SUCCESS with confirmation
3. Install not found → FAILURE
4. API error → FAILURE

---

### Task 5: wpengine.cache_manage

**Files:**
- Create: `skills/wpengine/cache_manage.py`
- Create: `tests/test_skills/test_wpe_cache_manage.py`

**Skill:** name="wpengine.cache_manage", required_inputs=["target"]
- POST /installs/{id}/purge_cache
- WPE purges all cache types (page, object, CDN) — all-or-nothing

**Tests (3):**
1. Purge success → SUCCESS
2. Install not found → FAILURE
3. API error → FAILURE

---

### Task 6: wpengine.plugin_audit

**Files:**
- Create: `skills/wpengine/plugin_audit.py`
- Create: `tests/test_skills/test_wpe_plugin_audit.py`

**Skill:** name="wpengine.plugin_audit", required_inputs=["target"]
- Gets plugins via MainWP API (get_site_plugins or get_all_plugins)
- Loads required-plugins.yml standards
- Compares: missing required, banned installed, deactivated, non-standard
- If MainWP unavailable → FAILURE with message to configure

**Tests (6):**
1. All compliant → SUCCESS
2. Missing required plugin → WARNING with list
3. Banned plugin installed → WARNING with reason
4. Deactivated plugin → WARNING
5. Non-standard plugin (not required, not banned) → reported but not flagged
6. MainWP not configured → FAILURE with helpful message

---

### Task 7: wpengine.environment

**Files:**
- Create: `skills/wpengine/environment.py`
- Create: `tests/test_skills/test_wpe_environment.py`

**Skill:** name="wpengine.environment", required_inputs=["target"]
- Gets all installs for the site (prod + staging)
- Compares PHP version, WP version between environments
- Reports diffs

**Tests (4):**
1. Prod and staging match → SUCCESS, no diffs
2. PHP version differs → WARNING with diff
3. No staging environment → SUCCESS, single env only
4. Install not found → FAILURE

---

### Task 8: wordpress.php_check

**Files:**
- Create: `skills/wordpress/php_check.py`
- Create: `tests/test_skills/test_wp_php_check.py`

**Skill:** name="wordpress.php_check", required_inputs=["target"], optional_inputs=["lines"]
- SSH to install, tail error log (default 200 lines)
- Try paths: ~/sites/{install}/wp-content/debug.log, then wp eval for actual path
- Parse for Fatal, Warning, Notice, Deprecated
- Identify top error-producing plugins from file paths
- Count by severity

**Tests (5):**
1. No errors in log → SUCCESS
2. Fatals found → WARNING with count + details
3. Multiple severities → all counted correctly
4. Plugin identification from paths → correct plugin names extracted
5. SSH connection fails → FAILURE

---

### Task 9: wordpress.security_scan

**Files:**
- Create: `skills/wordpress/security_scan.py`
- Create: `tests/test_skills/test_wp_security_scan.py`

**Skill:** name="wordpress.security_scan", required_inputs=["target"]
- SSH + WP-CLI: wp core verify-checksums
- SSH: check wp-config.php for WP_DEBUG true
- SSH: check file permissions on wp-config
- SSH + WP-CLI: wp user list --role=administrator (count admins)
- Each check: {name, passed, details}

**Tests (5):**
1. All checks pass → SUCCESS
2. Modified core files → WARNING
3. Debug mode enabled → WARNING
4. Multiple admin users → WARNING (more than 2)
5. SSH fails → FAILURE

---

### Task 10: SKILL.md + Final Verification

**Files:**
- Create: `skills/wpengine/SKILL.md`
- Create: `skills/wordpress/SKILL.md`

Run full test suite. Verify all skills appear in `nkp skills`.

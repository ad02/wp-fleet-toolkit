# Phase 3: WP Engine + MainWP + SSH Skills — Design Spec

> **Date:** 2026-03-30
> **Status:** Approved
> **Depends on:** Phase 1 (Foundation), Phase 2 (CF skills — for cross-ref patterns)
> **Purpose:** Build 10 skills + 3 shared clients for WP Engine infrastructure, MainWP WordPress management, and SSH server operations.

---

## 1. Overview

Three integration layers for managing 200+ WordPress sites:

| Layer | Client | Auth | What it provides |
|-------|--------|------|-----------------|
| **WP Engine API** | `wpengine/client.py` | Basic auth (user:pass) | Installs, domains, backups, cache purge, usage metrics |
| **MainWP API** | `wordpress/mainwp_client.py` | Bearer token | Plugins, themes, updates, site health, bulk operations |
| **SSH + WP-CLI** | `wpengine/ssh.py` | Ed25519 key | Error logs, database diagnostics, file system, server-level ops |

**Approach:** Port + Upgrade from `builds-reference/wpengine/`, `builds-reference/Mainwp/`, and `builds-reference/wpengine_porject/`.

---

## 2. Shared Clients

### 2.1 WP Engine API Client (skills/wpengine/client.py)

**Singleton.** All WPE skills share one instance.

```
WPEngineClient
├── __init__(username: str, password: str)
├── REST methods:
│   ├── get(path, params) -> dict
│   ├── post(path, json) -> dict
│   ├── patch(path, json) -> dict
│   ├── delete(path) -> dict
│   └── get_paginated(path, params, max_pages=10) -> list
├── Install helpers:
│   ├── get_installs(account_id=None) -> list[dict]
│   ├── get_install_by_name(name) -> dict | None
│   ├── get_install_by_domain(domain) -> dict | None  # searches domains
│   └── get_install_domains(install_id) -> list[dict]
├── Account helpers:
│   ├── get_accounts() -> list[dict]
│   └── get_account(account_id) -> dict
└── Factory:
    └── get_wpe_client() -> WPEngineClient  # singleton from env
```

**Auth:** Basic auth from `WPE_API_USER` + `WPE_API_PASSWORD` env vars.
**Base URL:** `https://api.wpengineapi.com/v1`
**Rate limit:** 60 req/min. Pacing via asyncio.Semaphore(1) + 1s delay. Reads `X-RateLimit-Remaining` header.
**Pagination:** `limit` (max 100) + `offset`. Response has `count` for total.
**Error handling:** Same pattern as CF client — APIError for 4xx, retry for 5xx/429.

**Install-to-domain resolution:** WPE API doesn't search by domain directly. The client:
1. Gets all installs (cached after first call)
2. For each install, fetches domains
3. Matches domain → install. Caches the mapping.

This is expensive (248 installs × 1 domain call each = 248 API calls). Optimization: use `data/sites.json` which already maps domains to `wpe_install` names, only call the API for validation or when sites.json is stale.

### 2.2 MainWP Client (skills/wordpress/mainwp_client.py)

**Singleton.** Graceful degradation if token not set (like Monday client).

```
MainWPClient
├── __init__(dashboard_url: str, api_key: str)
├── REST methods:
│   ├── get(endpoint, params) -> dict | list
│   ├── post(endpoint, json) -> dict
│   └── get_paginated(endpoint, params, per_page=100) -> list
├── Site helpers:
│   ├── get_sites() -> list[dict]
│   ├── get_site(site_id) -> dict
│   └── get_site_plugins(site_id) -> list[dict]
├── Plugin helpers:
│   ├── get_all_plugins() -> list[dict]
│   └── get_available_updates() -> list[dict]
└── Factory:
    └── get_mainwp_client() -> MainWPClient | None  # None if not configured
```

**Auth:** Bearer token from `MAINWP_API_KEY`. Dashboard URL from `MAINWP_URL`.
**Base URL:** `{MAINWP_URL}/wp-json/mainwp/v2`
**Rate limit:** 60 req/min (same pattern as WPE).
**Fallback:** If v2 fails with 404, try v1 endpoint (legacy API).

### 2.3 SSH Client (skills/wpengine/ssh.py)

**Not singleton** — creates connections per-operation, closes after.

```
WPESSHClient
├── __init__(install_name: str, key_path: str = "~/.ssh/wpengine_ed25519")
├── Connection:
│   ├── connect() -> None
│   ├── disconnect() -> None
│   └── async with context manager support
├── Commands:
│   ├── exec(command: str, timeout=30) -> SSHResult  # paramiko
│   ├── wp_cli(command: str) -> SSHResult  # wraps `wp {command}`
│   └── stream(command: str) -> AsyncIterator[bytes]  # subprocess for streaming
└── Helpers:
    ├── tail_log(log_path: str, lines=100) -> str
    ├── get_site_size() -> str
    └── check_wp_cli() -> bool  # verify wp-cli available
```

**SSH Host pattern:** `{install_name}@{install_name}.ssh.wpengine.net`
**Key:** Ed25519 at `~/.ssh/wpengine_ed25519` (configurable via `WPE_SSH_KEY_PATH` env var)
**Paramiko** for structured commands (exec, wp_cli, tail_log).
**asyncio.subprocess** for streaming (large file transfers, continuous log tailing).

**SSHResult dataclass:**
```python
@dataclass
class SSHResult:
    stdout: str
    stderr: str
    exit_code: int
    success: bool  # exit_code == 0
```

**Error handling:**
- Connection refused → APIError("ssh", None, "Connection refused to {host}")
- Auth failure → APIError("ssh", None, "SSH auth failed — check key")
- Command timeout → APIError("ssh", None, "Command timed out after {timeout}s")
- WP-CLI not found → SSHResult with exit_code=127, stderr contains "command not found"

---

## 3. Skills

### 3.1 wpengine.install_info

**Purpose:** List installs for an account with domains, PHP/WP versions, CDN status.

**Inputs:** `target` (account name like "account-3", install name, or "all")

**What it does:**
1. Resolve target to list of installs via WPE API
2. For each install: get domains, CDN status
3. Return structured install list

**Output:** List of installs with name, environment, php_version, wp_version, primary_domain, cdn_enabled, status.

### 3.2 wpengine.site_health

**Purpose:** Combined health view — API metrics + SSH error log check.

**Inputs:** `target` (domain or install name)

**What it does:**
1. WPE API: get install info (versions, status)
2. WPE Usage API: get recent metrics (visits, origin requests, bandwidth)
3. SSH (optional): tail last 50 lines of error log, count fatals/warnings
4. Combine into health summary

**Output:** versions, usage metrics, error_count, health_status (good/warning/critical).

### 3.3 wpengine.cpu_monitor

**Purpose:** Detect CPU-heavy sites using WPE Usage API metrics.

**Inputs:** `target` (account name or "all")

**What it does:**
1. `GET /accounts/{id}/usage` for the account
2. For each environment: extract origin requests, visit count, bandwidth, DB size, autoloaded bytes
3. Calculate req/visit ratio (high = cache bypass = CPU waste)
4. Flag sites exceeding thresholds:
   - req/visit > 50 = warning, > 100 = critical
   - autoloaded_bytes > 1MB = warning
   - database > 2GB = warning

**Output:** List of environments with metrics, sorted by req/visit ratio descending. Flagged sites at top.

### 3.4 wpengine.backup

**Purpose:** Create and list WPE backups.

**Inputs:** `target` (domain or install name). Optional: `action` ("create" | "list", default "list")

**What it does:**
- list: `GET /installs/{id}/backups`
- create: `POST /installs/{id}/backups` with description + notification email

**Output:** List of backups with id, status, description, created_at. Or confirmation of backup creation.

### 3.5 wpengine.cache_manage

**Purpose:** Purge WPE caches.

**Inputs:** `target` (domain or install name). Optional: `cache_type` ("all" | "page" | "object" | "cdn", default "all")

**What it does:**
- `POST /installs/{id}/purge_cache`
- WPE purges all cache types (page, object, CDN) — the API doesn't support granular purge

**Note:** WPE API purge is all-or-nothing. The cache_type parameter is for future use if WPE adds granular support. Currently all types are purged regardless.

**Implementation note on WPE Usage API:** The usage endpoint (`GET /accounts/{id}/usage`) uses `next_page_token` for pagination (not offset). The client must handle this token-based pagination pattern separately from the standard limit/offset pattern used by other endpoints.

**Implementation note on MainWP plugins:** The per-site plugin endpoint may be `GET /site/site-installed-plugins?site_id=X` (v1 query param style) rather than `GET /sites/{id}/plugins`. The MainWP client should try v2 first, fall back to v1.

**Implementation note on SSH log paths:** PHP error log location varies on WP Engine. The SSH skill should try common paths in order: `~/sites/{install}/wp-content/debug.log`, `/var/log/php/error.log`, and fall back to `wp eval 'echo ini_get("error_log");'` via WP-CLI to find the actual path.

**Implementation note on paramiko async:** paramiko is synchronous. All SSH operations must be wrapped in `asyncio.to_thread()` to avoid blocking the agent loop.

### 3.6 wpengine.plugin_audit

**Purpose:** Compare installed plugins against standard plugin list.

**Inputs:** `target` (domain, account, or "all")

**What it does:**
1. Get installed plugins via MainWP API (per site or bulk)
2. Load standard plugin list from `data/standards/required-plugins.yml`
3. Compare: missing required plugins, non-standard plugins installed, outdated plugins, deactivated plugins
4. Return audit per site

**required-plugins.yml format:**
```yaml
required:
  - slug: seopress
    name: SEOPress
    category: seo
  - slug: contact-form-7
    name: Contact Form 7
    category: forms
  - slug: perfmatters
    name: Perfmatters
    category: performance

banned:
  - slug: wordfence
    reason: "Conflicts with Cloudflare WAF"
  - slug: nitropack
    reason: "Incompatible with O2O caching"
```

**Output:** Per-site: missing_required, banned_installed, non_standard, deactivated, outdated.

### 3.7 wpengine.environment

**Purpose:** Compare staging vs production for an install.

**Inputs:** `target` (domain or install name)

**What it does:**
1. WPE API: get both environments for the site
2. Compare: PHP version, WP version, plugin list (via MainWP or SSH)
3. Flag differences

**Output:** Side-by-side comparison with diffs highlighted.

### 3.8 wordpress.php_check

**Purpose:** Check PHP error logs via SSH.

**Inputs:** `target` (domain or install name). Optional: `lines` (default 200)

**What it does:**
1. SSH to install
2. `tail -n {lines}` on PHP error log
3. Parse for fatals, warnings, notices, deprecated
4. Categorize by severity and frequency
5. Identify top error-producing plugins (parse file paths)

**Output:** error_counts by severity, top_errors list, top_plugins causing errors.

### 3.9 wordpress.security_scan

**Purpose:** Basic security checks via SSH + WP-CLI.

**Inputs:** `target` (domain or install name)

**What it does:**
1. SSH + WP-CLI: `wp core verify-checksums` (detect modified core files)
2. SSH: check wp-config.php for debug mode, exposed credentials
3. SSH: check file permissions (wp-config should be 440/400)
4. SSH + WP-CLI: `wp user list --role=administrator` (audit admin users)
5. Check for known malware patterns in common locations

**Output:** checks list with pass/fail, issues found, recommendations.

### 3.10 wordpress.mainwp_client (shared, not a skill)

This is the MainWP client described in section 2.2 — used by plugin_audit and other WordPress skills. Not a standalone skill.

---

## 4. Configuration Files

**New:**
- `data/standards/required-plugins.yml` — required + banned plugin lists

**Updated:**
- `.env.example` — add `WPE_SSH_KEY_PATH=~/.ssh/wpengine_ed25519`

**Existing (already correct):**
- `WPE_API_USER`, `WPE_API_PASSWORD` in `.env.example`
- `MAINWP_URL`, `MAINWP_API_KEY` in `.env.example`

---

## 5. QA Strategy

### What Can Break

| Risk | Test |
|------|------|
| **WPE Basic auth wrong** | Mock 401, verify clear error |
| **WPE 60 req/min rate limit** | Mock 429 + X-RateLimit headers, verify backoff |
| **WPE pagination** | Mock multi-page installs (0/1/100/248) |
| **WPE Usage API null strings** | Mock `"null"` values (not JSON null), verify parsing |
| **SSH connection refused** | Mock paramiko AuthenticationException/socket.error |
| **SSH key not found** | Mock FileNotFoundError on key path |
| **SSH command timeout** | Mock paramiko timeout |
| **WP-CLI not available** | Mock exit_code=127, stderr="command not found" |
| **SSH error log massive** | Test tail with line limit, no full-file read |
| **MainWP dashboard offline** | Mock connection error, return None gracefully |
| **MainWP v2 not available** | Mock 404 on v2, fallback to v1 |
| **Plugin audit false positive** | Test with MU-plugins (always active, not in standard list) |
| **Staging env doesn't exist** | Mock single-environment install, handle gracefully |
| **Install-to-domain resolution miss** | Domain not in sites.json, fall back to API scan |

### Test Breakdown

| Component | Tests | Focus |
|-----------|-------|-------|
| `wpengine/client.py` | ~12 | Auth, pagination, rate limit, install lookup, domain resolution, error handling |
| `wpengine/ssh.py` | ~10 | Connect/disconnect, exec, wp_cli, tail_log, timeout, auth failure, key not found, WP-CLI missing |
| `wordpress/mainwp_client.py` | ~8 | Auth (bearer + legacy), pagination, site list, plugin list, v2→v1 fallback, graceful None |
| `wpengine.install_info` | ~4 | Single account, all accounts, with domains, empty |
| `wpengine.site_health` | ~5 | Healthy site, high errors, SSH unavailable fallback, usage metrics |
| `wpengine.cpu_monitor` | ~5 | Normal metrics, high req/visit flagged, high autoload, large DB, null values |
| `wpengine.backup` | ~4 | List backups, create backup, install not found, API error |
| `wpengine.cache_manage` | ~3 | Purge success, install not found, API error |
| `wpengine.plugin_audit` | ~6 | All compliant, missing required, banned installed, deactivated, non-standard, empty MainWP |
| `wpengine.environment` | ~4 | Match, PHP diff, plugin diff, no staging env |
| `wordpress.php_check` | ~5 | No errors, fatals found, warnings + plugin identification, SSH fail, empty log |
| `wordpress.security_scan` | ~5 | All pass, modified core files, debug enabled, bad permissions, admin audit |

**Total: ~71 tests**

---

## 6. File Structure

```
skills/
├── wpengine/
│   ├── __init__.py
│   ├── SKILL.md
│   ├── client.py              # WPE REST API client (singleton)
│   ├── ssh.py                 # SSH + WP-CLI client (paramiko + subprocess)
│   ├── install_info.py        # List installs with details
│   ├── site_health.py         # Combined health (API + SSH)
│   ├── cpu_monitor.py         # Usage metrics, CPU killer detection
│   ├── backup.py              # Create/list backups
│   ├── cache_manage.py        # Purge caches
│   ├── plugin_audit.py        # Plugin compliance check (uses MainWP)
│   └── environment.py         # Staging vs prod comparison
├── wordpress/
│   ├── __init__.py
│   ├── SKILL.md
│   ├── mainwp_client.py       # MainWP REST API client (singleton)
│   ├── php_check.py           # PHP error log analysis (SSH)
│   └── security_scan.py       # Security checks (SSH + WP-CLI)
data/
└── standards/
    └── required-plugins.yml    # Required + banned plugin lists
tests/
├── test_skills/
│   ├── test_wpe_client.py
│   ├── test_wpe_ssh.py
│   ├── test_mainwp_client.py
│   ├── test_wpe_install_info.py
│   ├── test_wpe_site_health.py
│   ├── test_wpe_cpu_monitor.py
│   ├── test_wpe_backup.py
│   ├── test_wpe_cache_manage.py
│   ├── test_wpe_plugin_audit.py
│   ├── test_wpe_environment.py
│   ├── test_wp_php_check.py
│   └── test_wp_security_scan.py
└── fixtures/
    ├── wpe_installs.json
    ├── wpe_install_single.json
    ├── wpe_domains.json
    ├── wpe_usage_metrics.json
    ├── wpe_usage_null_values.json
    ├── wpe_backups.json
    ├── mainwp_sites.json
    ├── mainwp_plugins.json
    ├── mainwp_updates.json
    └── ssh_error_log.txt
```

---

## 7. Build Order

Split into **3A** (clients) and **3B** (skills):

### Phase 3A: Clients
0. Add `paramiko>=3.0` to pyproject.toml dependencies
1. `data/standards/required-plugins.yml`
2. Test fixtures (WPE + MainWP + SSH)
3. `skills/wpengine/client.py` + tests (~12)
4. `skills/wpengine/ssh.py` + tests (~10)
5. `skills/wordpress/mainwp_client.py` + tests (~8)

### Phase 3B: Skills
6. `wpengine.install_info` + tests
7. `wpengine.site_health` + tests
8. `wpengine.cpu_monitor` + tests
9. `wpengine.backup` + tests
10. `wpengine.cache_manage` + tests
11. `wpengine.plugin_audit` + tests
12. `wpengine.environment` + tests
13. `wordpress.php_check` + tests
14. `wordpress.security_scan` + tests
15. SKILL.md documentation + final verification

**Milestone:** `fleet run wpengine.site_health --target drjones.com` shows health combining API + SSH data.
**Milestone:** `fleet run wpengine.cpu_monitor --target account-3` flags CPU-heavy sites.
**Milestone:** `fleet run wpengine.plugin_audit --target account-1` audits plugins against standard list.

---

## 8. Dependencies

```
# New
paramiko>=3.0           # SSH connections
asyncssh>=2.14          # Alternative: async SSH (if paramiko blocking is an issue)

# Already installed
httpx>=0.27.0
tenacity>=8.0
pyyaml>=6.0
```

**Decision: Start with paramiko.** If blocking becomes an issue in the agent loop (paramiko is sync), wrap in `asyncio.to_thread()`. Only switch to asyncssh if paramiko proves problematic.

---

## 9. Usage Examples

```bash
# WP Engine
fleet run wpengine.install_info --target account-3
fleet run wpengine.site_health --target drjones.com
fleet run wpengine.cpu_monitor --target account-3
fleet run wpengine.backup --target drjones.com
fleet run wpengine.cache_manage --target drjones.com

# WordPress (MainWP + SSH)
fleet run wpengine.plugin_audit --target account-1
fleet run wpengine.environment --target drjones.com
fleet run wordpress.php_check --target drjones.com
fleet run wordpress.security_scan --target drjones.com

# Agent usage
nkp ask "check all account-3 sites for high CPU"
nkp ask "which sites have PHP fatals this week"
nkp ask "audit plugins across all accounts"
nkp ask "compare staging and prod for drjones.com"
```

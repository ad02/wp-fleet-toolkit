# O2O Lite Completion Pipeline -- Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Python script that pushes O2O Lite settings to 177 non-compliant Cloudflare zones, installs the CF WordPress plugin via WPE SSH, and verifies everything works.

**Architecture:** Single Python script (`scripts/o2o_pipeline.py`) with 5 sequential phases: Qualify, Configure, Plugin, Verify, Report. Each phase processes sites one-at-a-time with state persistence for crash recovery. No async -- synchronous `urllib.request` for CF API and `subprocess` for SSH.

**Tech Stack:** Python 3.13 stdlib (`urllib.request`, `subprocess`, `json`, `csv`, `argparse`), WP Engine SSH/WP-CLI, Cloudflare REST API v4.

**Spec:** `docs/superpowers/specs/2026-04-08-o2o-lite-pipeline-design.md`

---

## File Structure

| File | Responsibility |
|------|---------------|
| `scripts/o2o_pipeline.py` | Main pipeline script -- CLI, orchestration, state management |
| `scripts/o2o_lib/qualify.py` | Phase 1: Cross-check Monday/WPE/CF/MainWP, detect Divi/NitroPack/APO |
| `scripts/o2o_lib/configure.py` | Phase 2: Push CF API settings, DNS proxy check, cache rules |
| `scripts/o2o_lib/plugin.py` | Phase 3: SSH/WP-CLI install CF plugin, set credentials, enable auto-purge |
| `scripts/o2o_lib/verify.py` | Phase 4: QA checks via curl + CF API |
| `scripts/o2o_lib/report.py` | Phase 5: Generate CSV/JSON reports |
| `scripts/o2o_lib/api.py` | Shared: CF API client, WPE API client, SSH helper, .env loader |
| `scripts/o2o_lib/__init__.py` | Package init |
| `data/reports/o2o-qualified-sites.json` | Phase 1 output (generated) |
| `data/reports/o2o-pipeline-results-{date}.csv` | Phase 5 output (generated) |
| `data/reports/o2o-pipeline-summary-{date}.json` | Phase 5 output (generated) |
| `data/reports/o2o-pipeline-state-{date}.json` | State file for resume (generated) |

---

## Task 1: Shared API Helpers (`scripts/o2o_lib/api.py`)

**Files:**
- Create: `scripts/o2o_lib/__init__.py`
- Create: `scripts/o2o_lib/api.py`

- [ ] **Step 1: Create package init**

```python
# scripts/o2o_lib/__init__.py
```

Empty file to make it a package.

- [ ] **Step 2: Write the API helpers**

Create `scripts/o2o_lib/api.py` with:

```python
"""Shared API clients for O2O pipeline."""
import json
import os
import ssl
import subprocess
import time
import urllib.request
from pathlib import Path

# Load .env from project root
ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

CF_TOKEN = os.environ.get("CF_API_TOKEN", "")
WPE_API_USER = os.environ.get("WPE_API_USER", "")
WPE_API_PASSWORD = os.environ.get("WPE_API_PASSWORD", "")
SSH_KEY = os.path.expanduser(os.environ.get("WPE_SSH_KEY_PATH", "~/.ssh/wpengine_ed25519"))
MAINWP_URL = os.environ.get("MAINWP_URL", "")
MAINWP_API_KEY = os.environ.get("MAINWP_API_KEY", "")

CF_PLUGIN_EMAIL = "sysadmins@example.com"
CF_PLUGIN_API_KEY = "OH8j2mym4X8g5iPtaxJ6_9XA0hesqBO3uEubIrkd"

SSL_CTX = ssl.create_default_context()
# For MainWP self-signed cert
SSL_CTX_NOVERIFY = ssl.create_default_context()
SSL_CTX_NOVERIFY.check_hostname = False
SSL_CTX_NOVERIFY.verify_mode = ssl.CERT_NONE


def cf_api(method: str, path: str, data: dict | None = None) -> dict:
    """Call Cloudflare API v4. Returns parsed JSON response."""
    url = f"https://api.cloudflare.com/client/v4{path}"
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, method=method, headers={
        "Authorization": f"Bearer {CF_TOKEN}",
        "Content-Type": "application/json"
    })
    try:
        resp = urllib.request.urlopen(req, context=SSL_CTX, timeout=30)
        return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"success": False, "error": str(e)}
    except Exception as e:
        return {"success": False, "error": str(e)}


def cf_api_retry(method: str, path: str, data: dict | None = None, retries: int = 3) -> dict:
    """CF API with retry on 429/5xx."""
    for attempt in range(retries):
        result = cf_api(method, path, data)
        if result.get("success"):
            return result
        error_str = str(result.get("errors", result.get("error", "")))
        if "429" in error_str or "500" in error_str or "502" in error_str:
            wait = min(5 * (2 ** attempt), 60)
            time.sleep(wait)
            continue
        return result  # non-retryable error
    return result


def wpe_api(path: str) -> dict:
    """Call WP Engine API v1. Returns parsed JSON response."""
    import base64
    auth = base64.b64encode(f"{WPE_API_USER}:{WPE_API_PASSWORD}".encode()).decode()
    req = urllib.request.Request(
        f"https://api.wpengineapi.com/v1{path}",
        headers={"Authorization": f"Basic {auth}"}
    )
    try:
        resp = urllib.request.urlopen(req, context=SSL_CTX, timeout=30)
        return json.loads(resp.read())
    except Exception as e:
        return {"error": str(e)}


def mainwp_api(path: str) -> dict:
    """Call MainWP REST API. Returns parsed JSON response."""
    req = urllib.request.Request(
        f"{MAINWP_URL}{path}",
        headers={"Authorization": f"Bearer {MAINWP_API_KEY}", "Content-Type": "application/json"}
    )
    try:
        resp = urllib.request.urlopen(req, context=SSL_CTX_NOVERIFY, timeout=30)
        return json.loads(resp.read())
    except Exception as e:
        return {"error": str(e)}


def ssh_cmd(install: str, cmd: str, timeout: int = 45, input_data: str | None = None) -> tuple[str, int]:
    """Run WP-CLI command on WPE install via SSH. Returns (stdout, returncode)."""
    ssh_args = [
        "ssh", "-o", "ConnectTimeout=15", "-o", "StrictHostKeyChecking=no",
        "-o", "BatchMode=yes", "-i", SSH_KEY,
        f"{install}@{install}.ssh.wpengine.net", cmd
    ]
    try:
        result = subprocess.run(
            ssh_args, input=input_data, capture_output=True, text=True, timeout=timeout
        )
        # Filter PHP warnings
        out = "\n".join(
            l for l in result.stdout.splitlines()
            if "PHP Warning" not in l and "Warning: " not in l
        ).strip()
        return out, result.returncode
    except subprocess.TimeoutExpired:
        return "SSH timeout", -1
    except Exception as e:
        return str(e), -1


def ssh_cmd_retry(install: str, cmd: str, retries: int = 3, **kwargs) -> tuple[str, int]:
    """SSH command with retry on timeout."""
    for attempt in range(retries):
        out, rc = ssh_cmd(install, cmd, **kwargs)
        if rc != -1:  # not a timeout/connection error
            return out, rc
        time.sleep(5 * (attempt + 1))
    return out, rc


def curl_headers(url: str) -> str:
    """Get HTTP headers from URL via curl."""
    try:
        result = subprocess.run(
            ["curl", "-sI", "-m", "15", url],
            capture_output=True, text=True, timeout=20
        )
        return result.stdout
    except Exception:
        return ""


def curl_body(url: str) -> str:
    """Get HTTP body from URL via curl (for Divi detection)."""
    try:
        result = subprocess.run(
            ["curl", "-s", "-m", "15", url],
            capture_output=True, timeout=20
        )
        return result.stdout.decode("utf-8", errors="ignore")
    except Exception:
        return ""


def log(msg: str, level: str = "INFO"):
    """Simple logger."""
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] [{level}] {msg}")
```

- [ ] **Step 3: Verify helpers load correctly**

Run: `cd d:/wp-fleet-toolkit && python3 -c "from scripts.o2o_lib.api import cf_api, wpe_api, ssh_cmd, log; log('Helpers loaded OK')"`

Expected: `[HH:MM:SS] [INFO] Helpers loaded OK`

- [ ] **Step 4: Commit**

```bash
git add scripts/o2o_lib/__init__.py scripts/o2o_lib/api.py
git commit -m "feat(o2o): add shared API helpers for O2O pipeline"
```

---

## Task 2: Phase 1 -- Qualify (`scripts/o2o_lib/qualify.py`)

**Files:**
- Create: `scripts/o2o_lib/qualify.py`

- [ ] **Step 1: Write qualification module**

Create `scripts/o2o_lib/qualify.py`:

```python
"""Phase 1: Qualify sites for O2O pipeline."""
import json
import time
from urllib.parse import urlparse
from pathlib import Path
from .api import cf_api, wpe_api, mainwp_api, curl_body, curl_headers, log

ACTIVE_STATUSES = {
    "Active", "Other Services", "Change Freeze",
    "Implementation", "Live - In Redesign", "PPC only Live"
}
FLAG_STATUSES = {"Notified to Cancel"}
SKIP_STATUSES = {
    "Cancelled", "Stop Work", "Terminated",
    "Collections/Site Lock", "Stalled", "Did Not Launch", "Site Lock"
}

COMPLIANCE_REPORT = Path("data/reports/o2o-compliance-20260330-1848.json")
OUTPUT_FILE = Path("data/reports/o2o-qualified-sites.json")


def load_177_domains() -> list[dict]:
    """Load non-compliant domains from compliance audit."""
    with open(COMPLIANCE_REPORT) as f:
        data = json.load(f)
    return [r for r in data["results"] if not r["compliant"]]


def load_monday_accounts() -> dict[str, str]:
    """Load Monday.com accounts -> {domain: status}.
    Uses the data we already exported in this session."""
    # Read from the cross-reference CSV we generated
    import csv
    monday_map = {}
    
    # First try the monday data from the pipeline test
    monday_script = Path("scripts/monday_vs_mainwp.py")
    
    # Use the hardcoded Monday data from the qualification CSV
    mainwp_check = Path("data/reports/cf-not-o2o-mainwp-check.csv")
    if mainwp_check.exists():
        with open(mainwp_check) as f:
            for row in csv.DictReader(f):
                monday_map[row["Domain"].lower()] = "Active"  # default
    
    # Also load from the Monday gaps report for status info
    gaps = Path("data/reports/monday-vs-mainwp-gaps.csv")
    if gaps.exists():
        with open(gaps) as f:
            for row in csv.DictReader(f):
                monday_map[row["Domain"].lower()] = row.get("Monday Status", "Active")
    
    return monday_map


def load_wpe_installs() -> dict[str, str]:
    """Load all WPE installs -> {domain: install_name}."""
    log("Loading WP Engine installs...")
    domain_to_install = {}
    offset = 0
    while True:
        data = wpe_api(f"/installs?limit=100&offset={offset}")
        results = data.get("results", [])
        if not results:
            break
        for inst in results:
            primary = inst.get("primary_domain", "").replace("www.", "").lower()
            if primary:
                domain_to_install[primary] = inst["name"]
        count = data.get("count", 0)
        offset += 100
        if offset >= count:
            break
    log(f"  Found {len(domain_to_install)} WPE installs")
    return domain_to_install


def load_mainwp_sites() -> dict[str, int]:
    """Load MainWP sites -> {domain: site_id}."""
    log("Loading MainWP sites...")
    domain_to_id = {}
    page = 1
    while True:
        data = mainwp_api(f"/wp-json/mainwp/v2/sites?per_page=100&page={page}")
        sites = data.get("data", [])
        if isinstance(sites, dict):
            sites = list(sites.values())
        if not sites:
            break
        for s in sites:
            domain = urlparse(s.get("url", "")).netloc.replace("www.", "").lower().strip("/")
            if domain:
                domain_to_id[domain] = s["id"]
        total = int(data.get("total", 0))
        if len(domain_to_id) >= total:
            break
        page += 1
    log(f"  Found {len(domain_to_id)} MainWP sites")
    return domain_to_id


def check_nitropack(domain: str, mainwp_sites: dict, mainwp_id: int | None) -> bool:
    """Check if site has active NitroPack. Returns True if NitroPack active."""
    # Via MainWP if available
    if mainwp_id:
        data = mainwp_api(f"/wp-json/mainwp/v2/sites/{mainwp_id}/plugins")
        plugins = data.get("data", [])
        if isinstance(plugins, list):
            for p in plugins:
                if "nitro" in p.get("slug", "").lower() and p.get("active"):
                    return True
    
    # Fallback: check HTTP headers
    headers = curl_headers(f"https://www.{domain}")
    if "x-nitro" in headers.lower():
        return True
    
    return False


def check_divi(domain: str) -> bool:
    """Check if site uses Divi theme."""
    body = curl_body(f"https://www.{domain}")
    return any(x in body.lower() for x in ["et-boc", "et_pb_", "divi"])


def check_apo(zone_id: str) -> bool:
    """Check if APO is enabled on zone."""
    r = cf_api("GET", f"/zones/{zone_id}/settings/automatic_platform_optimization")
    if not r.get("success"):
        return False
    result = r.get("result", {})
    value = result.get("value", {})
    if isinstance(value, str):
        return False
    return value.get("enabled", False)


def run_qualify(dry_run: bool = True, single_site: str | None = None) -> list[dict]:
    """Run Phase 1: Qualify all 177 sites. Returns qualified site list."""
    log("=" * 60)
    log("PHASE 1: QUALIFY")
    log("=" * 60)
    
    # Load data sources
    non_compliant = load_177_domains()
    wpe_installs = load_wpe_installs()
    mainwp_sites = load_mainwp_sites()
    
    # Filter to single site if specified
    if single_site:
        non_compliant = [r for r in non_compliant if r["domain"] == single_site]
    
    qualified = []
    skipped = []
    
    for i, site in enumerate(non_compliant):
        domain = site["domain"]
        zone_id = site["zone_id"]
        
        log(f"  [{i+1}/{len(non_compliant)}] {domain}")
        
        result = {
            "domain": domain,
            "zone_id": zone_id,
            "wpe_install": None,
            "monday_status": None,
            "has_nitropack": False,
            "is_divi": False,
            "has_apo": False,
            "in_mainwp": domain in mainwp_sites,
            "mainwp_id": mainwp_sites.get(domain),
            "qualification": "PASS",
            "skip_reason": None,
            "existing_checks": site.get("checks", {}),
        }
        
        # 1. Find WPE install
        install = wpe_installs.get(domain)
        if install:
            result["wpe_install"] = install
        else:
            result["wpe_install"] = None
            # Don't skip -- still apply CF settings, just skip Phase 3
        
        # 2. Check DNS (www CNAME to wp.wpenginepowered.com)
        dns_r = cf_api("GET", f"/zones/{zone_id}/dns_records?name=www.{domain}&type=CNAME")
        www_ok = False
        if dns_r.get("success"):
            for rec in dns_r.get("result", []):
                if rec.get("type") == "CNAME" and "wpenginepowered.com" in rec.get("content", ""):
                    www_ok = True
                    result["www_proxied"] = rec.get("proxied", False)
                    result["www_record_id"] = rec.get("id")
                    break
        
        if not www_ok:
            result["qualification"] = "SKIP"
            result["skip_reason"] = "DNS not ready (no www CNAME to wp.wpenginepowered.com)"
            skipped.append(result)
            log(f"    SKIP: {result['skip_reason']}")
            continue
        
        # 3. Check NitroPack (only if in MainWP)
        if not dry_run:
            result["has_nitropack"] = check_nitropack(domain, mainwp_sites, result["mainwp_id"])
            if result["has_nitropack"]:
                log(f"    FLAG: NitroPack active -- will skip cache rule")
        
        # 4. Check Divi
        if not dry_run:
            result["is_divi"] = check_divi(domain)
            if result["is_divi"]:
                log(f"    FLAG: Divi theme detected")
        
        # 5. Check APO
        if not dry_run:
            result["has_apo"] = check_apo(zone_id)
            if result["has_apo"]:
                log(f"    FLAG: APO enabled -- will disable")
        
        qualified.append(result)
        log(f"    PASS (install: {install or 'N/A'})")
        
        time.sleep(0.5)  # rate limit
    
    # Save results
    all_results = qualified + skipped
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w") as f:
        json.dump(all_results, f, indent=2)
    
    log(f"\nPhase 1 Summary: {len(qualified)} qualified, {len(skipped)} skipped")
    log(f"  Results saved to {OUTPUT_FILE}")
    
    return qualified
```

- [ ] **Step 2: Test qualification loads and parses data**

Run: `cd d:/wp-fleet-toolkit && python3 -c "from scripts.o2o_lib.qualify import load_177_domains; sites = load_177_domains(); print(f'{len(sites)} non-compliant sites loaded')"`

Expected: `177 non-compliant sites loaded`

- [ ] **Step 3: Commit**

```bash
git add scripts/o2o_lib/qualify.py
git commit -m "feat(o2o): add Phase 1 qualification module"
```

---

## Task 3: Phase 2 -- Configure (`scripts/o2o_lib/configure.py`)

**Files:**
- Create: `scripts/o2o_lib/configure.py`

- [ ] **Step 1: Write configure module**

Create `scripts/o2o_lib/configure.py`:

```python
"""Phase 2: Push O2O Lite settings via Cloudflare API."""
import time
from .api import cf_api, cf_api_retry, log


def enable_www_proxy(zone_id: str, record_id: str, domain: str, dry_run: bool) -> bool:
    """Enable proxy (orange cloud) on www CNAME record."""
    if dry_run:
        log(f"    [DRY RUN] Would enable proxy on www.{domain}")
        return True
    r = cf_api_retry("PATCH", f"/zones/{zone_id}/dns_records/{record_id}", {"proxied": True})
    ok = r.get("success", False)
    log(f"    Enable www proxy: {'OK' if ok else 'FAIL'}")
    return ok


def push_setting(zone_id: str, name: str, method: str, path: str, data: dict, dry_run: bool) -> bool:
    """Push a single CF setting. Returns True if successful."""
    if dry_run:
        log(f"    [DRY RUN] {name}")
        return True
    r = cf_api_retry(method, path, data)
    ok = r.get("success", False)
    if not ok:
        errors = r.get("errors", r.get("error", "unknown"))
        log(f"    {name}: FAIL - {str(errors)[:100]}", "ERROR")
    else:
        log(f"    {name}: OK")
    return ok


def create_cache_rule(zone_id: str, domain: str, is_divi: bool, dry_run: bool) -> bool:
    """Create HTML cache rule for the zone."""
    if dry_run:
        log(f"    [DRY RUN] Cache Rule ({'Divi' if is_divi else 'Standard'})")
        return True
    
    # Check if rule already exists
    existing = cf_api("GET", f"/zones/{zone_id}/rulesets/phases/http_request_cache_settings/entrypoint")
    if existing.get("success") and existing.get("result", {}).get("rules"):
        log(f"    Cache Rule: Already exists, skipping")
        return True
    
    # Build expression
    expr = f'(http.host eq "www.{domain}" and not starts_with(http.request.uri.path, "/wp-") and not http.cookie contains "wordpress_logged_in"'
    if is_divi:
        expr += ' and not http.request.uri.query contains "et_fb" and not http.request.uri.query contains "et_bfb" and not http.request.uri.query contains "et_pb_preview"'
    expr += ")"
    
    ruleset_data = {
        "rules": [{
            "expression": expr,
            "description": "Cache HTML (exclude WP)",
            "action": "set_cache_settings",
            "action_parameters": {
                "cache": True,
                "edge_ttl": {"mode": "override_origin", "default": 7200},
                "browser_ttl": {"mode": "respect_origin"}
            }
        }]
    }
    
    r = cf_api_retry("PUT", f"/zones/{zone_id}/rulesets/phases/http_request_cache_settings/entrypoint", ruleset_data)
    ok = r.get("success", False)
    label = "Divi" if is_divi else "Standard"
    if ok:
        log(f"    Cache Rule ({label}): Created OK")
    else:
        log(f"    Cache Rule ({label}): FAIL - {str(r.get('errors', ''))[:100]}", "ERROR")
    return ok


def run_configure(qualified_sites: list[dict], dry_run: bool = True) -> list[dict]:
    """Run Phase 2: Push CF settings to all qualified sites."""
    log("=" * 60)
    log("PHASE 2: CONFIGURE")
    log("=" * 60)
    
    for i, site in enumerate(qualified_sites):
        domain = site["domain"]
        z = site["zone_id"]
        
        log(f"\n  [{i+1}/{len(qualified_sites)}] {domain}")
        site["phase2"] = {}
        
        # Step 0: DNS proxy gate
        if not site.get("www_proxied", True):
            record_id = site.get("www_record_id")
            if record_id:
                site["phase2"]["www_proxy"] = enable_www_proxy(z, record_id, domain, dry_run)
            else:
                log(f"    SKIP: No www record ID", "WARN")
                site["phase2"]["www_proxy"] = False
        else:
            site["phase2"]["www_proxy"] = True
        
        # Settings 1-7
        settings = [
            ("SSL Strict", "PATCH", f"/zones/{z}/settings/ssl", {"value": "strict"}),
            ("Always HTTPS", "PATCH", f"/zones/{z}/settings/always_use_https", {"value": "on"}),
            ("HSTS", "PATCH", f"/zones/{z}/settings/security_header", {
                "value": {"strict_transport_security": {
                    "enabled": True, "max_age": 31536000,
                    "include_subdomains": True, "nosniff": True
                }}
            }),
            ("Rocket Loader OFF", "PATCH", f"/zones/{z}/settings/rocket_loader", {"value": "off"}),
            ("Early Hints ON", "PATCH", f"/zones/{z}/settings/early_hints", {"value": "on"}),
            ("Minify OFF", "PATCH", f"/zones/{z}/settings/minify", {"value": {"css": "off", "html": "off", "js": "off"}}),
            ("Smart Tiered Cache", "PATCH", f"/zones/{z}/cache/tiered_cache_smart_topology_enable", {"value": "on"}),
        ]
        
        for name, method, path, data in settings:
            site["phase2"][name] = push_setting(z, name, method, path, data, dry_run)
        
        # 8. AI Bot Protection
        site["phase2"]["AI Bots"] = push_setting(
            z, "AI Bot Protection", "PUT", f"/zones/{z}/bot_management",
            {"ai_bots_protection": "disabled"}, dry_run
        )
        
        # 9. Disable APO if needed
        if site.get("has_apo"):
            site["phase2"]["APO Off"] = push_setting(
                z, "Disable APO", "PATCH",
                f"/zones/{z}/settings/automatic_platform_optimization",
                {"value": {"enabled": False, "cf": False, "wordpress": False,
                           "wp_plugin": False, "hostnames": [], "cache_by_device_type": False}},
                dry_run
            )
        else:
            site["phase2"]["APO Off"] = True
        
        # 10. Cache Rule (skip for NitroPack)
        if site.get("has_nitropack"):
            log(f"    Cache Rule: SKIPPED (NitroPack active)")
            site["phase2"]["Cache Rule"] = "SKIPPED"
        else:
            site["phase2"]["Cache Rule"] = create_cache_rule(z, domain, site.get("is_divi", False), dry_run)
        
        # Summary for this site
        results = site["phase2"]
        passed = sum(1 for v in results.values() if v is True or v == "SKIPPED")
        total = len(results)
        log(f"    Phase 2: {passed}/{total} passed")
        
        time.sleep(1)  # rate limit between zones
    
    total_pass = sum(1 for s in qualified_sites if all(
        v is True or v == "SKIPPED" for v in s.get("phase2", {}).values()
    ))
    log(f"\nPhase 2 Summary: {total_pass}/{len(qualified_sites)} fully configured")
    
    return qualified_sites
```

- [ ] **Step 2: Commit**

```bash
git add scripts/o2o_lib/configure.py
git commit -m "feat(o2o): add Phase 2 CF configuration module"
```

---

## Task 4: Phase 3 -- Plugin (`scripts/o2o_lib/plugin.py`)

**Files:**
- Create: `scripts/o2o_lib/plugin.py`

- [ ] **Step 1: Write plugin install module**

Create `scripts/o2o_lib/plugin.py`:

```python
"""Phase 3: Install CF WordPress plugin via WP Engine SSH/WP-CLI."""
import time
from .api import ssh_cmd_retry, CF_PLUGIN_EMAIL, CF_PLUGIN_API_KEY, log

PURGE_JSON = '{"id":"plugin_specific_cache","value":"on","editable":true,"modified_on":"2026-04-08"}'


def install_plugin(install: str, dry_run: bool) -> dict:
    """Install and configure CF plugin on a WPE site. Returns step results."""
    results = {}
    
    if dry_run:
        log(f"    [DRY RUN] Would install CF plugin on {install}")
        return {k: True for k in ["install", "email", "api_key", "auto_purge", "verify_email", "verify_active"]}
    
    # 1. Check if already installed
    out, rc = ssh_cmd_retry(install, "wp plugin is-installed cloudflare")
    if rc == 0:
        log(f"    CF Plugin: Already installed")
        # Make sure it's active
        out2, rc2 = ssh_cmd_retry(install, "wp plugin is-active cloudflare")
        if rc2 != 0:
            out3, rc3 = ssh_cmd_retry(install, "wp plugin activate cloudflare")
            results["install"] = rc3 == 0
            log(f"    Activated: {'OK' if rc3 == 0 else 'FAIL'}")
        else:
            results["install"] = True
    else:
        out, rc = ssh_cmd_retry(install, "wp plugin install cloudflare --activate")
        results["install"] = rc == 0
        if rc != 0:
            log(f"    Install: FAIL - {out[:80]}", "ERROR")
        else:
            log(f"    Install+Activate: OK")
    
    # 2. Set email
    out, rc = ssh_cmd_retry(install, f"wp option update cloudflare_api_email '{CF_PLUGIN_EMAIL}'")
    results["email"] = "Success" in out
    log(f"    Set Email: {'OK' if results['email'] else 'FAIL'}")
    
    # 3. Set API key
    out, rc = ssh_cmd_retry(install, f"wp option update cloudflare_api_key '{CF_PLUGIN_API_KEY}'")
    results["api_key"] = "Success" in out
    log(f"    Set API Key: {'OK' if results['api_key'] else 'FAIL'}")
    
    # 4. Enable auto-purge (via stdin for JSON)
    out, rc = ssh_cmd_retry(install, "wp option update plugin_specific_cache --format=json",
                            input_data=PURGE_JSON)
    results["auto_purge"] = "Success" in out
    log(f"    Auto-purge: {'OK' if results['auto_purge'] else 'FAIL'}")
    
    # 5. Verify
    out, rc = ssh_cmd_retry(install, "wp option get cloudflare_api_email")
    results["verify_email"] = CF_PLUGIN_EMAIL in out
    
    out2, rc2 = ssh_cmd_retry(install, "wp plugin list --name=cloudflare --field=status")
    results["verify_active"] = "active" in out2
    
    log(f"    Verify: email={'OK' if results['verify_email'] else 'FAIL'}, active={'OK' if results['verify_active'] else 'FAIL'}")
    
    return results


def run_plugin(qualified_sites: list[dict], dry_run: bool = True) -> list[dict]:
    """Run Phase 3: Install CF plugin on all qualified WPE sites."""
    log("=" * 60)
    log("PHASE 3: PLUGIN INSTALL")
    log("=" * 60)
    
    installed = 0
    skipped = 0
    failed = 0
    
    for i, site in enumerate(qualified_sites):
        domain = site["domain"]
        install = site.get("wpe_install")
        
        log(f"\n  [{i+1}/{len(qualified_sites)}] {domain}")
        
        if not install:
            log(f"    SKIP: No WPE install found")
            site["phase3"] = {"skipped": True, "reason": "no WPE install"}
            skipped += 1
            continue
        
        site["phase3"] = install_plugin(install, dry_run)
        
        passed = sum(1 for v in site["phase3"].values() if v is True)
        total = len(site["phase3"])
        log(f"    Phase 3: {passed}/{total} passed")
        
        if passed == total:
            installed += 1
        else:
            failed += 1
        
        time.sleep(2)  # pause between SSH sessions
    
    log(f"\nPhase 3 Summary: {installed} installed, {skipped} skipped, {failed} failed")
    
    return qualified_sites
```

- [ ] **Step 2: Commit**

```bash
git add scripts/o2o_lib/plugin.py
git commit -m "feat(o2o): add Phase 3 plugin install module"
```

---

## Task 5: Phase 4 -- Verify (`scripts/o2o_lib/verify.py`)

**Files:**
- Create: `scripts/o2o_lib/verify.py`

- [ ] **Step 1: Write verification module**

Create `scripts/o2o_lib/verify.py`:

```python
"""Phase 4: QA verification of O2O configuration."""
import time
from .api import cf_api, curl_headers, ssh_cmd_retry, log


def run_verify(qualified_sites: list[dict], dry_run: bool = True) -> list[dict]:
    """Run Phase 4: Verify O2O config on all qualified sites."""
    log("=" * 60)
    log("PHASE 4: VERIFY")
    log("=" * 60)
    
    if dry_run:
        log("  [DRY RUN] Skipping verification")
        for site in qualified_sites:
            site["phase4"] = {"dry_run": True}
            site["overall"] = "DRY_RUN"
        return qualified_sites
    
    for i, site in enumerate(qualified_sites):
        domain = site["domain"]
        z = site["zone_id"]
        install = site.get("wpe_install")
        
        log(f"\n  [{i+1}/{len(qualified_sites)}] {domain}")
        qa = {}
        
        # 1. Site loads
        h = curl_headers(f"https://www.{domain}")
        first_line = h.split("\r\n")[0] if h else ""
        qa["site_loads"] = " 200" in first_line
        log(f"    Site loads: {first_line.strip()[:60]}: {'OK' if qa['site_loads'] else 'CHECK'}")
        
        # 2. CF proxy active
        qa["cf_proxy"] = "cf-ray" in h.lower()
        log(f"    CF proxy: {'OK' if qa['cf_proxy'] else 'FAIL'}")
        
        # 3. Cache HIT (warm + check)
        _ = curl_headers(f"https://www.{domain}")  # warm
        time.sleep(1)
        h2 = curl_headers(f"https://www.{domain}")
        qa["cache_hit"] = "cf-cache-status: HIT" in h2
        status = "HIT" if qa["cache_hit"] else ("MISS" if "MISS" in h2 else "DYNAMIC" if "DYNAMIC" in h2 else "OTHER")
        log(f"    Cache (2nd req): {status}: {'OK' if qa['cache_hit'] else 'WARMUP'}")
        
        # 4. wp-login not cached
        h3 = curl_headers(f"https://www.{domain}/wp-login.php")
        wp_status = "DYNAMIC" if "DYNAMIC" in h3 else ("BYPASS" if "BYPASS" in h3 else "CACHED")
        qa["wplogin_safe"] = wp_status in ("DYNAMIC", "BYPASS")
        log(f"    wp-login: {wp_status}: {'OK' if qa['wplogin_safe'] else 'FAIL'}")
        
        # 5. HTTPS redirect
        h4 = curl_headers(f"http://www.{domain}")
        qa["https_redir"] = "301" in h4 or "location: https://" in h4.lower()
        log(f"    HTTPS redirect: {'OK' if qa['https_redir'] else 'CHECK'}")
        
        # 6-9. API verifications
        r = cf_api("GET", f"/zones/{z}/settings/ssl")
        qa["ssl_api"] = r.get("result", {}).get("value") == "strict"
        log(f"    SSL (API): {'OK' if qa['ssl_api'] else 'FAIL'}")
        
        r = cf_api("GET", f"/zones/{z}/settings/security_header")
        hsts_on = r.get("result", {}).get("value", {}).get("strict_transport_security", {}).get("enabled", False)
        qa["hsts_api"] = hsts_on
        log(f"    HSTS (API): {'OK' if qa['hsts_api'] else 'FAIL'}")
        
        r = cf_api("GET", f"/zones/{z}/cache/tiered_cache_smart_topology_enable")
        qa["stc_api"] = r.get("result", {}).get("value") == "on"
        log(f"    Tiered Cache (API): {'OK' if qa['stc_api'] else 'FAIL'}")
        
        r = cf_api("GET", f"/zones/{z}/bot_management")
        qa["ai_bots_api"] = r.get("result", {}).get("ai_bots_protection") == "disabled"
        log(f"    AI Bots (API): {'OK' if qa['ai_bots_api'] else 'FAIL'}")
        
        # 10-11. Plugin checks (only if WPE install exists)
        if install:
            out, rc = ssh_cmd_retry(install, "wp plugin is-active cloudflare")
            qa["plugin_active"] = rc == 0
            log(f"    Plugin active: {'OK' if qa['plugin_active'] else 'FAIL'}")
            
            out, rc = ssh_cmd_retry(install, "wp option get plugin_specific_cache --format=json")
            qa["auto_purge"] = '"value":"on"' in out or '"value": "on"' in out
            log(f"    Auto-purge: {'OK' if qa['auto_purge'] else 'FAIL'}")
        
        site["phase4"] = qa
        
        # Overall score
        critical = all(qa.get(k, True) for k in ["site_loads", "cf_proxy", "ssl_api"])
        passed = sum(1 for v in qa.values() if v)
        total = len(qa)
        
        if passed == total:
            site["overall"] = "PASS"
        elif critical and passed >= total - 2:
            site["overall"] = "PASS"
        elif critical:
            site["overall"] = "PARTIAL"
        else:
            site["overall"] = "FAIL"
        
        log(f"    Phase 4: {passed}/{total} -- {site['overall']}")
        
        time.sleep(1)
    
    pass_count = sum(1 for s in qualified_sites if s.get("overall") in ("PASS",))
    partial = sum(1 for s in qualified_sites if s.get("overall") == "PARTIAL")
    fail = sum(1 for s in qualified_sites if s.get("overall") == "FAIL")
    log(f"\nPhase 4 Summary: {pass_count} PASS, {partial} PARTIAL, {fail} FAIL")
    
    return qualified_sites
```

- [ ] **Step 2: Commit**

```bash
git add scripts/o2o_lib/verify.py
git commit -m "feat(o2o): add Phase 4 verification module"
```

---

## Task 6: Phase 5 -- Report (`scripts/o2o_lib/report.py`)

**Files:**
- Create: `scripts/o2o_lib/report.py`

- [ ] **Step 1: Write report module**

Create `scripts/o2o_lib/report.py`:

```python
"""Phase 5: Generate pipeline reports."""
import csv
import json
import time
from datetime import datetime
from pathlib import Path
from .api import log

REPORTS_DIR = Path("data/reports")


def run_report(qualified_sites: list[dict], skipped_sites: list[dict] | None = None) -> None:
    """Generate CSV and JSON reports from pipeline results."""
    log("=" * 60)
    log("PHASE 5: REPORT")
    log("=" * 60)
    
    date_str = datetime.now().strftime("%Y%m%d")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    
    # 1. Detailed CSV
    csv_path = REPORTS_DIR / f"o2o-pipeline-results-{date_str}.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Domain", "Zone ID", "WPE Install", "www Proxied",
            "NitroPack", "Divi", "Phase2 (CF)", "Phase3 (Plugin)",
            "Phase4 (QA)", "Overall", "Notes"
        ])
        
        for site in qualified_sites:
            p2 = site.get("phase2", {})
            p3 = site.get("phase3", {})
            p4 = site.get("phase4", {})
            
            p2_pass = sum(1 for v in p2.values() if v is True or v == "SKIPPED")
            p2_total = len(p2) if p2 else 0
            p3_pass = sum(1 for v in p3.values() if v is True) if not p3.get("skipped") else 0
            p3_total = len(p3) if not p3.get("skipped") else 0
            p4_pass = sum(1 for v in p4.values() if v is True)
            p4_total = len(p4) if p4 else 0
            
            notes = []
            if site.get("has_nitropack"):
                notes.append("NitroPack: cache rule skipped")
            if site.get("is_divi"):
                notes.append("Divi theme")
            if p3.get("skipped"):
                notes.append(f"Plugin skipped: {p3.get('reason', '')}")
            
            # Collect failed checks
            for phase_name, phase_data in [("P2", p2), ("P3", p3), ("P4", p4)]:
                for k, v in phase_data.items():
                    if v is False:
                        notes.append(f"{phase_name}:{k}")
            
            writer.writerow([
                site["domain"], site["zone_id"], site.get("wpe_install", ""),
                site.get("www_proxied", ""), site.get("has_nitropack", False),
                site.get("is_divi", False),
                f"{p2_pass}/{p2_total}", f"{p3_pass}/{p3_total}" if p3_total else "SKIP",
                f"{p4_pass}/{p4_total}" if p4_total else "N/A",
                site.get("overall", "?"), "; ".join(notes)
            ])
    
    log(f"  CSV: {csv_path}")
    
    # 2. Summary JSON
    summary = {
        "date": datetime.now().isoformat(),
        "total_input": len(qualified_sites) + (len(skipped_sites) if skipped_sites else 0),
        "qualified": len(qualified_sites),
        "skipped": len(skipped_sites) if skipped_sites else 0,
        "phase2_pass": sum(1 for s in qualified_sites if all(
            v is True or v == "SKIPPED" for v in s.get("phase2", {}).values()
        )),
        "phase3_pass": sum(1 for s in qualified_sites if all(
            v is True for v in s.get("phase3", {}).values()
        ) and not s.get("phase3", {}).get("skipped")),
        "phase3_skip": sum(1 for s in qualified_sites if s.get("phase3", {}).get("skipped")),
        "phase4_pass": sum(1 for s in qualified_sites if s.get("overall") == "PASS"),
        "phase4_partial": sum(1 for s in qualified_sites if s.get("overall") == "PARTIAL"),
        "phase4_fail": sum(1 for s in qualified_sites if s.get("overall") == "FAIL"),
        "skip_reasons": {},
        "nitropack_sites": [s["domain"] for s in qualified_sites if s.get("has_nitropack")],
        "divi_sites": [s["domain"] for s in qualified_sites if s.get("is_divi")],
    }
    
    if skipped_sites:
        for s in skipped_sites:
            reason = s.get("skip_reason", "unknown")
            summary["skip_reasons"][reason] = summary["skip_reasons"].get(reason, 0) + 1
    
    json_path = REPORTS_DIR / f"o2o-pipeline-summary-{date_str}.json"
    with open(json_path, "w") as f:
        json.dump(summary, f, indent=2)
    
    log(f"  JSON: {json_path}")
    
    # 3. Print summary table
    log(f"\n{'='*70}")
    log(f"PIPELINE SUMMARY")
    log(f"{'='*70}")
    log(f"  Total input:     {summary['total_input']}")
    log(f"  Qualified:       {summary['qualified']}")
    log(f"  Skipped:         {summary['skipped']}")
    log(f"  CF Config pass:  {summary['phase2_pass']}")
    log(f"  Plugin pass:     {summary['phase3_pass']} (skipped: {summary['phase3_skip']})")
    log(f"  QA PASS:         {summary['phase4_pass']}")
    log(f"  QA PARTIAL:      {summary['phase4_partial']}")
    log(f"  QA FAIL:         {summary['phase4_fail']}")
    if summary["nitropack_sites"]:
        log(f"  NitroPack:       {', '.join(summary['nitropack_sites'])}")
    if summary["divi_sites"]:
        log(f"  Divi sites:      {len(summary['divi_sites'])}")
    if summary["skip_reasons"]:
        log(f"  Skip reasons:")
        for reason, count in summary["skip_reasons"].items():
            log(f"    {reason}: {count}")
```

- [ ] **Step 2: Commit**

```bash
git add scripts/o2o_lib/report.py
git commit -m "feat(o2o): add Phase 5 reporting module"
```

---

## Task 7: Main Pipeline Script (`scripts/o2o_pipeline.py`)

**Files:**
- Create: `scripts/o2o_pipeline.py`

- [ ] **Step 1: Write main pipeline orchestrator**

Create `scripts/o2o_pipeline.py`:

```python
#!/usr/bin/env python3
"""
O2O Lite Completion Pipeline
=============================
Push O2O Lite settings to non-compliant Cloudflare zones,
install CF WordPress plugin via WPE SSH, and verify.

Usage:
    python scripts/o2o_pipeline.py --dry-run              # Preview changes
    python scripts/o2o_pipeline.py --execute               # Run full pipeline
    python scripts/o2o_pipeline.py --execute --phase qualify
    python scripts/o2o_pipeline.py --execute --site example.com
    python scripts/o2o_pipeline.py --execute --resume
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.o2o_lib.api import log, CF_TOKEN, SSH_KEY
from scripts.o2o_lib.qualify import run_qualify
from scripts.o2o_lib.configure import run_configure
from scripts.o2o_lib.plugin import run_plugin
from scripts.o2o_lib.verify import run_verify
from scripts.o2o_lib.report import run_report

STATE_DIR = Path("data/reports")
STATE_FILE = STATE_DIR / f"o2o-pipeline-state-{datetime.now().strftime('%Y%m%d')}.json"


def save_state(phase: str, sites: list[dict], completed: list[str]):
    """Save pipeline state for resume."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state = {
        "timestamp": datetime.now().isoformat(),
        "current_phase": phase,
        "completed_domains": completed,
        "total_sites": len(sites),
    }
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def load_state() -> dict | None:
    """Load pipeline state for resume."""
    if STATE_FILE.exists():
        with open(STATE_FILE) as f:
            return json.load(f)
    return None


def preflight_checks():
    """Verify credentials and connectivity before starting."""
    log("Pre-flight checks...")
    errors = []
    
    # Check CF API token
    if not CF_TOKEN:
        errors.append("CF_API_TOKEN not set in .env")
    
    # Check SSH key
    if not Path(SSH_KEY).exists():
        errors.append(f"SSH key not found at {SSH_KEY}")
    
    if errors:
        for e in errors:
            log(f"  FAIL: {e}", "ERROR")
        sys.exit(1)
    
    log("  All pre-flight checks passed")


def main():
    parser = argparse.ArgumentParser(description="O2O Lite Completion Pipeline")
    parser.add_argument("--dry-run", action="store_true", default=True,
                        help="Preview changes without applying (default)")
    parser.add_argument("--execute", action="store_true",
                        help="Actually apply changes")
    parser.add_argument("--phase", choices=["qualify", "configure", "plugin", "verify"],
                        help="Run only a specific phase")
    parser.add_argument("--site", type=str,
                        help="Process a single site only")
    parser.add_argument("--resume", action="store_true",
                        help="Resume from last saved state")
    
    args = parser.parse_args()
    dry_run = not args.execute
    
    log("=" * 60)
    log(f"O2O LITE COMPLETION PIPELINE")
    log(f"Mode: {'DRY RUN' if dry_run else 'EXECUTE'}")
    if args.site:
        log(f"Single site: {args.site}")
    if args.phase:
        log(f"Phase: {args.phase}")
    log("=" * 60)
    
    if not dry_run:
        preflight_checks()
        log("\nWARNING: This will modify Cloudflare settings and install plugins.")
        log("Press Ctrl+C within 5 seconds to abort...")
        time.sleep(5)
    
    start_time = time.time()
    
    # Phase 1: Qualify
    if not args.phase or args.phase == "qualify":
        qualified = run_qualify(dry_run=dry_run, single_site=args.site)
    else:
        # Load from previous qualify run
        qualify_file = Path("data/reports/o2o-qualified-sites.json")
        if qualify_file.exists():
            with open(qualify_file) as f:
                all_sites = json.load(f)
            qualified = [s for s in all_sites if s.get("qualification") == "PASS"]
            if args.site:
                qualified = [s for s in qualified if s["domain"] == args.site]
            log(f"Loaded {len(qualified)} qualified sites from previous run")
        else:
            log("No qualification data found. Run --phase qualify first.", "ERROR")
            sys.exit(1)
    
    if not qualified:
        log("No sites qualified. Nothing to do.")
        sys.exit(0)
    
    # Phase 2: Configure
    if not args.phase or args.phase == "configure":
        qualified = run_configure(qualified, dry_run=dry_run)
        save_state("configure_done", qualified, [s["domain"] for s in qualified])
    
    # Phase 3: Plugin
    if not args.phase or args.phase == "plugin":
        qualified = run_plugin(qualified, dry_run=dry_run)
        save_state("plugin_done", qualified, [s["domain"] for s in qualified])
    
    # Phase 4: Verify
    if not args.phase or args.phase == "verify":
        qualified = run_verify(qualified, dry_run=dry_run)
        save_state("verify_done", qualified, [s["domain"] for s in qualified])
    
    # Phase 5: Report (always runs)
    skipped = []
    qualify_file = Path("data/reports/o2o-qualified-sites.json")
    if qualify_file.exists():
        with open(qualify_file) as f:
            all_sites = json.load(f)
        skipped = [s for s in all_sites if s.get("qualification") == "SKIP"]
    
    run_report(qualified, skipped)
    
    elapsed = time.time() - start_time
    log(f"\nPipeline complete in {elapsed/60:.1f} minutes")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Test dry-run on single site**

Run: `cd d:/wp-fleet-toolkit && python3 scripts/o2o_pipeline.py --dry-run --site client-d.example.com`

Expected: All phases run in dry-run mode, no changes made, shows qualification and preview of what would be configured.

- [ ] **Step 3: Test execute on single site (client-d.example.com -- already configured from test)**

Run: `cd d:/wp-fleet-toolkit && python3 scripts/o2o_pipeline.py --execute --site client-d.example.com`

Expected: All phases run, settings verified (already applied from test), plugin verified, QA passes.

- [ ] **Step 4: Commit**

```bash
git add scripts/o2o_pipeline.py
git commit -m "feat(o2o): add main pipeline orchestrator with CLI"
```

---

## Task 8: Full Pipeline Test

- [ ] **Step 1: Run dry-run on all 177 sites**

Run: `cd d:/wp-fleet-toolkit && python3 scripts/o2o_pipeline.py --dry-run 2>&1 | tee data/reports/o2o-dryrun-output.txt`

Expected: Phase 1 qualifies sites, shows which would be skipped (DNS not ready, etc.), previews all phases. No changes made.

- [ ] **Step 2: Review dry-run report**

Check `data/reports/o2o-pipeline-results-{date}.csv` and `data/reports/o2o-pipeline-summary-{date}.json` for accuracy.

Verify:
- Skipped sites have clear reasons
- Qualified site count is reasonable (expect 120-150 out of 177)
- NitroPack and Divi flags are correct

- [ ] **Step 3: Run execute on 5 new test sites**

Pick 5 sites from the qualified list that weren't tested before:

Run: `cd d:/wp-fleet-toolkit && for site in site1.com site2.com site3.com site4.com site5.com; do python3 scripts/o2o_pipeline.py --execute --site $site; done`

Verify each site:
- CF settings applied (check CF dashboard)
- Plugin installed (check WPE wp-admin)
- Site loads correctly in browser

- [ ] **Step 4: Commit final state**

```bash
git add data/reports/o2o-qualified-sites.json data/reports/o2o-pipeline-summary-*.json
git commit -m "feat(o2o): pipeline tested and validated"
```

---

## Task 9: Full Execution

- [ ] **Step 1: Run full pipeline**

Run: `cd d:/wp-fleet-toolkit && python3 scripts/o2o_pipeline.py --execute 2>&1 | tee data/reports/o2o-execution-output.txt`

Expected runtime: ~60-90 minutes for all qualified sites.

- [ ] **Step 2: Review results**

Check reports:
- `data/reports/o2o-pipeline-results-{date}.csv` -- full results
- `data/reports/o2o-pipeline-summary-{date}.json` -- summary stats
- Verify success criteria: >95% CF config, >90% plugin, >90% QA

- [ ] **Step 3: Handle manual review queue**

For any FAIL sites, investigate individually:
- DNS issues → manual CF dashboard fix
- SSH failures → retry with `--phase plugin --site {domain}`
- Site load failures → check in browser, may need WPE support

- [ ] **Step 4: Run compliance audit to verify**

Run: `cd d:/wp-fleet-toolkit && python3 scripts/o2o_compliance_audit.py`

Compare before (93 compliant) vs after. Target: 200+ compliant.

- [ ] **Step 5: Commit final results**

```bash
git add data/reports/
git commit -m "feat(o2o): pipeline execution complete - results"
```

---

Plan complete and saved to `docs/superpowers/plans/2026-04-08-o2o-lite-pipeline.md`. Two execution options:

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?
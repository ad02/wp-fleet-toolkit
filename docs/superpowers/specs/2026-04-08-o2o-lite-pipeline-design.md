# O2O Lite Completion Pipeline -- Design Spec

**Date:** 2026-04-08
**Author:** the toolkit DevOps
**Status:** Draft

---

## 1. Goal

Push O2O Lite configuration to all 177 non-compliant Cloudflare zones, install the Cloudflare WordPress plugin via WP Engine SSH/WP-CLI, enable auto cache purge, and verify every site is working. Fully automated with dry-run mode, QA verification, and failure remediation.

---

## 2. Scope

- **In scope:** 177 CF zones that failed the March 30 compliance audit
- **Out of scope:** 20 sites not yet in Cloudflare (Route 53 only), geo-blocking WAF rules (O2O Full)
- **O2O Lite means:** All caching/performance settings WITHOUT the non-US traffic challenge rule

---

## 3. Pipeline Phases

```
Phase 1: QUALIFY ──> Phase 2: CONFIGURE ──> Phase 3: PLUGIN ──> Phase 4: VERIFY ──> Phase 5: REPORT
     │                    │                      │                    │
     │ Skip if not        │ Skip setting if      │ Skip if no WPE    │ Retry once
     │ active/WPE/CF      │ already compliant    │ install found     │ on failure
     ▼                    ▼                      ▼                   ▼
  SKIP LIST           PARTIAL LIST           SKIP LIST          REMEDIATE LIST
```

---

## 4. Phase 1: QUALIFY (Cross-Check & Filter)

### Purpose
Filter the 177 zones to only sites that are active clients, hosted on WP Engine, and have a CF zone. Flag NitroPack and Divi sites for special handling.

### Data Sources

| System | API | What We Check |
|--------|-----|---------------|
| Monday.com | MCP `get_board_items_page` (Board 0000000000) | Account Status = Active, Other Services, Change Freeze, Implementation, Live - In Redesign, PPC only Live |
| WP Engine | REST API `/v1/installs` | Install exists, get install name for SSH |
| Cloudflare | REST API `/zones?name={domain}` | Zone exists, get zone_id |
| MainWP | REST API `/wp-json/mainwp/v2/sites/{id}/plugins` | NitroPack active? |

### Qualification Logic

```
For each of 177 domains:
  1. Check Monday.com status
     - Active/Other Services/Change Freeze/Implementation/Live - In Redesign/PPC only Live -> PASS
     - Notified to Cancel -> FLAG (process anyway, note in report)
     - Cancelled/Stop Work/Terminated/Collections -> SKIP
     
  2. Find WP Engine install
     - Match domain to WPE install via API
     - Found -> record install_name for SSH
     - Not found -> SKIP (tag "no WPE install")
     
  3. Confirm CF zone
     - Already have zone_id from compliance audit -> PASS
     - Missing -> SKIP (tag "no CF zone")
  
  4. Check NitroPack (via MainWP if available, else curl headers)
     - Active NitroPack -> FLAG (skip cache rule in Phase 2)
     - Inactive/None -> PASS
  
  5. Check Divi theme (curl homepage source)
     - Divi detected -> FLAG (add et_fb/et_bfb exclusions to cache rule)
     - Not Divi -> standard cache rule
  
  6. Check APO enabled (CF API)
     - APO on -> FLAG (disable in Phase 2 before cache rule)
     - APO off -> PASS
```

### Output
JSON file: `data/reports/o2o-qualified-sites.json`
```json
[
  {
    "domain": "example.com",
    "zone_id": "abc123",
    "wpe_install": "exampleprd",
    "monday_status": "Active",
    "has_nitropack": false,
    "is_divi": false,
    "has_apo": false,
    "in_mainwp": true,
    "qualification": "PASS",
    "skip_reason": null
  }
]
```

---

## 5. Phase 2: CONFIGURE (Cloudflare API -- O2O Lite Settings)

### Purpose
Push all O2O Lite settings to each qualified zone via the Cloudflare API. Skip settings that are already compliant (idempotent).

### Pre-flight per zone
Before pushing settings, read current state to avoid unnecessary writes:
```
GET /settings/ssl
GET /settings/always_use_https  
GET /settings/security_header
GET /settings/rocket_loader
GET /settings/early_hints
GET /settings/minify
GET /cache/tiered_cache_smart_topology_enable
GET /rulesets/phases/http_request_cache_settings/entrypoint
GET /settings/automatic_platform_optimization
```

### Step 0: DNS Proxy Check (GATE)

Before pushing any settings, check the www DNS record:

```
GET /zones/{z}/dns_records?name=www.{domain}&type=CNAME
```

| Condition | Action |
|-----------|--------|
| CNAME `www` → `wp.wpenginepowered.com`, proxied: true | Continue (already good) |
| CNAME `www` → `wp.wpenginepowered.com`, proxied: false | PATCH to `proxied: true`, then continue |
| A record, or CNAME to something else, or no www record | **SKIP site entirely** -- flag in report as "DNS not ready" |

This is a hard gate. No O2O settings are pushed unless www is a proxied CNAME to wp.wpenginepowered.com.

### Settings Matrix

| # | Setting | API Call | Value | Skip If |
|---|---------|---------|-------|---------|
| 1 | SSL Mode | `PATCH /zones/{z}/settings/ssl` | `{"value":"strict"}` | Already `strict` |
| 2 | Always HTTPS | `PATCH /zones/{z}/settings/always_use_https` | `{"value":"on"}` | Already `on` |
| 3 | HSTS | `PATCH /zones/{z}/settings/security_header` | `{"value":{"strict_transport_security":{"enabled":true,"max_age":31536000,"include_subdomains":true,"nosniff":true}}}` | Already enabled w/ correct max_age |
| 4 | Rocket Loader | `PATCH /zones/{z}/settings/rocket_loader` | `{"value":"off"}` | Already `off` |
| 5 | Early Hints | `PATCH /zones/{z}/settings/early_hints` | `{"value":"on"}` | Already `on` |
| 6 | Minification | `PATCH /zones/{z}/settings/minify` | `{"value":{"css":"off","html":"off","js":"off"}}` | Already all `off` |
| 7 | Smart Tiered Cache | `PATCH /zones/{z}/cache/tiered_cache_smart_topology_enable` | `{"value":"on"}` | Already `on` |
| 8 | AI Bot Protection | `PUT /zones/{z}/bot_management` | `{"ai_bots_protection":"disabled"}` | Already `disabled` |
| 9 | APO | `PATCH /zones/{z}/settings/automatic_platform_optimization` | `{"value":{"enabled":false,"cf":false,"wordpress":false,"wp_plugin":false,"hostnames":[],"cache_by_device_type":false}}` | Only if APO was detected ON |
| 10 | Cache Rule | `PUT /zones/{z}/rulesets/phases/http_request_cache_settings/entrypoint` | See below | Already exists, or NitroPack site |

### Cache Rule Templates

**Standard (non-Divi, non-NitroPack):**
```
Rule name: "Cache HTML (exclude WP)"
Expression: (http.host eq "www.{domain}" and not starts_with(http.request.uri.path, "/wp-") and not http.cookie contains "wordpress_logged_in")
Action: Eligible for cache
Edge TTL: Override origin, 2 hours (7200s)
```

**Divi sites (add exclusions):**
```
Expression: (http.host eq "www.{domain}" and not starts_with(http.request.uri.path, "/wp-") and not http.cookie contains "wordpress_logged_in" and not http.request.uri.query contains "et_fb" and not http.request.uri.query contains "et_bfb" and not http.request.uri.query contains "et_pb_preview")
```

**NitroPack sites:**
- SKIP cache rule entirely (NitroPack handles its own caching)
- All other settings (SSL, HSTS, early hints, etc.) still apply

### Rate Limiting
- Max 4 API calls/second to Cloudflare
- Process zones sequentially (not parallel) to stay under limits
- 1-second pause between zones
- If 429 received: exponential backoff starting at 5s, max 60s, 3 retries

### Verification After Each Zone
After pushing settings, immediately verify via API:
```
GET /settings/ssl             -> "strict"
GET /settings/always_use_https -> "on"
GET /settings/security_header  -> "enabled":true
GET /settings/rocket_loader    -> "off"
GET /settings/early_hints      -> "on"
GET /cache/tiered_cache_smart_topology_enable -> "on"
GET /rulesets/phases/http_request_cache_settings/entrypoint -> rule exists
```

Record pass/fail per setting per zone.

---

## 6. Phase 3: PLUGIN (WP-CLI via WP Engine SSH)

### Purpose
Install the Cloudflare WordPress plugin, set API credentials, and enable auto cache purge on content updates.

### Prerequisites
- WPE SSH key at `~/.ssh/wpengine_ed25519`
- WPE install name from Phase 1 qualification

### Commands Per Site

```bash
# SSH connection pattern
ssh -o ConnectTimeout=15 -o StrictHostKeyChecking=no -o BatchMode=yes \
    -i ~/.ssh/wpengine_ed25519 \
    {install}@{install}.ssh.wpengine.net "{command}"
```

| Step | Command | Purpose | Verify |
|------|---------|---------|--------|
| 1 | `wp plugin is-installed cloudflare` | Check if already installed | Exit code 0 = skip install |
| 2 | `wp plugin install cloudflare --activate` | Install & activate | Exit code 0 |
| 3 | `wp option update cloudflare_api_email 'sysadmins@example.com'` | Set CF email | "Success" in output |
| 4 | `wp option update cloudflare_api_key 'OH8j2mym4X8g5iPtaxJ6_9XA0hesqBO3uEubIrkd'` | Set global API key | "Success" in output |
| 5 | `wp option update plugin_specific_cache --format=json` with stdin: `{"id":"plugin_specific_cache","value":"on","editable":true,"modified_on":"2026-04-08"}` | Enable auto cache purge | "Success" in output |
| 6 | `wp option get cloudflare_api_email` | Verify email set | Returns `sysadmins@example.com` |
| 7 | `wp plugin list --name=cloudflare --format=csv` | Verify plugin active | `cloudflare,active` |

### Error Handling
- SSH connection timeout (15s) -> retry once, then skip
- Plugin install failure -> log error, continue to next site
- Option update failure -> log error, continue
- Site not found in WPE -> skip (already caught in Phase 1)

### Rate Limiting
- Process sequentially, 1 site at a time
- 2-second pause between sites (avoid SSH rate limits)
- Max 3 SSH retries per site with 5s backoff

### Sites Without WPE Install
- Sites not on WPE are skipped in this phase
- They still get CF API configuration from Phase 2

---

## 7. Phase 4: VERIFY (QA Checks)

### Purpose
Verify each site is working correctly after O2O configuration and plugin install.

### Check Matrix

| # | Check | Method | Expected | Severity | Auto-fix? |
|---|-------|--------|----------|----------|-----------|
| 1 | Site loads | `curl -sI -o /dev/null -w "%{http_code}" https://www.{domain}` | 200 | CRITICAL | No -- manual |
| 2 | CF proxy active | `curl -sI https://www.{domain}` check `cf-ray` header | Present | CRITICAL | No |
| 3 | Cache HIT | `curl -sI` twice, check `cf-cache-status` | MISS then HIT | HIGH | Retry |
| 4 | wp-login not cached | `curl -sI https://www.{domain}/wp-login.php` check `cf-cache-status` | DYNAMIC or BYPASS | HIGH | Check cache rule |
| 5 | HTTPS redirect | `curl -sI http://www.{domain}` check Location header | 301 to https:// | MEDIUM | Already set in Phase 2 |
| 6 | SSL strict (API) | `GET /settings/ssl` | `strict` | CRITICAL | Retry Phase 2 |
| 7 | HSTS (API) | `GET /settings/security_header` | `enabled: true` | HIGH | Retry Phase 2 |
| 8 | Smart Tiered Cache (API) | `GET /cache/tiered_cache_smart_topology_enable` | `on` | MEDIUM | Retry Phase 2 |
| 9 | Cache rule exists (API) | `GET /rulesets/phases/http_request_cache_settings/entrypoint` | Rule present | HIGH | Retry Phase 2 |
| 10 | CF plugin active | SSH: `wp plugin is-installed cloudflare --allow-root && wp plugin is-active cloudflare` | Exit 0 | HIGH | Retry Phase 3 |
| 11 | Auto-purge enabled | SSH: `wp option get plugin_specific_cache --format=json` | `"value":"on"` | MEDIUM | Retry Phase 3 |
| 12 | No redirect loops | `curl -sIL -o /dev/null -w "%{redirect_url}\n%{http_code}" http://{domain}` | Final 200, no loops | CRITICAL | No -- manual |

### Verification Flow
```
For each site:
  1. Run checks 1-12
  2. Score: PASS (all pass), PARTIAL (non-critical fails), FAIL (critical fail)
  3. If FAIL on settings (checks 6-9): auto-retry Phase 2 for that zone (once)
  4. If FAIL on plugin (checks 10-11): auto-retry Phase 3 for that site (once)
  5. If FAIL on site load (checks 1-2): add to MANUAL REVIEW queue
  6. Record all results
```

### Rate Limiting
- 2 curl requests per check, ~12 checks per site
- 1-second pause between sites
- Parallel curl checks within a site are OK

---

## 8. Phase 5: REPORT (Results & Summary)

### Output Files

**1. Detailed CSV:** `data/reports/o2o-pipeline-results-{date}.csv`
```
Domain | Zone ID | WPE Install | Monday Status | Phase1 (Qualify) | Phase2 (CF Config) | Phase3 (Plugin) | Phase4 (QA) | Overall | Failed Checks | Notes
```

**2. Summary JSON:** `data/reports/o2o-pipeline-summary-{date}.json`
```json
{
  "date": "2026-04-08",
  "total_input": 177,
  "qualified": 155,
  "skipped": 22,
  "phase2_pass": 150,
  "phase2_fail": 5,
  "phase3_pass": 145,
  "phase3_skip": 10,
  "phase4_pass": 140,
  "phase4_partial": 8,
  "phase4_fail": 7,
  "manual_review": 7,
  "skip_reasons": {
    "not_active_monday": 10,
    "no_wpe_install": 8,
    "cancelled": 4
  },
  "nitropack_sites": ["plasticsurgerybr.com"],
  "divi_sites": ["site1.com", "site2.com"]
}
```

**3. Manual Review Queue:** `data/reports/o2o-manual-review-{date}.csv`
```
Domain | Issue | Phase | Details | Suggested Action
```

---

## 9. Script Architecture

### Single Python Script
`scripts/o2o_pipeline.py`

### CLI Interface
```bash
# Dry run -- show what would happen, no changes
python scripts/o2o_pipeline.py --dry-run

# Run full pipeline
python scripts/o2o_pipeline.py --execute

# Run single phase
python scripts/o2o_pipeline.py --execute --phase qualify
python scripts/o2o_pipeline.py --execute --phase configure
python scripts/o2o_pipeline.py --execute --phase plugin
python scripts/o2o_pipeline.py --execute --phase verify

# Run single site (for testing)
python scripts/o2o_pipeline.py --execute --site example.com

# Resume from failure (reads state file)
python scripts/o2o_pipeline.py --execute --resume
```

### State Management
Pipeline state saved after each site to `data/reports/o2o-pipeline-state-{date}.json`:
```json
{
  "started": "2026-04-08T10:00:00",
  "current_phase": "configure",
  "completed_sites": ["site1.com", "site2.com"],
  "current_site": "site3.com",
  "failed_sites": {"site4.com": "SSH timeout"}
}
```

This allows resuming after crashes or interruptions without re-processing completed sites.

### Dependencies
- `dotenv` -- load .env for API keys
- `asyncio` + `aiohttp` -- async CF API calls (existing client)
- `subprocess` -- SSH/WP-CLI execution
- `csv`, `json` -- reporting
- Existing: `skills/cloudflare/client.py` -- CF API client

### Credentials (from .env)
```
CF_API_TOKEN          -- Cloudflare API (read/write zone settings)
WPE_API_USER          -- WP Engine API (find installs)
WPE_API_PASSWORD      -- WP Engine API
WPE_SSH_KEY_PATH      -- SSH key for WP Engine (~/.ssh/wpengine_ed25519)
MAINWP_URL            -- MainWP dashboard URL
MAINWP_API_KEY        -- MainWP API key
```

### CF Plugin Credentials (hardcoded in script, not in .env)
```
CF_PLUGIN_EMAIL = "sysadmins@example.com"
CF_PLUGIN_API_KEY = "OH8j2mym4X8g5iPtaxJ6_9XA0hesqBO3uEubIrkd"
```

---

## 10. Safety & Rollback

### Dry Run by Default
Script defaults to `--dry-run`. Must explicitly pass `--execute` to make changes.

### Pre-flight Safety Checks
Before any writes:
1. Verify CF API token has write permissions (test PATCH on a known-good zone)
2. Verify SSH key works (test connection to a known install)
3. Verify at least 1 site passes qualification
4. Show summary of what will be changed and prompt for confirmation

### What Can Go Wrong & Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| SSL strict breaks a site | Low | High | Pre-check: all WPE sites already have valid SSL certs |
| Cache rule caches wp-admin | Low | High | Rule explicitly excludes `/wp-*` paths; verified in Phase 4 |
| Plugin install breaks site | Very Low | Medium | CF plugin is lightweight, no code conflicts; WPE has backups |
| SSH rate limited by WPE | Medium | Low | Sequential processing with 2s pause |
| CF API rate limited | Medium | Low | 4 req/s with exponential backoff |
| NitroPack conflict | Low | Medium | Detected in Phase 1, cache rule skipped |

### Rollback
No automated rollback script. If a site breaks:
1. CF settings are non-destructive (HSTS, SSL strict are improvements)
2. Cache rule can be deleted via CF dashboard in 30 seconds
3. Plugin can be deactivated via WPE SSH: `wp plugin deactivate cloudflare`
4. WPE has automatic daily backups for full restore

---

## 11. Estimated Runtime

| Phase | Per Site | Total (177 sites) |
|-------|----------|-------------------|
| Phase 1: Qualify | ~2s (API calls) | ~6 min |
| Phase 2: Configure | ~5s (read + write + verify) | ~15 min |
| Phase 3: Plugin | ~8s (SSH + 5 commands) | ~24 min |
| Phase 4: Verify | ~6s (12 checks) | ~18 min |
| Phase 5: Report | ~1s | ~1 min |
| **Total** | | **~64 min** |

---

## 12. Known Edge Cases

| Case | Count | Handling |
|------|-------|---------|
| NitroPack active | 1 (plasticsurgerybr.com) | Skip cache rule, apply everything else |
| Divi theme | TBD (detected in Phase 1) | Modified cache rule with et_fb exclusions |
| Not in Monday | ~20 the toolkit internal/vanity domains | Skip (not active client accounts) |
| Not in WPE | ~5 (buttockaugmentation.com, etc.) | Phase 2 only (CF settings), skip Phase 3 |
| www not CNAME to wp.wpenginepowered.com | TBD (A records, other targets) | Skip entirely -- DNS not ready for O2O |
| Notified to Cancel | ~11 | Process anyway but flag in report |
| spaaesthetica.com | 1 | Connection error during NitroPack check -- retry |
| International sites | 0 concern | O2O Lite has NO geo-blocking, safe for all |

---

## 13. Success Criteria

| Metric | Target |
|--------|--------|
| Zones configured (Phase 2) | >95% of qualified sites |
| Plugin installed (Phase 3) | >90% of WPE sites |
| QA verification (Phase 4) | >90% PASS |
| Manual review queue | <10 sites |
| Zero sites broken | 100% |

---

## 14. Validated Assumptions

These were tested live during design (April 8, 2026):

| Assumption | Tested On | Result |
|------------|-----------|--------|
| SSH + WP-CLI works on WPE | advancedplast | WP-CLI 2.12.0 confirmed |
| CF plugin installs via WP-CLI | advancedplast | v4.14.2 installed + activated |
| CF plugin option keys | advancedplast DataStore.php | `cloudflare_api_email`, `cloudflare_api_key` |
| Auto-purge via `plugin_specific_cache` | advancedplast Hooks.php | Hooks into `purgeCacheOnPostStatusChange` |
| API credentials set via `wp option update` | advancedplast | Verified read-back matches |
| CF compliance audit data structure | o2o-compliance-20260330-1848.json | 270 zones, per-check pass/fail |
| Monday.com board structure | Accounts 3.0 (0000000000) | `color_STATUS_COL` = Account Status, `text_DOMAIN_COL` = Root Domain |
| MainWP plugin check endpoint | `/wp-json/mainwp/v2/sites/{id}/plugins` | Returns plugin list with active boolean |

# Phase 2B: CF Domain Skills — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build 8 Cloudflare skills + 1 WPE cross-ref skill on top of the Phase 2A foundation (CF client, resolver, Monday client, fixtures, configs).

**Architecture:** Each skill extends BaseSkill, uses CloudflareClient via get_cf_client(), returns SkillResult. Skills that accept `target` use `_resolve.py` for domain/account/all resolution. All external API calls are mocked with respx in tests.

**Tech Stack:** Python 3.11+, httpx, respx, pytest-asyncio, pyyaml

---

### Task 1: cloudflare.zone_inventory

**Files:**
- Create: `skills/cloudflare/zone_inventory.py`
- Create: `tests/test_skills/test_cf_zone_inventory.py`

**Skill spec:**
- name = "cloudflare.zone_inventory"
- optional_inputs = ["account"]
- Calls `client.get_all_zones()` to get all CF zones
- Cross-refs with `ToolkitConfig.get_active_sites()` (or filtered by account)
- Returns: total_zones, in_inventory count, not_in_inventory list, missing_from_cf list

**Tests (5):**
1. All zones match inventory → SUCCESS, no gaps
2. CF has zones not in inventory → reports not_in_inventory
3. Inventory has domains not in CF → reports missing_from_cf
4. Filter by account → only shows that account's sites
5. Empty CF zones → SUCCESS with total_zones=0

---

### Task 2: cloudflare.dns_check

**Files:**
- Create: `skills/cloudflare/dns_check.py`
- Create: `tests/test_skills/test_cf_dns_check.py`

**Skill spec:**
- name = "cloudflare.dns_check"
- required_inputs = ["target"]
- Gets zone ID, fetches `GET /zones/{id}/dns_records`
- Checks www record: type=CNAME, content=wp.wpenginepowered.com, proxied=true
- Reports issues for wrong CNAME, unproxied, missing www

**Tests (7):**
1. Correct O2O DNS → SUCCESS, no issues (use cf_dns_records_o2o fixture)
2. Wrong CNAME target → WARNING with issue
3. Unproxied www → WARNING with issue
4. Missing www record entirely → WARNING
5. A record instead of CNAME for www → WARNING
6. Multiple records present → reports all
7. Zone not found → FAILURE

---

### Task 3: cloudflare.audit_config

**Files:**
- Create: `skills/cloudflare/audit_config.py`
- Create: `tests/test_skills/test_cf_audit_config.py`

**Skill spec:**
- name = "cloudflare.audit_config"
- required_inputs = ["target"]
- Uses `resolve_targets()` to get zone list
- For each zone: `client.get_zone_settings(zone_id)`
- Compares against `cf-config.yml` o2o_base standards
- Reports drift with severity (critical: ssl, apo; high: rocket_loader, hsts; medium: early_hints, minify)
- Partial failure: continues on per-zone errors, reports them

**Tests (8):**
1. Single site, all compliant → SUCCESS
2. Single site, SSL drifted → WARNING with drift item (use cf_settings_drifted fixture)
3. Multiple settings drifted → lists all
4. Bulk (account) audit, all compliant → SUCCESS
5. Bulk with one zone failing (API error) → WARNING with partial results
6. Target "all" resolves correctly
7. Severity classification: ssl=critical, rocket_loader=high
8. Unknown setting value → reported as "unknown"

---

### Task 4: cloudflare.o2o_verify

**Files:**
- Create: `skills/cloudflare/o2o_verify.py`
- Create: `tests/test_skills/test_cf_o2o_verify.py`

**Skill spec:**
- name = "cloudflare.o2o_verify"
- required_inputs = ["target"]
- Runs 10 checks (9 for lite, 10 for full)
- Detects O2O level by checking if WAF challenge rule exists
- Each check: {name, passed, actual, expected, fix (if failed)}

**Tests (12):**
1. All 10 checks pass (full) → SUCCESS, 10/10
2. SSL wrong → 9/10, fix suggestion
3. APO enabled → 9/10, fix="Disable APO"
4. HSTS disabled → 9/10
5. Rocket loader on → 9/10
6. Early hints off → 9/10
7. Smart tiered cache off → 9/10
8. Cache rule missing → 9/10
9. DNS wrong → 9/10
10. WAF rule missing on full site → 9/10
11. Lite site (no WAF rule) → 9/9 SUCCESS (skips check 10)
12. Zone not found → FAILURE

---

### Task 5: cloudflare.check_waf

**Files:**
- Create: `skills/cloudflare/check_waf.py`
- Create: `tests/test_skills/test_cf_check_waf.py`

**Skill spec:**
- name = "cloudflare.check_waf"
- required_inputs = ["target"]
- Gets custom WAF ruleset, checks for standard non-US challenge
- Compares expression against cf-config.yml standard

**Tests (5):**
1. Rule exists, matches standard → SUCCESS
2. No custom rules → WARNING, challenge_rule_exists=false
3. Rule exists but wrong expression → WARNING
4. Rule disabled → WARNING
5. Multiple custom rules → reports all

---

### Task 6: cloudflare.purge_cache

**Files:**
- Create: `skills/cloudflare/purge_cache.py`
- Create: `tests/test_skills/test_cf_purge_cache.py`

**Skill spec:**
- name = "cloudflare.purge_cache"
- required_inputs = ["target"]
- optional_inputs = ["urls"]
- No urls → purge everything
- With urls → purge by file (max 30)

**Tests (4):**
1. Purge everything → SUCCESS
2. Purge by URLs → SUCCESS
3. Zone not found → FAILURE
4. API error on purge → FAILURE

---

### Task 7: cloudflare.bot_analysis

**Files:**
- Create: `skills/cloudflare/bot_analysis.py`
- Create: `tests/test_skills/test_cf_bot_analysis.py`

**Skill spec:**
- name = "cloudflare.bot_analysis"
- required_inputs = ["target"]
- optional_inputs = ["days"]
- Queries firewallEventsAdaptiveGroups (24hr windows, stitched for multi-day)
- Queries httpRequests1dGroups for total traffic
- Calculates threat %, top countries, actions breakdown, cache hit rate

**Tests (6):**
1. Normal traffic with threats → SUCCESS, correct percentages
2. Zero threats → SUCCESS, threat_percentage=0
3. 7-day query → issues 7 GraphQL calls (one per day)
4. Single day → 1 GraphQL call
5. GraphQL error → FAILURE
6. Empty response → SUCCESS with zeros

---

### Task 8: cloudflare.security_headers

**Files:**
- Create: `skills/cloudflare/security_headers.py`
- Create: `tests/test_skills/test_cf_security_headers.py`

**Skill spec:**
- name = "cloudflare.security_headers"
- required_inputs = ["target"]
- Checks HSTS via settings API
- Checks transform rules for X-Frame-Options, X-Content-Type-Options, etc.
- Reports missing recommended headers

**Tests (5):**
1. HSTS on + transform rules present → SUCCESS
2. HSTS disabled → WARNING
3. No transform rules → WARNING with missing headers list
4. Partial headers → reports which are missing
5. Zone not found → FAILURE

---

### Task 9: cloudflare.wpe_crossref

**Files:**
- Create: `skills/cloudflare/wpe_crossref.py`
- Create: `tests/test_skills/test_cf_wpe_crossref.py`

**Skill spec:**
- name = "cloudflare.wpe_crossref"
- optional_inputs = ["target"]
- Gets sites from data/sites.json (not WPE API)
- Gets zones from client.get_all_zones()
- Cross-refs by domain: on_both, wpe_only, cf_only

**Tests (5):**
1. All matched → SUCCESS, wpe_only=[], cf_only=[]
2. WPE sites not on CF → reports wpe_only list
3. CF zones not in inventory → reports cf_only list
4. Both gaps → reports both lists
5. Empty data → SUCCESS with zeros

---

### Task 10: SKILL.md Documentation + Final Verification

**Files:**
- Create: `skills/cloudflare/SKILL.md`
- Create: `skills/monday/SKILL.md`

Run full test suite, verify all skills appear in registry.

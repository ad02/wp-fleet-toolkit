# Fleet Monitoring Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a fleet-wide monitoring pipeline (collect → analyze → render) that produces a local tabbed HTML dashboard showing bandwidth trends, Cloudflare config drift, and bot-attack alerts across all the WP installs and 268 CF zones.

**Architecture:** Three standalone stages chained by `run.py`. `collect.py` discovers the fleet roster and pulls WPE + Cloudflare metrics into a dated JSON snapshot. `analyze.py` computes per-site rolling baselines, runs a registry of pure-function alert rules, and assigns each alert a lifecycle state. `render.py` turns the latest snapshot + alerts into `dashboard.html`. A compact `timeseries.jsonl` rollup keeps history fast forever.

**Tech Stack:** Python 3 (async via `asyncio`/`httpx` for CF, sync `urllib` for WPE), `pyyaml`, the repo's existing `skills/cloudflare/client.py` and `core/` package, `pytest` for tests. No new dependencies. HTML built with plain Python string formatting (no template engine).

**Spec:** `docs/superpowers/specs/2026-05-15-fleet-monitoring-dashboard-design.md`

**Decisions resolved from spec §12 open questions:**
1. **Invocation** — direct `python projects/fleet-monitoring/run.py` (no `fleet run` skill wrapper; `skills/` auto-discovery does not reach `projects/` subdirs).
2. **Probe sample** — 20 unmanaged sites/day rotating (≈ fortnightly full coverage).
3. **Baseline** — 14-snapshot trailing median, 7-snapshot minimum.
4. **Daily run** — Windows Task Scheduler at 06:00 local.

**Conventions for every task below:**
- Tests live in `tests/fleet_monitoring/`. Run with `python -m pytest tests/fleet_monitoring/ -v` from the repo root `d:\wp-fleet-toolkit`.
- All modules live in `projects/fleet-monitoring/`. Import path from repo root: `projects.fleet_monitoring.<module>` — note the package dir is `fleet_monitoring` (underscore) for importability; the README/spec use `fleet-monitoring` (hyphen) as the human name.
- **Rename the project dir first** (Task 1) so Python imports work.
- Commit after every task with the message shown.

---

## Phase 0 — Scaffolding

### Task 1: Rename project dir, create package skeleton

**Files:**
- Rename: `projects/fleet-monitoring/` → `projects/fleet_monitoring/`
- Create: `projects/fleet_monitoring/__init__.py`
- Create: `projects/fleet_monitoring/rules/__init__.py` (empty for now)
- Create: `projects/fleet_monitoring/config/.gitkeep`
- Create: `projects/fleet_monitoring/data/snapshots/.gitkeep`
- Create: `tests/fleet_monitoring/__init__.py`
- Modify: `.gitignore`

- [ ] **Step 1: Rename the directory and create skeleton files**

```bash
git mv projects/fleet-monitoring projects/fleet_monitoring
```

Create `projects/fleet_monitoring/__init__.py` (empty file).
Create `projects/fleet_monitoring/rules/__init__.py` (empty file).
Create `projects/fleet_monitoring/config/.gitkeep` (empty file).
Create `projects/fleet_monitoring/data/snapshots/.gitkeep` (empty file).
Create `tests/fleet_monitoring/__init__.py` (empty file).

- [ ] **Step 2: Add generated artifacts to .gitignore**

Append to `.gitignore` (after the `.superpowers/` block):

```
# Fleet monitoring — generated artifacts (snapshots + timeseries ARE committed as audit trail)
projects/fleet_monitoring/dashboard.html
projects/fleet_monitoring/data/roster.json
projects/fleet_monitoring/data/alerts-latest.json
projects/fleet_monitoring/data/run-log.jsonl
```

- [ ] **Step 3: Verify the package imports**

Run: `python -c "import projects.fleet_monitoring; print('ok')"`
Expected: prints `ok`

- [ ] **Step 4: Commit**

```bash
git add projects/fleet_monitoring tests/fleet_monitoring .gitignore
git commit -m "chore(fleet-monitoring): rename to importable package + scaffold dirs"
```

---

### Task 2: Shared models and paths (`models.py`)

**Files:**
- Create: `projects/fleet_monitoring/models.py`
- Test: `tests/fleet_monitoring/test_models.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_models.py
from projects.fleet_monitoring.models import Alert, SEVERITY_CRITICAL, SEVERITY_ORDER


def test_alert_fingerprint_is_stable_and_detail_sensitive():
    a1 = Alert(site_key="client-d.example.com", rule="bandwidth_spike",
               severity=SEVERITY_CRITICAL, summary="spike", detail={"gb": 113})
    a2 = Alert(site_key="client-d.example.com", rule="bandwidth_spike",
               severity=SEVERITY_CRITICAL, summary="spike", detail={"gb": 113})
    a3 = Alert(site_key="client-d.example.com", rule="bandwidth_spike",
               severity=SEVERITY_CRITICAL, summary="spike", detail={"gb": 999})
    assert a1.fingerprint() == a2.fingerprint()      # same inputs → same fp
    assert a1.fingerprint() != a3.fingerprint()      # different detail → different fp
    assert a1.state == "new"                          # default state
    assert SEVERITY_ORDER[SEVERITY_CRITICAL] == 0     # critical sorts first
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'projects.fleet_monitoring.models'`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/models.py
"""Shared data structures, severity constants, and filesystem paths."""
from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
ROOT = PROJECT_DIR.parents[1]                       # d:\wp-fleet-toolkit

DATA_DIR = PROJECT_DIR / "data"
SNAPSHOTS_DIR = DATA_DIR / "snapshots"
TIMESERIES_FILE = DATA_DIR / "timeseries.jsonl"
ROSTER_FILE = DATA_DIR / "roster.json"
ALERTS_LATEST_FILE = DATA_DIR / "alerts-latest.json"
RUN_LOG_FILE = DATA_DIR / "run-log.jsonl"
MUTE_FILE = PROJECT_DIR / "config" / "alerts-mute.yml"
DASHBOARD_FILE = PROJECT_DIR / "dashboard.html"
OVERLAY_FILE = (ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30"
                / "monitoring" / "fixed-sites.yml")
CF_RULE_CHANGES_GLOB = str(ROOT / "data" / "reports" / "cf-rule-changes-*.jsonl")

SCHEMA_VERSION = 1

SEVERITY_CRITICAL = "critical"
SEVERITY_WARNING = "warning"
SEVERITY_INFO = "info"
SEVERITY_ORDER = {SEVERITY_CRITICAL: 0, SEVERITY_WARNING: 1, SEVERITY_INFO: 2}


@dataclass
class Alert:
    """One detected condition. Rules emit these; the lifecycle stage assigns `state`."""
    site_key: str
    rule: str                                       # rule id, e.g. "bandwidth_spike"
    severity: str                                   # SEVERITY_* constant
    summary: str                                    # human one-liner
    detail: dict = field(default_factory=dict)      # rule-specific structured data
    state: str = "new"                              # new | ongoing | resolved | muted
    mute_reason: str | None = None

    def fingerprint(self) -> str:
        """Stable identity: site + rule + hash of detail. Used for lifecycle diffing."""
        h = hashlib.sha1(json.dumps(self.detail, sort_keys=True, default=str).encode()).hexdigest()[:8]
        return f"{self.site_key}:{self.rule}:{h}"

    def to_dict(self) -> dict:
        return {
            "site_key": self.site_key, "rule": self.rule, "severity": self.severity,
            "summary": self.summary, "detail": self.detail, "state": self.state,
            "mute_reason": self.mute_reason, "fingerprint": self.fingerprint(),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Alert":
        return cls(site_key=d["site_key"], rule=d["rule"], severity=d["severity"],
                   summary=d["summary"], detail=d.get("detail", {}),
                   state=d.get("state", "new"), mute_reason=d.get("mute_reason"))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_models.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/models.py tests/fleet_monitoring/test_models.py
git commit -m "feat(fleet-monitoring): shared models, severity constants, paths"
```

---

### Task 3: Mute list config + loader

**Files:**
- Create: `projects/fleet_monitoring/config/alerts-mute.yml`
- Create: `projects/fleet_monitoring/mutes.py`
- Test: `tests/fleet_monitoring/test_mutes.py`

- [ ] **Step 1: Create the seed mute file**

```yaml
# projects/fleet_monitoring/config/alerts-mute.yml
# Hand-edited mute list. Same pattern as fixed-sites.yml.
# An alert whose fingerprint matches an entry here is moved to the MUTED
# state and collapsed in the dashboard.
#
# Fields:
#   fingerprint  Exact alert fingerprint (site:rule:hash) OR a "site:rule" prefix
#                to mute every alert of that rule for that site.
#   reason       Why it is muted (required — future-you needs this).
#   muted_by     Who muted it.
#   expires      ISO date (YYYY-MM-DD) when the mute auto-lifts, or null for permanent.
mutes:
  - fingerprint: "client-f.com:config_drift"
    reason: "Intentionally has no country challenge — Latin American audience. Permanent."
    muted_by: roland
    expires: null
```

- [ ] **Step 2: Write the failing test**

```python
# tests/fleet_monitoring/test_mutes.py
from projects.fleet_monitoring.models import Alert, SEVERITY_INFO
from projects.fleet_monitoring.mutes import apply_mutes


def test_apply_mutes_matches_prefix_and_respects_expiry():
    mute_entries = [
        {"fingerprint": "client-f.com:config_drift", "reason": "intentional",
         "muted_by": "roland", "expires": None},
        {"fingerprint": "client-d.example.com:bot_ratio", "reason": "temp",
         "muted_by": "roland", "expires": "2020-01-01"},  # already expired
    ]
    a_muted = Alert("client-f.com", "config_drift", SEVERITY_INFO, "x", {"k": 1})
    a_expired = Alert("client-d.example.com", "bot_ratio", SEVERITY_INFO, "x", {})
    a_other = Alert("client-d.example.com", "bandwidth_spike", SEVERITY_INFO, "x", {})

    result = apply_mutes([a_muted, a_expired, a_other], mute_entries, today="2026-05-16")

    assert result[0].state == "muted" and result[0].mute_reason == "intentional"
    assert result[1].state == "new"     # expired mute does not apply
    assert result[2].state == "new"     # no matching entry
```

- [ ] **Step 3: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_mutes.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'projects.fleet_monitoring.mutes'`

- [ ] **Step 4: Write minimal implementation**

```python
# projects/fleet_monitoring/mutes.py
"""Mute-list loading and application."""
from __future__ import annotations
from datetime import date
import yaml

from .models import Alert, MUTE_FILE


def load_mute_entries() -> list[dict]:
    """Read config/alerts-mute.yml. Returns [] if the file is missing."""
    if not MUTE_FILE.exists():
        return []
    data = yaml.safe_load(MUTE_FILE.read_text(encoding="utf-8")) or {}
    return data.get("mutes", []) or []


def _entry_active(entry: dict, today: str) -> bool:
    exp = entry.get("expires")
    if not exp:
        return True
    return str(today) <= str(exp)


def _matches(alert: Alert, entry_fp: str) -> bool:
    """An entry matches if it equals the full fingerprint OR is a 'site:rule' prefix."""
    fp = alert.fingerprint()
    if entry_fp == fp:
        return True
    return fp.startswith(entry_fp + ":") or f"{alert.site_key}:{alert.rule}" == entry_fp


def apply_mutes(alerts: list[Alert], mute_entries: list[dict],
                today: str | None = None) -> list[Alert]:
    """Set state='muted' + mute_reason on any alert matching an active mute entry."""
    today = today or date.today().isoformat()
    active = [e for e in mute_entries if _entry_active(e, today)]
    for alert in alerts:
        for entry in active:
            if _matches(alert, entry.get("fingerprint", "")):
                alert.state = "muted"
                alert.mute_reason = entry.get("reason")
                break
    return alerts
```

- [ ] **Step 5: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_mutes.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add projects/fleet_monitoring/config/alerts-mute.yml projects/fleet_monitoring/mutes.py tests/fleet_monitoring/test_mutes.py
git commit -m "feat(fleet-monitoring): mute list config + loader"
```

---

## Phase 1 — Collect

### Task 4: WPE API helpers (`wpe_api.py`)

**Files:**
- Create: `projects/fleet_monitoring/wpe_api.py`
- Test: `tests/fleet_monitoring/test_wpe_api.py`

Reuses the proven request/parse logic from `scripts/monitor_fixed_sites.py:48-91`.

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_wpe_api.py
from projects.fleet_monitoring.wpe_api import parse_usage_rollup


def test_parse_usage_rollup_extracts_bandwidth_split_and_visits():
    raw = {
        "metrics_rollup": {
            "network_total_bytes": {"sum": 113822289247},
            "network_origin_bytes": {"sum": 3833459439},
            "network_cdn_bytes": {"sum": 109988829808},
            "billable_visits": {"sum": 3313},
            "visit_count": {"sum": 26481},
            "storage_file_bytes": {"latest": {"value": 1000000000}},
            "storage_database_bytes": {"latest": {"value": 716338688}},
        }
    }
    m = parse_usage_rollup(raw)
    assert m["bandwidth_gb_30d"] == 113.82
    assert m["origin_gb_30d"] == 3.83
    assert m["cdn_gb_30d"] == 109.99
    assert m["billable_visits_30d"] == 3313
    assert m["total_visits_30d"] == 26481
    assert m["storage_gb"] == 1.72
    assert m["mb_per_visit"] == 34.4


def test_parse_usage_rollup_handles_missing_metrics():
    assert parse_usage_rollup({}) is None
    assert parse_usage_rollup({"metrics_rollup": {}}) is not None  # zeros, not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_wpe_api.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/wpe_api.py
"""WP Engine API helpers — install enumeration + per-install usage rollup.

Sync (urllib) — mirrors the proven approach in scripts/monitor_fixed_sites.py.
Call the network functions via asyncio.to_thread from the async collect stage.
"""
from __future__ import annotations
import base64
import json
import os
import ssl
import sys
import urllib.error
import urllib.request

_WPE_USER = os.environ.get("WPE_API_USER", "")
_WPE_PW = os.environ.get("WPE_API_PASSWORD", "")
_WPE_AUTH = base64.b64encode(f"{_WPE_USER}:{_WPE_PW}".encode()).decode()
_SSL_CTX = ssl.create_default_context()


def _wpe_get(path: str) -> dict | None:
    """GET https://api.wpengineapi.com/v1{path}. Returns parsed JSON or None on error."""
    url = f"https://api.wpengineapi.com/v1{path}"
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {_WPE_AUTH}"})
    try:
        with urllib.request.urlopen(req, context=_SSL_CTX, timeout=30) as r:
            return json.loads(r.read())
    except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError) as e:
        print(f"  WPE API error on {path}: {e}", file=sys.stderr)
        return None


def list_installs() -> list[dict]:
    """Paginated /installs scan across all accounts the token can see.

    Returns [{name, id, account_id, primary_domain, cname}, ...].
    """
    out: list[dict] = []
    offset = 0
    while True:
        data = _wpe_get(f"/installs?limit=100&offset={offset}")
        if not data:
            break
        for inst in data.get("results", []):
            if inst.get("name"):
                out.append({
                    "name": inst["name"],
                    "id": inst.get("id"),
                    "account_id": (inst.get("account") or {}).get("id"),
                    "primary_domain": inst.get("primary_domain"),
                    "cname": inst.get("cname"),
                })
        if offset + 100 >= data.get("count", 0):
            break
        offset += 100
    return out


def get_install_usage(install_id: str) -> dict | None:
    """Raw /installs/{id}/usage response, or None on error."""
    return _wpe_get(f"/installs/{install_id}/usage")


def parse_usage_rollup(usage: dict | None) -> dict | None:
    """Reduce a /usage response to the metrics we store. None if no rollup present."""
    if not usage or "metrics_rollup" not in usage:
        return None
    r = usage["metrics_rollup"]
    bw = int((r.get("network_total_bytes") or {}).get("sum", 0) or 0)
    origin = int((r.get("network_origin_bytes") or {}).get("sum", 0) or 0)
    cdn = int((r.get("network_cdn_bytes") or {}).get("sum", 0) or 0)
    visits = int((r.get("billable_visits") or {}).get("sum", 0) or 0)
    total_visits = int((r.get("visit_count") or {}).get("sum", 0) or 0)
    storage_file = int(((r.get("storage_file_bytes") or {}).get("latest") or {}).get("value", 0) or 0)
    storage_db = int(((r.get("storage_database_bytes") or {}).get("latest") or {}).get("value", 0) or 0)
    storage = storage_file + storage_db
    mb_per_visit = (bw / 1e6 / visits) if visits else 0
    return {
        "bandwidth_gb_30d": round(bw / 1e9, 2),
        "origin_gb_30d": round(origin / 1e9, 2),
        "cdn_gb_30d": round(cdn / 1e9, 2),
        "billable_visits_30d": visits,
        "total_visits_30d": total_visits,
        "storage_gb": round(storage / 1e9, 2),
        "mb_per_visit": round(mb_per_visit, 1),
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_wpe_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/wpe_api.py tests/fleet_monitoring/test_wpe_api.py
git commit -m "feat(fleet-monitoring): WPE API helpers — install list + usage rollup parse"
```

---

### Task 5: CF config digest + drift diff (`digest.py`)

**Files:**
- Create: `projects/fleet_monitoring/digest.py`
- Test: `tests/fleet_monitoring/test_digest.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_digest.py
from projects.fleet_monitoring.digest import normalize_rules, digest_diff


def test_normalize_rules_strips_volatile_fields():
    raw = [
        {"id": "abc123", "description": "toolkit allowlist", "expression": "cf.client.bot",
         "action": "skip", "enabled": True, "last_updated": "2026-05-01", "ref": "xyz"},
    ]
    norm = normalize_rules(raw)
    assert norm == [{"description": "toolkit allowlist", "expression": "cf.client.bot",
                     "action": "skip", "enabled": True}]


def test_digest_diff_detects_setting_and_rule_changes():
    old = {
        "settings": {"ssl": "strict", "min_tls_version": "1.2"},
        "bot": {"ai_bots_protection": "block"},
        "waf_rules": [{"description": "allowlist", "expression": "a", "action": "skip", "enabled": True}],
        "cache_rules": [],
        "dns_proxy_www": True,
    }
    new = {
        "settings": {"ssl": "full", "min_tls_version": "1.2"},          # ssl downgraded
        "bot": {"ai_bots_protection": "block"},
        "waf_rules": [],                                                 # rule removed
        "cache_rules": [],
        "dns_proxy_www": True,
    }
    changes = digest_diff(old, new)
    kinds = {c["kind"] for c in changes}
    assert "ssl_downgrade" in kinds
    assert "waf_rule_removed" in kinds
    ssl_change = next(c for c in changes if c["kind"] == "ssl_downgrade")
    assert ssl_change["old"] == "strict" and ssl_change["new"] == "full"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_digest.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/digest.py
"""Cloudflare config digest normalization and drift diffing.

A digest is a stable, diffable view of a zone's CF config. Volatile fields
(rule IDs, timestamps, refs) are stripped so two snapshots compare cleanly.
"""
from __future__ import annotations

# Severity-shaping: which changes are which kind.
_SSL_RANK = {"off": 0, "flexible": 1, "full": 2, "strict": 3}
_TLS_RANK = {"1.0": 0, "1.1": 1, "1.2": 2, "1.3": 3}


def normalize_rules(rules: list[dict] | None) -> list[dict]:
    """Reduce raw CF rules to {description, expression, action, enabled}."""
    out = []
    for r in rules or []:
        out.append({
            "description": r.get("description") or "",
            "expression": r.get("expression") or "",
            "action": r.get("action") or "",
            "enabled": bool(r.get("enabled", True)),
        })
    return out


def build_digest(settings: dict, bot: dict, waf_rules: list[dict],
                 cache_rules: list[dict], dns_proxy_apex: bool | None,
                 dns_proxy_www: bool | None) -> dict:
    """Assemble a zone's normalized config digest."""
    return {
        "settings": {
            "ssl": settings.get("ssl"),
            "min_tls_version": settings.get("min_tls_version"),
        },
        "bot": {
            "ai_bots_protection": bot.get("ai_bots_protection"),
            "crawler_protection": bot.get("crawler_protection"),
            "bot_fight_mode": bot.get("bot_fight_mode"),
        },
        "waf_rules": normalize_rules(waf_rules),
        "cache_rules": normalize_rules(cache_rules),
        "dns_proxy_apex": dns_proxy_apex,
        "dns_proxy_www": dns_proxy_www,
    }


def _rule_key(rule: dict) -> str:
    return rule.get("description") or rule.get("expression") or ""


def digest_diff(old: dict, new: dict) -> list[dict]:
    """Compare two digests. Returns [{field, old, new, kind, severity}, ...].

    kind values: ssl_downgrade, ssl_change, tls_downgrade, tls_change,
    bot_toggle_disabled, bot_toggle_changed, dns_proxy_lost,
    waf_rule_added, waf_rule_removed, waf_rule_changed,
    cache_rule_added, cache_rule_removed, cache_rule_changed.
    """
    changes: list[dict] = []
    if not old:
        return changes  # first observation — nothing to diff against

    os_, ns = old.get("settings", {}), new.get("settings", {})

    # SSL
    if os_.get("ssl") != ns.get("ssl"):
        downgrade = _SSL_RANK.get(ns.get("ssl"), 9) < _SSL_RANK.get(os_.get("ssl"), 0)
        changes.append({"field": "ssl", "old": os_.get("ssl"), "new": ns.get("ssl"),
                        "kind": "ssl_downgrade" if downgrade else "ssl_change",
                        "severity": "critical" if downgrade else "info"})
    # min TLS
    if os_.get("min_tls_version") != ns.get("min_tls_version"):
        downgrade = (_TLS_RANK.get(ns.get("min_tls_version"), 9)
                     < _TLS_RANK.get(os_.get("min_tls_version"), 0))
        changes.append({"field": "min_tls_version", "old": os_.get("min_tls_version"),
                        "new": ns.get("min_tls_version"),
                        "kind": "tls_downgrade" if downgrade else "tls_change",
                        "severity": "warning" if downgrade else "info"})
    # Bot toggles
    for k in ("ai_bots_protection", "crawler_protection", "bot_fight_mode"):
        ov, nv = old.get("bot", {}).get(k), new.get("bot", {}).get(k)
        if ov != nv:
            disabled = nv in (None, "off", "disabled", False)
            changes.append({"field": f"bot.{k}", "old": ov, "new": nv,
                            "kind": "bot_toggle_disabled" if disabled else "bot_toggle_changed",
                            "severity": "warning" if disabled else "info"})
    # DNS proxy
    for k in ("dns_proxy_apex", "dns_proxy_www"):
        ov, nv = old.get(k), new.get(k)
        if ov and not nv:
            changes.append({"field": k, "old": ov, "new": nv, "kind": "dns_proxy_lost",
                            "severity": "critical"})
        elif ov != nv:
            changes.append({"field": k, "old": ov, "new": nv, "kind": "dns_proxy_changed",
                            "severity": "info"})
    # Rule lists
    for list_name, kind_prefix in (("waf_rules", "waf_rule"), ("cache_rules", "cache_rule")):
        old_by = {_rule_key(r): r for r in old.get(list_name, [])}
        new_by = {_rule_key(r): r for r in new.get(list_name, [])}
        for key in old_by.keys() - new_by.keys():
            changes.append({"field": f"{list_name}:{key}", "old": old_by[key], "new": None,
                            "kind": f"{kind_prefix}_removed", "severity": "warning"})
        for key in new_by.keys() - old_by.keys():
            changes.append({"field": f"{list_name}:{key}", "old": None, "new": new_by[key],
                            "kind": f"{kind_prefix}_added", "severity": "info"})
        for key in old_by.keys() & new_by.keys():
            if old_by[key] != new_by[key]:
                changes.append({"field": f"{list_name}:{key}", "old": old_by[key],
                                "new": new_by[key], "kind": f"{kind_prefix}_changed",
                                "severity": "warning"})
    return changes
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_digest.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/digest.py tests/fleet_monitoring/test_digest.py
git commit -m "feat(fleet-monitoring): CF config digest + drift diff"
```

---

### Task 6: CF API fetch helpers (`cf_api.py`)

**Files:**
- Create: `projects/fleet_monitoring/cf_api.py`
- Test: `tests/fleet_monitoring/test_cf_api.py`

Wraps the existing async `CloudflareClient` (`skills/cloudflare/client.py`). Each fetch is failure-isolated: any exception returns a partial/empty structure so one bad zone never aborts the run.

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_cf_api.py
import asyncio
from projects.fleet_monitoring.cf_api import parse_analytics_response, dns_proxy_state


def test_parse_analytics_response_sums_day_groups():
    raw = {"data": {"viewer": {"zones": [{"httpRequests1dGroups": [
        {"sum": {"requests": 100, "cachedRequests": 60, "threats": 5}, "dimensions": {"date": "2026-05-14"}},
        {"sum": {"requests": 200, "cachedRequests": 100, "threats": 15}, "dimensions": {"date": "2026-05-15"}},
    ]}]}}}
    a = parse_analytics_response(raw)
    assert a["requests_30d"] == 300
    assert a["threats"] == 20
    assert a["cache_hit_rate"] == 53.3   # 160/300


def test_parse_analytics_response_handles_empty():
    assert parse_analytics_response({})["requests_30d"] == 0


def test_dns_proxy_state_reads_apex_and_www():
    records = [
        {"name": "example.com", "type": "A", "proxied": False},
        {"name": "www.example.com", "type": "CNAME", "proxied": True},
    ]
    apex, www = dns_proxy_state(records, "example.com")
    assert apex is False and www is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_cf_api.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/cf_api.py
"""Cloudflare fetch helpers — wraps skills/cloudflare/client.py.

Every fetch is failure-isolated: on any exception it returns an empty/partial
structure plus an "error" marker, so one bad zone never aborts a fleet run.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone

from skills.cloudflare.client import CloudflareClient
from .digest import build_digest

_ANALYTICS_QUERY = """
{
  viewer {
    zones(filter: {zoneTag: "%s"}) {
      httpRequests1dGroups(filter: {date_geq: "%s", date_leq: "%s"}, limit: 31) {
        sum { requests cachedRequests threats }
        dimensions { date }
      }
    }
  }
}
"""


def parse_analytics_response(raw: dict) -> dict:
    """Reduce a GraphQL httpRequests1dGroups response to fleet metrics."""
    groups = (raw.get("data", {}).get("viewer", {}).get("zones") or [{}])[0] \
        .get("httpRequests1dGroups", []) or []
    requests = sum(g["sum"]["requests"] for g in groups)
    cached = sum(g["sum"]["cachedRequests"] for g in groups)
    threats = sum(g["sum"]["threats"] for g in groups)
    return {
        "requests_30d": requests,
        "threats": threats,
        "cache_hit_rate": round(cached / requests * 100, 1) if requests else 0.0,
    }


def dns_proxy_state(records: list[dict], apex: str) -> tuple[bool | None, bool | None]:
    """Return (apex_proxied, www_proxied). None if the record is absent."""
    apex_p, www_p = None, None
    for rec in records or []:
        name = rec.get("name", "")
        if name == apex and rec.get("type") in ("A", "AAAA", "CNAME"):
            apex_p = bool(rec.get("proxied"))
        elif name == f"www.{apex}" and rec.get("type") in ("A", "AAAA", "CNAME"):
            www_p = bool(rec.get("proxied"))
    return apex_p, www_p


async def fetch_zone_config(client: CloudflareClient, zone_id: str, apex: str) -> dict:
    """Fetch a zone's full config digest. Failure-isolated — returns {error: ...} on failure."""
    try:
        settings = await client.get_zone_settings(zone_id)
    except Exception as e:
        return {"error": f"settings: {e}"}
    try:
        bm = await client.get(f"/zones/{zone_id}/bot_management")
        bot = bm.get("result", {}) or {}
    except Exception:
        bot = {}
    try:
        waf = await client.get_ruleset(zone_id, "http_request_firewall_custom")
        waf_rules = (waf or {}).get("rules", []) or []
    except Exception:
        waf_rules = []
    try:
        cache = await client.get_ruleset(zone_id, "http_request_cache_settings")
        cache_rules = (cache or {}).get("rules", []) or []
    except Exception:
        cache_rules = []
    try:
        dns = await client.get(f"/zones/{zone_id}/dns_records?per_page=100")
        apex_p, www_p = dns_proxy_state(dns.get("result", []), apex)
    except Exception:
        apex_p, www_p = None, None
    return build_digest(settings, bot, waf_rules, cache_rules, apex_p, www_p)


async def fetch_zone_analytics(client: CloudflareClient, zone_id: str) -> dict:
    """Fetch 30-day zone analytics. Failure-isolated — returns zeros on failure."""
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=29)
    try:
        raw = await client.graphql(_ANALYTICS_QUERY % (
            zone_id, start.isoformat(), end.isoformat()))
        return parse_analytics_response(raw)
    except Exception:
        return {"requests_30d": 0, "threats": 0, "cache_hit_rate": 0.0, "error": True}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_cf_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/cf_api.py tests/fleet_monitoring/test_cf_api.py
git commit -m "feat(fleet-monitoring): CF fetch helpers — config digest + analytics"
```

---

### Task 7: Roster discovery, join, and churn diff (`roster.py`)

**Files:**
- Create: `projects/fleet_monitoring/roster.py`
- Test: `tests/fleet_monitoring/test_roster.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_roster.py
from projects.fleet_monitoring.roster import join_roster, roster_diff


def test_join_roster_classifies_join_state():
    installs = [
        {"name": "client-d", "id": "i1", "account_id": "a1", "primary_domain": "www.client-d.example.com"},
        {"name": "gesonly", "id": "i2", "account_id": "a1", "primary_domain": "www.gesonly.com"},
    ]
    zones = [
        {"id": "z1", "name": "client-d.example.com"},
        {"id": "z2", "name": "cfonly.com"},
    ]
    roster = join_roster(installs, zones)
    by_key = {s["key"]: s for s in roster}
    assert by_key["client-d.example.com"]["join_state"] == "wpe+cf"
    assert by_key["gesonly.com"]["join_state"] == "wpe-only"
    assert by_key["cfonly.com"]["join_state"] == "cf-only"


def test_roster_diff_reports_added_and_removed():
    old = [{"key": "a.com"}, {"key": "b.com"}]
    new = [{"key": "b.com"}, {"key": "c.com"}]
    d = roster_diff(old, new)
    assert d["added"] == ["c.com"]
    assert d["removed"] == ["a.com"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_roster.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/roster.py
"""Fleet roster discovery: enumerate WPE installs + CF zones, join on apex domain.

The roster is the universe of sites. fixed-sites.yml is an overlay applied later.
"""
from __future__ import annotations
import json

from .models import ROSTER_FILE


def _apex_from_domain(domain: str | None) -> str | None:
    """www.client-d.example.com -> client-d.example.com. Leaves bare apex untouched."""
    if not domain:
        return None
    d = domain.strip().lower()
    return d[4:] if d.startswith("www.") else d


def join_roster(installs: list[dict], zones: list[dict]) -> list[dict]:
    """Join WPE installs and CF zones on apex domain.

    Returns [{key, apex, join_state, wpe_install, wpe_account, wpe_install_id,
              cf_zone_id}, ...]. key == apex domain.
    join_state: wpe+cf | wpe-only | cf-only
    """
    zone_by_name = {z["name"].lower(): z for z in zones}
    seen: dict[str, dict] = {}

    for inst in installs:
        apex = _apex_from_domain(inst.get("primary_domain")) or inst["name"]
        zone = zone_by_name.get(apex)
        seen[apex] = {
            "key": apex,
            "apex": apex,
            "join_state": "wpe+cf" if zone else "wpe-only",
            "wpe_install": inst["name"],
            "wpe_account": inst.get("account_id"),
            "wpe_install_id": inst.get("id"),
            "cf_zone_id": zone["id"] if zone else None,
        }

    for zone in zones:
        apex = zone["name"].lower()
        if apex in seen:
            continue
        seen[apex] = {
            "key": apex,
            "apex": apex,
            "join_state": "cf-only",
            "wpe_install": None,
            "wpe_account": None,
            "wpe_install_id": None,
            "cf_zone_id": zone["id"],
        }
    return sorted(seen.values(), key=lambda s: s["key"])


def roster_diff(old: list[dict], new: list[dict]) -> dict:
    """Compare two rosters by key. Returns {added: [...], removed: [...]}."""
    old_keys = {s["key"] for s in old}
    new_keys = {s["key"] for s in new}
    return {
        "added": sorted(new_keys - old_keys),
        "removed": sorted(old_keys - new_keys),
    }


def load_previous_roster() -> list[dict]:
    """Read data/roster.json from the last run. Returns [] if absent."""
    if not ROSTER_FILE.exists():
        return []
    return json.loads(ROSTER_FILE.read_text(encoding="utf-8"))


def save_roster(roster: list[dict]) -> None:
    ROSTER_FILE.parent.mkdir(parents=True, exist_ok=True)
    ROSTER_FILE.write_text(json.dumps(roster, indent=2), encoding="utf-8")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_roster.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/roster.py tests/fleet_monitoring/test_roster.py
git commit -m "feat(fleet-monitoring): roster discovery, apex join, churn diff"
```

---

### Task 8: Overlay loader — attach `fixed-sites.yml` data (`overlay.py`)

**Files:**
- Create: `projects/fleet_monitoring/overlay.py`
- Test: `tests/fleet_monitoring/test_overlay.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_overlay.py
from projects.fleet_monitoring.overlay import build_overlay_index


def test_build_overlay_index_keys_by_apex():
    tracker = {"sites": [
        {"install": "client-d", "apex": "client-d.example.com", "fix_date": "2026-05-01",
         "pre_fix_bandwidth_gb_30d": 167.6, "pre_fix_mb_per_visit": 37.6,
         "skip_country_challenge": False},
    ]}
    idx = build_overlay_index(tracker)
    assert "client-d.example.com" in idx
    assert idx["client-d.example.com"]["fixed"] is True
    assert idx["client-d.example.com"]["fix_date"] == "2026-05-01"
    assert idx["client-d.example.com"]["pre_fix_bandwidth_gb_30d"] == 167.6
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_overlay.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/overlay.py
"""Load fixed-sites.yml and turn it into an apex-keyed overlay index.

fixed-sites.yml keeps its exact format and role. It is NOT the roster — it is
an overlay marking the managed/fixed subset with baselines and skip flags.
"""
from __future__ import annotations
import yaml

from .models import OVERLAY_FILE


def load_tracker() -> dict:
    """Read fixed-sites.yml. Returns {} if absent."""
    if not OVERLAY_FILE.exists():
        return {}
    return yaml.safe_load(OVERLAY_FILE.read_text(encoding="utf-8")) or {}


def build_overlay_index(tracker: dict) -> dict[str, dict]:
    """apex -> {fixed, fix_date, pre_fix_bandwidth_gb_30d, pre_fix_mb_per_visit,
    skip_country_challenge, fixes, notes}."""
    idx: dict[str, dict] = {}
    for site in tracker.get("sites", []) or []:
        apex = (site.get("apex") or "").strip().lower()
        if not apex:
            continue
        idx[apex] = {
            "fixed": True,
            "fix_date": site.get("fix_date"),
            "pre_fix_bandwidth_gb_30d": site.get("pre_fix_bandwidth_gb_30d"),
            "pre_fix_mb_per_visit": site.get("pre_fix_mb_per_visit"),
            "skip_country_challenge": site.get("skip_country_challenge", False),
            "fixes": site.get("fixes", []),
        }
    return idx
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_overlay.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/overlay.py tests/fleet_monitoring/test_overlay.py
git commit -m "feat(fleet-monitoring): fixed-sites.yml overlay loader"
```

---

### Task 9: Probe sampling + execution (`probes.py`)

**Files:**
- Create: `projects/fleet_monitoring/probes.py`
- Test: `tests/fleet_monitoring/test_probes.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_probes.py
from projects.fleet_monitoring.probes import select_probe_targets


def test_select_probe_targets_includes_all_managed_plus_rotating_sample():
    roster = [{"key": f"site{i}.com"} for i in range(100)]
    managed = {"site3.com", "site7.com"}
    # day 0 of rotation
    day0 = select_probe_targets(roster, managed, day_index=0, sample_size=10)
    assert "site3.com" in day0 and "site7.com" in day0   # managed always probed
    assert len(day0) == 12                                # 2 managed + 10 sampled
    # a later rotation day picks a different unmanaged slice
    day1 = select_probe_targets(roster, managed, day_index=1, sample_size=10)
    unmanaged_day0 = set(day0) - managed
    unmanaged_day1 = set(day1) - managed
    assert unmanaged_day0 != unmanaged_day1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_probes.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/probes.py
"""Bot-probe target selection + execution.

Strategy (spec §5): probe every managed site each run, plus a rotating daily
sample of unmanaged sites so the whole fleet is covered ~fortnightly.
Probe-on-alert is wired in collect.py (alerting sites added to the target set).
"""
from __future__ import annotations
import os
import subprocess

PROBE_BOTS = [
    ("Browser",       "Mozilla/5.0 (Windows NT 10.0) Chrome/120.0",                                              200),
    ("GPTBot",        "Mozilla/5.0 (compatible; GPTBot/1.0; +https://openai.com/gptbot)",                         200),
    ("ClaudeBot",     "Mozilla/5.0 (compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",                        200),
    ("PerplexityBot", "Mozilla/5.0 (compatible; PerplexityBot/1.0)",                                              200),
    ("Bytespider",    "Mozilla/5.0 (compatible; Bytespider; spider-feedback@bytedance.com)",                      403),
    ("Diffbot",       "Mozilla/5.0 (compatible; Diffbot/0.1)",                                                    403),
    ("Amazonbot",     "Mozilla/5.0 (compatible; Amazonbot/0.1; +https://developer.amazon.com/support/amazonbot)", 403),
]

SAMPLE_SIZE = 20


def select_probe_targets(roster: list[dict], managed_keys: set[str],
                         day_index: int, sample_size: int = SAMPLE_SIZE) -> list[str]:
    """Return the site keys to probe this run: all managed + a rotating unmanaged slice."""
    unmanaged = sorted(s["key"] for s in roster if s["key"] not in managed_keys)
    targets = set(managed_keys & {s["key"] for s in roster})
    if unmanaged and sample_size > 0:
        start = (day_index * sample_size) % len(unmanaged)
        window = (unmanaged + unmanaged)[start:start + sample_size]
        targets.update(window)
    return sorted(targets)


def curl_probe(url: str, ua: str, timeout: int = 12) -> int:
    """HTTP status code for a UA-spoofed HEAD request, or 0 on error.

    shell=True works around a curl error-43 quirk on Windows. UA/url are
    quote-escaped; the only callers pass hardcoded UAs + roster domains.
    """
    null = "NUL" if os.name == "nt" else "/dev/null"
    safe_ua = ua.replace('"', '\\"')
    safe_url = url.replace('"', '\\"')
    cmd = (f'curl -s -o {null} -w "%{{http_code}}" -I '
           f'-A "{safe_ua}" -L --max-time {timeout} "{safe_url}"')
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout + 5, shell=True)
        out = (r.stdout or "").strip()
        return int(out) if out.isdigit() else 0
    except Exception:
        return 0


def probe_site(apex: str) -> dict:
    """Run all PROBE_BOTS against https://www.{apex}/. Returns {ua: {http, expected, ok}}."""
    url = f"https://www.{apex}/"
    out = {}
    for label, ua, expected in PROBE_BOTS:
        code = curl_probe(url, ua)
        out[label] = {"http": code, "expected": expected, "ok": code == expected}
    return out
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_probes.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/probes.py tests/fleet_monitoring/test_probes.py
git commit -m "feat(fleet-monitoring): probe target sampling + execution"
```

---

### Task 10: Timeseries rollup append/read (`timeseries.py`)

**Files:**
- Create: `projects/fleet_monitoring/timeseries.py`
- Test: `tests/fleet_monitoring/test_timeseries.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_timeseries.py
import json
from projects.fleet_monitoring.timeseries import rollup_rows, append_rollup, read_series


def test_rollup_rows_extracts_one_row_per_site():
    snapshot = {
        "date": "2026-05-16",
        "sites": [
            {"key": "client-d.example.com",
             "wpe": {"bandwidth_gb_30d": 113.8, "billable_visits_30d": 3313, "mb_per_visit": 34.4},
             "cf": {"analytics": {"cache_hit_rate": 78.0, "threats": 12}},
             "alerts_count": 1},
        ],
    }
    rows = rollup_rows(snapshot)
    assert rows == [{"date": "2026-05-16", "key": "client-d.example.com", "bandwidth_gb": 113.8,
                     "billable_visits": 3313, "mb_per_visit": 34.4,
                     "cache_hit_rate": 78.0, "threats": 12, "alert_count": 1}]


def test_append_and_read_roundtrip(tmp_path, monkeypatch):
    import projects.fleet_monitoring.timeseries as ts
    f = tmp_path / "timeseries.jsonl"
    monkeypatch.setattr(ts, "TIMESERIES_FILE", f)
    append_rollup([{"date": "2026-05-16", "key": "client-d.example.com", "bandwidth_gb": 113.8,
                    "billable_visits": 3313, "mb_per_visit": 34.4,
                    "cache_hit_rate": 78.0, "threats": 12, "alert_count": 1}])
    series = read_series("client-d.example.com")
    assert len(series) == 1 and series[0]["bandwidth_gb"] == 113.8
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_timeseries.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/timeseries.py
"""Compact append-only per-site daily rollup. Charts read this, never the raw snapshots."""
from __future__ import annotations
import json

from .models import TIMESERIES_FILE


def rollup_rows(snapshot: dict) -> list[dict]:
    """One compact row per site from a full snapshot."""
    rows = []
    for s in snapshot.get("sites", []):
        wpe = s.get("wpe") or {}
        cf_an = (s.get("cf") or {}).get("analytics") or {}
        rows.append({
            "date": snapshot["date"],
            "key": s["key"],
            "bandwidth_gb": wpe.get("bandwidth_gb_30d"),
            "billable_visits": wpe.get("billable_visits_30d"),
            "mb_per_visit": wpe.get("mb_per_visit"),
            "cache_hit_rate": cf_an.get("cache_hit_rate"),
            "threats": cf_an.get("threats"),
            "alert_count": s.get("alerts_count", 0),
        })
    return rows


def append_rollup(rows: list[dict]) -> None:
    """Append rollup rows to timeseries.jsonl (one JSON object per line)."""
    TIMESERIES_FILE.parent.mkdir(parents=True, exist_ok=True)
    with TIMESERIES_FILE.open("a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")


def read_all() -> list[dict]:
    """Read every rollup row. Cheap — the file is one short line per site per day."""
    if not TIMESERIES_FILE.exists():
        return []
    out = []
    for line in TIMESERIES_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def read_series(key: str) -> list[dict]:
    """All rollup rows for one site, oldest first."""
    return [r for r in read_all() if r.get("key") == key]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_timeseries.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/timeseries.py tests/fleet_monitoring/test_timeseries.py
git commit -m "feat(fleet-monitoring): timeseries rollup append/read"
```

---

### Task 11: Collect orchestration (`collect.py`)

**Files:**
- Create: `projects/fleet_monitoring/collect.py`
- Test: `tests/fleet_monitoring/test_collect.py`

`collect.py` ties Tasks 4–10 together: discover roster → pull WPE usage → pull CF config + analytics → attach overlay → run sampled probes → assemble + write the dated snapshot. The pure assembly function `assemble_snapshot` is unit-tested; the network `collect()` coroutine is exercised in Task 19's integration test.

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_collect.py
from projects.fleet_monitoring.collect import assemble_snapshot


def test_assemble_snapshot_merges_sources_and_records_coverage():
    roster = [
        {"key": "client-d.example.com", "apex": "client-d.example.com", "join_state": "wpe+cf",
         "wpe_install": "client-d", "wpe_account": "a1", "wpe_install_id": "i1",
         "cf_zone_id": "z1"},
        {"key": "cfonly.com", "apex": "cfonly.com", "join_state": "cf-only",
         "wpe_install": None, "wpe_account": None, "wpe_install_id": None,
         "cf_zone_id": "z2"},
    ]
    wpe_metrics = {"i1": {"bandwidth_gb_30d": 113.8, "billable_visits_30d": 3313,
                          "mb_per_visit": 34.4}}
    cf_configs = {"z1": {"settings": {"ssl": "strict"}}, "z2": {"error": "boom"}}
    cf_analytics = {"z1": {"requests_30d": 100, "threats": 5, "cache_hit_rate": 60.0},
                    "z2": {"requests_30d": 0, "threats": 0, "cache_hit_rate": 0.0}}
    overlay_idx = {"client-d.example.com": {"fixed": True, "fix_date": "2026-05-01"}}
    probes = {"client-d.example.com": {"GPTBot": {"http": 200, "expected": 200, "ok": True}}}

    snap = assemble_snapshot("2026-05-16", roster, wpe_metrics, cf_configs,
                             cf_analytics, overlay_idx, probes)

    assert snap["schema_version"] == 1
    assert snap["date"] == "2026-05-16"
    by_key = {s["key"]: s for s in snap["sites"]}
    assert by_key["client-d.example.com"]["wpe"]["bandwidth_gb_30d"] == 113.8
    assert by_key["client-d.example.com"]["overlay"]["fixed"] is True
    assert by_key["client-d.example.com"]["probe"]["GPTBot"]["ok"] is True
    assert by_key["cfonly.com"]["wpe"] is None
    # coverage: client-d cf config ok, cfonly cf config errored
    assert snap["run"]["coverage"]["cf_config"] == "1/2"
    assert snap["run"]["coverage"]["wpe"] == "1/1"   # only 1 site has a wpe install
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_collect.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/collect.py
"""Collect stage — discover the fleet roster and pull WPE + CF metrics into a snapshot.

Public surface:
  assemble_snapshot(...)  pure — merges already-fetched data into the snapshot dict
  collect()               async — does the network I/O, then calls assemble_snapshot
"""
from __future__ import annotations
import argparse
import asyncio
import json
import sys
from datetime import date, datetime, timezone

from skills.cloudflare.client import get_cf_client
from . import wpe_api, cf_api, roster as roster_mod, overlay as overlay_mod, probes as probes_mod
from .models import SCHEMA_VERSION, SNAPSHOTS_DIR


def assemble_snapshot(today: str, roster: list[dict], wpe_metrics: dict[str, dict],
                      cf_configs: dict[str, dict], cf_analytics: dict[str, dict],
                      overlay_idx: dict[str, dict], probes: dict[str, dict],
                      duration_s: int = 0) -> dict:
    """Merge already-fetched data into the snapshot structure. Pure — no I/O."""
    sites = []
    wpe_ok = wpe_total = 0
    cfg_ok = cfg_total = 0
    for r in roster:
        entry = {
            "key": r["key"], "apex": r["apex"], "join_state": r["join_state"],
            "wpe": None, "cf": None, "probe": None, "overlay": None,
        }
        if r.get("wpe_install_id"):
            wpe_total += 1
            m = wpe_metrics.get(r["wpe_install_id"])
            if m:
                wpe_ok += 1
                entry["wpe"] = {"install": r["wpe_install"], "account": r["wpe_account"], **m}
            else:
                entry["wpe"] = None
        if r.get("cf_zone_id"):
            cfg_total += 1
            cfg = cf_configs.get(r["cf_zone_id"]) or {}
            an = cf_analytics.get(r["cf_zone_id"]) or {}
            if cfg and "error" not in cfg:
                cfg_ok += 1
            entry["cf"] = {"zone_id": r["cf_zone_id"], "config": cfg, "analytics": an}
        entry["overlay"] = overlay_idx.get(r["key"])
        entry["probe"] = probes.get(r["key"])
        sites.append(entry)

    return {
        "schema_version": SCHEMA_VERSION,
        "date": today,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "run": {
            "duration_s": duration_s,
            "coverage": {
                "wpe": f"{wpe_ok}/{wpe_total}",
                "cf_config": f"{cfg_ok}/{cfg_total}",
            },
        },
        "roster_summary": {
            "total": len(roster),
            "wpe+cf": sum(1 for r in roster if r["join_state"] == "wpe+cf"),
            "wpe-only": sum(1 for r in roster if r["join_state"] == "wpe-only"),
            "cf-only": sum(1 for r in roster if r["join_state"] == "cf-only"),
        },
        "sites": sites,
    }


def write_snapshot(snapshot: dict) -> "Path":
    """Write the dated snapshot JSON. Returns the path."""
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    out = SNAPSHOTS_DIR / f"{snapshot['date']}.json"
    out.write_text(json.dumps(snapshot, indent=2, default=str), encoding="utf-8")
    return out


async def collect(run_probes: bool = True) -> dict:
    """Full network collect. Returns the snapshot dict (also written to disk)."""
    started = datetime.now(timezone.utc)
    today = date.today().isoformat()
    print("Discovering fleet roster...")
    installs = await asyncio.to_thread(wpe_api.list_installs)
    client = get_cf_client()
    zones = await client.get_all_zones()
    roster = roster_mod.join_roster(installs, zones)
    print(f"  {len(roster)} sites ({len(installs)} WPE installs, {len(zones)} CF zones)")

    # WPE usage — sync, run in threads
    print("Pulling WPE usage...")
    wpe_metrics: dict[str, dict] = {}

    def _pull_one(install_id: str) -> tuple[str, dict | None]:
        return install_id, wpe_api.parse_usage_rollup(wpe_api.get_install_usage(install_id))

    install_ids = [r["wpe_install_id"] for r in roster if r.get("wpe_install_id")]
    results = await asyncio.gather(*(asyncio.to_thread(_pull_one, iid) for iid in install_ids))
    for iid, m in results:
        if m:
            wpe_metrics[iid] = m

    # CF config + analytics — async, client semaphore bounds concurrency
    print("Pulling CF config + analytics...")
    cf_configs: dict[str, dict] = {}
    cf_analytics: dict[str, dict] = {}
    zone_jobs = [(r["cf_zone_id"], r["apex"]) for r in roster if r.get("cf_zone_id")]
    cfg_results = await asyncio.gather(
        *(cf_api.fetch_zone_config(client, zid, apex) for zid, apex in zone_jobs))
    an_results = await asyncio.gather(
        *(cf_api.fetch_zone_analytics(client, zid) for zid, _ in zone_jobs))
    for (zid, _), cfg, an in zip(zone_jobs, cfg_results, an_results):
        cf_configs[zid] = cfg
        cf_analytics[zid] = an

    # Overlay
    overlay_idx = overlay_mod.build_overlay_index(overlay_mod.load_tracker())

    # Probes — managed set + rotating sample
    probes: dict[str, dict] = {}
    if run_probes:
        managed = set(overlay_idx.keys())
        day_index = (date.today() - date(2026, 5, 16)).days
        targets = probes_mod.select_probe_targets(roster, managed, day_index)
        print(f"Probing {len(targets)} sites...")
        for key in targets:
            probes[key] = await asyncio.to_thread(probes_mod.probe_site, key)

    duration_s = int((datetime.now(timezone.utc) - started).total_seconds())
    snapshot = assemble_snapshot(today, roster, wpe_metrics, cf_configs,
                                 cf_analytics, overlay_idx, probes, duration_s)
    out = write_snapshot(snapshot)
    roster_mod.save_roster(roster)
    print(f"Snapshot written: {out}")
    return snapshot


def main():
    p = argparse.ArgumentParser(description="Fleet monitoring — collect stage")
    p.add_argument("--no-probes", action="store_true", help="Skip bot probes")
    args = p.parse_args()
    try:
        asyncio.run(collect(run_probes=not args.no_probes))
    except Exception as e:
        print(f"COLLECT FAILED: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_collect.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/collect.py tests/fleet_monitoring/test_collect.py
git commit -m "feat(fleet-monitoring): collect stage — roster + WPE + CF into snapshot"
```

---

## Phase 2 — Analyze

### Task 12: Baseline math (`baselines.py`)

**Files:**
- Create: `projects/fleet_monitoring/baselines.py`
- Test: `tests/fleet_monitoring/test_baselines.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_baselines.py
from projects.fleet_monitoring.baselines import baseline, metric_history


def test_baseline_returns_none_below_minimum():
    assert baseline([10, 20, 30]) is None              # only 3 values, min is 7


def test_baseline_is_trailing_median():
    # 8 values — enough; median of last 14 (all 8) of [1..8] is 4.5
    assert baseline([1, 2, 3, 4, 5, 6, 7, 8]) == 4.5


def test_baseline_ignores_none_values():
    assert baseline([10, None, 10, 10, 10, 10, 10, None]) == 10


def test_metric_history_extracts_nested_path():
    history = [
        {"wpe": {"bandwidth_gb_30d": 100}},
        {"wpe": {"bandwidth_gb_30d": 110}},
        {"wpe": None},
    ]
    assert metric_history(history, ("wpe", "bandwidth_gb_30d")) == [100, 110, None]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_baselines.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/baselines.py
"""Per-site rolling baselines — trailing median, robust to the spikes we hunt."""
from __future__ import annotations
import statistics

BASELINE_WINDOW = 14   # snapshots
BASELINE_MIN = 7       # need at least this many real values


def baseline(values: list) -> float | None:
    """Trailing median of up to BASELINE_WINDOW values. None if < BASELINE_MIN present."""
    vals = [v for v in values[-BASELINE_WINDOW:] if v is not None]
    if len(vals) < BASELINE_MIN:
        return None
    return statistics.median(vals)


def metric_history(history: list[dict], path: tuple) -> list:
    """Extract one metric across history entries. path e.g. ('wpe','bandwidth_gb_30d')."""
    out = []
    for entry in history:
        v = entry
        for k in path:
            v = v.get(k) if isinstance(v, dict) else None
        out.append(v)
    return out
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_baselines.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/baselines.py tests/fleet_monitoring/test_baselines.py
git commit -m "feat(fleet-monitoring): rolling baseline math"
```

---

### Task 13: Rule registry + bandwidth/MB-per-visit/bot-ratio rules

**Files:**
- Create: `projects/fleet_monitoring/rules/bandwidth_spike.py`
- Create: `projects/fleet_monitoring/rules/mb_per_visit_high.py`
- Create: `projects/fleet_monitoring/rules/bot_ratio.py`
- Modify: `projects/fleet_monitoring/rules/__init__.py`
- Test: `tests/fleet_monitoring/test_rules_bandwidth.py`

Every rule module exposes `RULE_ID: str` and `evaluate(site: dict, history: list[dict]) -> list[Alert]`. `history` is the same site's entries from prior snapshots, oldest first (current run excluded).

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_rules_bandwidth.py
from projects.fleet_monitoring.rules import bandwidth_spike, mb_per_visit_high, bot_ratio


def _hist(bw_values):
    return [{"wpe": {"bandwidth_gb_30d": v}} for v in bw_values]


def test_bandwidth_spike_fires_above_baseline_and_floor():
    site = {"key": "x.com", "wpe": {"bandwidth_gb_30d": 90}}
    history = _hist([40] * 8)                 # baseline 40 → 90 > 40*1.4 and > 20
    alerts = bandwidth_spike.evaluate(site, history)
    assert len(alerts) == 1
    assert alerts[0].rule == "bandwidth_spike"
    assert alerts[0].severity in ("warning", "critical")


def test_bandwidth_spike_silent_below_absolute_floor():
    site = {"key": "tiny.com", "wpe": {"bandwidth_gb_30d": 5}}
    history = _hist([1] * 8)                   # 5 > 1*1.4 but < 20 GB floor
    assert bandwidth_spike.evaluate(site, history) == []


def test_bandwidth_spike_silent_without_baseline():
    site = {"key": "new.com", "wpe": {"bandwidth_gb_30d": 90}}
    assert bandwidth_spike.evaluate(site, _hist([40] * 3)) == []   # < 7 snapshots


def test_mb_per_visit_high_fires_over_threshold():
    site = {"key": "x.com", "wpe": {"mb_per_visit": 47, "bandwidth_gb_30d": 50}}
    alerts = mb_per_visit_high.evaluate(site, [])
    assert len(alerts) == 1 and alerts[0].rule == "mb_per_visit_high"


def test_bot_ratio_fires_on_low_billable_share():
    site = {"key": "x.com",
            "wpe": {"billable_visits_30d": 200, "total_visits_30d": 20000,
                    "bandwidth_gb_30d": 80}}
    alerts = bot_ratio.evaluate(site, [])
    assert len(alerts) == 1 and alerts[0].rule == "bot_ratio"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_rules_bandwidth.py -v`
Expected: FAIL with `ModuleNotFoundError: ...rules.bandwidth_spike`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/rules/bandwidth_spike.py
"""Rule: bandwidth materially above the site's rolling baseline."""
from __future__ import annotations
from ..models import Alert, SEVERITY_WARNING, SEVERITY_CRITICAL
from ..baselines import baseline, metric_history

RULE_ID = "bandwidth_spike"
SPIKE_FACTOR = 1.4
ABSOLUTE_FLOOR_GB = 20.0


def evaluate(site: dict, history: list[dict]) -> list[Alert]:
    wpe = site.get("wpe") or {}
    current = wpe.get("bandwidth_gb_30d")
    if current is None or current < ABSOLUTE_FLOOR_GB:
        return []
    base = baseline(metric_history(history, ("wpe", "bandwidth_gb_30d")))
    if base is None or base <= 0:
        return []
    if current <= base * SPIKE_FACTOR:
        return []
    ratio = current / base
    severity = SEVERITY_CRITICAL if ratio >= 2.0 else SEVERITY_WARNING
    return [Alert(
        site_key=site["key"], rule=RULE_ID, severity=severity,
        summary=f"bandwidth {current:.0f} GB vs baseline {base:.0f} GB (+{(ratio-1)*100:.0f}%)",
        detail={"current_gb": current, "baseline_gb": round(base, 1),
                "ratio": round(ratio, 2)},
    )]
```

```python
# projects/fleet_monitoring/rules/mb_per_visit_high.py
"""Rule: MB-per-visit over the bot-impacted threshold from the audit playbook."""
from __future__ import annotations
from ..models import Alert, SEVERITY_WARNING, SEVERITY_CRITICAL

RULE_ID = "mb_per_visit_high"
THRESHOLD = 30.0
CRITICAL_THRESHOLD = 60.0
MIN_BANDWIDTH_GB = 10.0   # ignore trivial sites


def evaluate(site: dict, history: list[dict]) -> list[Alert]:
    wpe = site.get("wpe") or {}
    mbv = wpe.get("mb_per_visit")
    bw = wpe.get("bandwidth_gb_30d") or 0
    if mbv is None or mbv < THRESHOLD or bw < MIN_BANDWIDTH_GB:
        return []
    severity = SEVERITY_CRITICAL if mbv >= CRITICAL_THRESHOLD else SEVERITY_WARNING
    return [Alert(
        site_key=site["key"], rule=RULE_ID, severity=severity,
        summary=f"{mbv:.0f} MB/visit — bot-impacted signature",
        detail={"mb_per_visit": mbv, "bandwidth_gb": bw},
    )]
```

```python
# projects/fleet_monitoring/rules/bot_ratio.py
"""Rule: billable visits a tiny share of total while bandwidth is meaningful."""
from __future__ import annotations
from ..models import Alert, SEVERITY_WARNING

RULE_ID = "bot_ratio"
MAX_BILLABLE_SHARE = 0.05   # billable / total below this is suspicious
MIN_BANDWIDTH_GB = 20.0
MIN_TOTAL_VISITS = 1000


def evaluate(site: dict, history: list[dict]) -> list[Alert]:
    wpe = site.get("wpe") or {}
    billable = wpe.get("billable_visits_30d") or 0
    total = wpe.get("total_visits_30d") or 0
    bw = wpe.get("bandwidth_gb_30d") or 0
    if total < MIN_TOTAL_VISITS or bw < MIN_BANDWIDTH_GB:
        return []
    share = billable / total if total else 1.0
    if share >= MAX_BILLABLE_SHARE:
        return []
    return [Alert(
        site_key=site["key"], rule=RULE_ID, severity=SEVERITY_WARNING,
        summary=f"only {share*100:.1f}% of {total:,} visits billable — bot traffic eating bandwidth",
        detail={"billable_visits": billable, "total_visits": total,
                "billable_share": round(share, 4), "bandwidth_gb": bw},
    )]
```

```python
# projects/fleet_monitoring/rules/__init__.py
"""Alert rule registry. Each module exposes RULE_ID and evaluate(site, history)."""
from __future__ import annotations
from . import bandwidth_spike, mb_per_visit_high, bot_ratio

REGISTRY = [bandwidth_spike, mb_per_visit_high, bot_ratio]


def run_all(site: dict, history: list[dict]) -> list:
    """Run every registered rule against one site. Returns a flat list of Alerts."""
    alerts = []
    for module in REGISTRY:
        alerts.extend(module.evaluate(site, history))
    return alerts
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_rules_bandwidth.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/rules/ tests/fleet_monitoring/test_rules_bandwidth.py
git commit -m "feat(fleet-monitoring): rule registry + bandwidth/mbv/bot-ratio rules"
```

---

### Task 14: Config-drift + hard-threshold rules

**Files:**
- Create: `projects/fleet_monitoring/rules/config_drift.py`
- Create: `projects/fleet_monitoring/rules/hard_thresholds.py`
- Modify: `projects/fleet_monitoring/rules/__init__.py`
- Test: `tests/fleet_monitoring/test_rules_drift.py`

`config_drift` diffs the current `cf.config` against the most recent prior `cf.config` in history, then attributes each change against `cf-rule-changes-*.jsonl` (the existing log of changes our own skills make).

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_rules_drift.py
from projects.fleet_monitoring.rules import config_drift, hard_thresholds


def test_config_drift_fires_per_change_with_severity():
    prev = {"cf": {"config": {"settings": {"ssl": "strict", "min_tls_version": "1.2"},
                              "bot": {}, "waf_rules": [], "cache_rules": [],
                              "dns_proxy_apex": None, "dns_proxy_www": True}}}
    site = {"key": "x.com",
            "cf": {"config": {"settings": {"ssl": "full", "min_tls_version": "1.2"},
                              "bot": {}, "waf_rules": [], "cache_rules": [],
                              "dns_proxy_apex": None, "dns_proxy_www": True}}}
    alerts = config_drift.evaluate(site, [prev], rule_changes=[])
    assert len(alerts) == 1
    assert alerts[0].rule == "config_drift"
    assert alerts[0].severity == "critical"          # ssl downgrade
    assert alerts[0].detail["attribution"] == "external"   # no matching log entry


def test_config_drift_attributes_our_own_changes():
    prev = {"cf": {"config": {"settings": {"ssl": "strict"}, "bot": {}, "waf_rules": [],
                              "cache_rules": [], "dns_proxy_apex": None, "dns_proxy_www": None}}}
    site = {"key": "x.com",
            "cf": {"config": {"settings": {"ssl": "full"}, "bot": {}, "waf_rules": [],
                              "cache_rules": [], "dns_proxy_apex": None, "dns_proxy_www": None}}}
    rule_changes = [{"domain": "x.com", "timestamp": "2026-05-16T01:00:00Z"}]
    alerts = config_drift.evaluate(site, [prev], rule_changes=rule_changes)
    assert alerts[0].detail["attribution"] == "us"


def test_hard_thresholds_flag_insecure_tls():
    site = {"key": "x.com", "cf": {"config": {"settings": {"min_tls_version": "1.0"}}}}
    alerts = hard_thresholds.evaluate(site, [])
    assert any(a.rule == "insecure_tls" for a in alerts)
    assert all(a.severity == "critical" for a in alerts)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_rules_drift.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/rules/config_drift.py
"""Rule: CF config changed vs the previous snapshot. One alert per change.

Attribution: a change is tagged "us" if cf-rule-changes-*.jsonl has a log entry
for that domain within ATTRIBUTION_WINDOW_H of now, else "external".
"""
from __future__ import annotations
import glob
import json
from datetime import datetime, timezone

from ..models import Alert, CF_RULE_CHANGES_GLOB
from ..digest import digest_diff

RULE_ID = "config_drift"
ATTRIBUTION_WINDOW_H = 48


def load_rule_changes() -> list[dict]:
    """Read every cf-rule-changes-*.jsonl line. Returns [] if none exist."""
    out = []
    for path in glob.glob(CF_RULE_CHANGES_GLOB):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    return out


def _previous_config(history: list[dict]) -> dict | None:
    for entry in reversed(history):
        cfg = (entry.get("cf") or {}).get("config")
        if cfg and "error" not in cfg:
            return cfg
    return None


def _attribute(site_key: str, rule_changes: list[dict], now: datetime) -> str:
    for ch in rule_changes:
        if ch.get("domain", "").lower() != site_key:
            continue
        ts = ch.get("timestamp")
        if not ts:
            continue
        try:
            when = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            continue
        if abs((now - when).total_seconds()) <= ATTRIBUTION_WINDOW_H * 3600:
            return "us"
    return "external"


def evaluate(site: dict, history: list[dict], rule_changes: list[dict] | None = None) -> list[Alert]:
    current = (site.get("cf") or {}).get("config")
    if not current or "error" in current:
        return []
    previous = _previous_config(history)
    if previous is None:
        return []
    changes = digest_diff(previous, current)
    if not changes:
        return []
    if rule_changes is None:
        rule_changes = load_rule_changes()
    now = datetime.now(timezone.utc)
    attribution = _attribute(site["key"], rule_changes, now)
    alerts = []
    for ch in changes:
        alerts.append(Alert(
            site_key=site["key"], rule=RULE_ID, severity=ch["severity"],
            summary=f"{ch['field']}: {ch['old']} → {ch['new']} ({ch['kind']}, {attribution})",
            detail={**ch, "attribution": attribution},
        ))
    return alerts
```

```python
# projects/fleet_monitoring/rules/hard_thresholds.py
"""Rules: hard thresholds that fire regardless of baseline — site_down, insecure_tls."""
from __future__ import annotations
from ..models import Alert, SEVERITY_CRITICAL

RULE_ID = "hard_thresholds"   # registry label; emits sub-typed rule ids
INSECURE_TLS = {"1.0", "1.1"}


def evaluate(site: dict, history: list[dict]) -> list[Alert]:
    alerts = []
    cfg = (site.get("cf") or {}).get("config") or {}
    settings = cfg.get("settings") or {}
    tls = settings.get("min_tls_version")
    if tls in INSECURE_TLS:
        alerts.append(Alert(
            site_key=site["key"], rule="insecure_tls", severity=SEVERITY_CRITICAL,
            summary=f"min TLS {tls} — insecure",
            detail={"min_tls_version": tls},
        ))
    return alerts
```

Modify `projects/fleet_monitoring/rules/__init__.py` — replace its full contents with:

```python
# projects/fleet_monitoring/rules/__init__.py
"""Alert rule registry. Each module exposes RULE_ID and evaluate(site, history)."""
from __future__ import annotations
from . import (bandwidth_spike, mb_per_visit_high, bot_ratio, config_drift,
               hard_thresholds)

REGISTRY = [bandwidth_spike, mb_per_visit_high, bot_ratio, config_drift, hard_thresholds]


def run_all(site: dict, history: list[dict]) -> list:
    """Run every registered rule against one site. Returns a flat list of Alerts."""
    alerts = []
    for module in REGISTRY:
        alerts.extend(module.evaluate(site, history))
    return alerts
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_rules_drift.py tests/fleet_monitoring/test_rules_bandwidth.py -v`
Expected: PASS (both files — confirms the registry change didn't break Task 13)

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/rules/ tests/fleet_monitoring/test_rules_drift.py
git commit -m "feat(fleet-monitoring): config-drift + hard-threshold rules"
```

---

### Task 15: Probe-failure, new-offender, fix-regression, collection-gap rules

**Files:**
- Create: `projects/fleet_monitoring/rules/probe_failure.py`
- Create: `projects/fleet_monitoring/rules/new_offender.py`
- Create: `projects/fleet_monitoring/rules/fix_regression.py`
- Create: `projects/fleet_monitoring/rules/collection_gap.py`
- Modify: `projects/fleet_monitoring/rules/__init__.py`
- Test: `tests/fleet_monitoring/test_rules_misc.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_rules_misc.py
from projects.fleet_monitoring.rules import (probe_failure, new_offender,
                                             fix_regression, collection_gap)


def test_probe_failure_fires_when_allowlisted_ua_blocked():
    site = {"key": "x.com", "probe": {
        "GPTBot": {"http": 403, "expected": 200, "ok": False},
        "Bytespider": {"http": 403, "expected": 403, "ok": True},
    }}
    alerts = probe_failure.evaluate(site, [])
    assert len(alerts) == 1 and alerts[0].rule == "probe_failure"
    assert "GPTBot" in alerts[0].summary


def test_new_offender_fires_for_unmanaged_bot_signature():
    site = {"key": "x.com", "overlay": None,
            "wpe": {"mb_per_visit": 45, "bandwidth_gb_30d": 60}}
    alerts = new_offender.evaluate(site, [])
    assert len(alerts) == 1 and alerts[0].rule == "new_offender"


def test_new_offender_silent_for_managed_site():
    site = {"key": "x.com", "overlay": {"fixed": True},
            "wpe": {"mb_per_visit": 45, "bandwidth_gb_30d": 60}}
    assert new_offender.evaluate(site, []) == []


def test_fix_regression_fires_when_fixed_site_climbs_back():
    site = {"key": "x.com",
            "overlay": {"fixed": True, "pre_fix_bandwidth_gb_30d": 100},
            "wpe": {"bandwidth_gb_30d": 92}}        # within 10% of pre-fix
    alerts = fix_regression.evaluate(site, [])
    assert len(alerts) == 1 and alerts[0].severity == "critical"


def test_collection_gap_fires_when_expected_data_missing():
    site = {"key": "x.com", "join_state": "wpe+cf", "wpe": None,
            "cf": {"config": {"error": "boom"}}}
    alerts = collection_gap.evaluate(site, [])
    assert len(alerts) >= 1 and all(a.rule == "collection_gap" for a in alerts)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_rules_misc.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/rules/probe_failure.py
"""Rule: a probed site returned an unexpected status for some UA."""
from __future__ import annotations
from ..models import Alert, SEVERITY_WARNING

RULE_ID = "probe_failure"


def evaluate(site: dict, history: list[dict]) -> list[Alert]:
    probe = site.get("probe")
    if not probe:
        return []
    failures = [ua for ua, r in probe.items() if not r.get("ok")]
    if not failures:
        return []
    return [Alert(
        site_key=site["key"], rule=RULE_ID, severity=SEVERITY_WARNING,
        summary=f"probe drift: {', '.join(failures)} returned unexpected codes",
        detail={"failures": {ua: probe[ua] for ua in failures}},
    )]
```

```python
# projects/fleet_monitoring/rules/new_offender.py
"""Rule: an unmanaged site showing the bot-impacted signature — an audit candidate."""
from __future__ import annotations
from ..models import Alert, SEVERITY_INFO

RULE_ID = "new_offender"
MBV_THRESHOLD = 30.0
MIN_BANDWIDTH_GB = 30.0


def evaluate(site: dict, history: list[dict]) -> list[Alert]:
    if site.get("overlay"):                      # already managed — skip
        return []
    wpe = site.get("wpe") or {}
    mbv = wpe.get("mb_per_visit") or 0
    bw = wpe.get("bandwidth_gb_30d") or 0
    if mbv < MBV_THRESHOLD or bw < MIN_BANDWIDTH_GB:
        return []
    return [Alert(
        site_key=site["key"], rule=RULE_ID, severity=SEVERITY_INFO,
        summary=f"unmanaged site, {mbv:.0f} MB/visit, {bw:.0f} GB — audit candidate",
        detail={"mb_per_visit": mbv, "bandwidth_gb": bw},
    )]
```

```python
# projects/fleet_monitoring/rules/fix_regression.py
"""Rule: a managed (fixed) site whose bandwidth has climbed back toward pre-fix."""
from __future__ import annotations
from ..models import Alert, SEVERITY_CRITICAL

RULE_ID = "fix_regression"
REGRESSION_RATIO = 0.85   # current >= 85% of pre-fix baseline = regression


def evaluate(site: dict, history: list[dict]) -> list[Alert]:
    overlay = site.get("overlay")
    if not overlay or not overlay.get("fixed"):
        return []
    pre_fix = overlay.get("pre_fix_bandwidth_gb_30d")
    wpe = site.get("wpe") or {}
    current = wpe.get("bandwidth_gb_30d")
    if pre_fix is None or current is None or pre_fix <= 0:
        return []
    if current < pre_fix * REGRESSION_RATIO:
        return []
    return [Alert(
        site_key=site["key"], rule=RULE_ID, severity=SEVERITY_CRITICAL,
        summary=f"fixed site back at {current:.0f} GB vs pre-fix {pre_fix:.0f} GB — fix may have lapsed",
        detail={"current_gb": current, "pre_fix_gb": pre_fix},
    )]
```

```python
# projects/fleet_monitoring/rules/collection_gap.py
"""Rule: self-monitoring — a site we expected data from returned nothing."""
from __future__ import annotations
from ..models import Alert, SEVERITY_WARNING

RULE_ID = "collection_gap"


def evaluate(site: dict, history: list[dict]) -> list[Alert]:
    alerts = []
    join = site.get("join_state", "")
    if "wpe" in join and site.get("wpe") is None:
        alerts.append(Alert(
            site_key=site["key"], rule=RULE_ID, severity=SEVERITY_WARNING,
            summary="WPE usage missing — collection gap",
            detail={"source": "wpe", "join_state": join},
        ))
    cf = site.get("cf") or {}
    cfg = cf.get("config") or {}
    if cf and "error" in cfg:
        alerts.append(Alert(
            site_key=site["key"], rule=RULE_ID, severity=SEVERITY_WARNING,
            summary=f"CF config fetch failed — collection gap ({cfg['error']})",
            detail={"source": "cf_config", "error": cfg["error"]},
        ))
    return alerts
```

Modify `projects/fleet_monitoring/rules/__init__.py` — replace its full contents with:

```python
# projects/fleet_monitoring/rules/__init__.py
"""Alert rule registry. Each module exposes RULE_ID and evaluate(site, history)."""
from __future__ import annotations
from . import (bandwidth_spike, mb_per_visit_high, bot_ratio, config_drift,
               hard_thresholds, probe_failure, new_offender, fix_regression,
               collection_gap)

REGISTRY = [bandwidth_spike, mb_per_visit_high, bot_ratio, config_drift,
            hard_thresholds, probe_failure, new_offender, fix_regression,
            collection_gap]


def run_all(site: dict, history: list[dict]) -> list:
    """Run every registered rule against one site. Returns a flat list of Alerts."""
    alerts = []
    for module in REGISTRY:
        alerts.extend(module.evaluate(site, history))
    return alerts
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/ -k rules -v`
Expected: PASS (all three rule test files)

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/rules/ tests/fleet_monitoring/test_rules_misc.py
git commit -m "feat(fleet-monitoring): probe/new-offender/regression/collection-gap rules"
```

---

### Task 16: Alert lifecycle (`lifecycle.py`)

**Files:**
- Create: `projects/fleet_monitoring/lifecycle.py`
- Test: `tests/fleet_monitoring/test_lifecycle.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_lifecycle.py
from projects.fleet_monitoring.models import Alert, SEVERITY_WARNING
from projects.fleet_monitoring.lifecycle import assign_states


def _alert(site, rule, detail):
    return Alert(site, rule, SEVERITY_WARNING, "x", detail)


def test_assign_states_marks_new_ongoing_resolved():
    prev = [
        _alert("a.com", "bandwidth_spike", {"v": 1}),    # will persist → ongoing
        _alert("b.com", "bot_ratio", {"v": 2}),          # gone this run → resolved
    ]
    current = [
        _alert("a.com", "bandwidth_spike", {"v": 1}),    # same fp → ongoing
        _alert("c.com", "probe_failure", {"v": 3}),      # brand new → new
    ]
    result = assign_states(current, prev)
    by_site = {a.site_key: a for a in result}
    assert by_site["a.com"].state == "ongoing"
    assert by_site["c.com"].state == "new"
    assert by_site["b.com"].state == "resolved"           # carried in from prev
    assert by_site["b.com"] not in current                # resolved alerts appended
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_lifecycle.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/lifecycle.py
"""Alert lifecycle — diff this run's alerts against the last run's.

new       : fingerprint absent from the previous run
ongoing   : fingerprint present in both runs
resolved  : fingerprint present in the previous run, absent now (appended to output)
muted alerts keep their 'muted' state — apply_mutes runs after this.
"""
from __future__ import annotations
import json

from .models import Alert, ALERTS_LATEST_FILE


def assign_states(current: list[Alert], previous: list[Alert]) -> list[Alert]:
    """Return current alerts with states assigned, plus resolved carry-ins."""
    prev_fps = {a.fingerprint() for a in previous}
    cur_fps = {a.fingerprint() for a in current}

    for alert in current:
        alert.state = "ongoing" if alert.fingerprint() in prev_fps else "new"

    resolved = []
    for alert in previous:
        if alert.fingerprint() not in cur_fps:
            alert.state = "resolved"
            resolved.append(alert)

    return current + resolved


def load_previous_alerts() -> list[Alert]:
    """Read data/alerts-latest.json. Returns [] if absent."""
    if not ALERTS_LATEST_FILE.exists():
        return []
    raw = json.loads(ALERTS_LATEST_FILE.read_text(encoding="utf-8"))
    return [Alert.from_dict(d) for d in raw]


def save_alerts(alerts: list[Alert]) -> None:
    """Persist this run's alerts (states included) for next run's lifecycle diff."""
    ALERTS_LATEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    ALERTS_LATEST_FILE.write_text(
        json.dumps([a.to_dict() for a in alerts], indent=2), encoding="utf-8")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_lifecycle.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/lifecycle.py tests/fleet_monitoring/test_lifecycle.py
git commit -m "feat(fleet-monitoring): alert lifecycle (new/ongoing/resolved)"
```

---

### Task 17: Analyze orchestration (`analyze.py`)

**Files:**
- Create: `projects/fleet_monitoring/analyze.py`
- Test: `tests/fleet_monitoring/test_analyze.py`

`analyze.py` loads snapshots, builds per-site history, runs the rule registry, applies lifecycle + mutes, writes alerts back into the latest snapshot file (adds `alerts` + per-site `alerts_count`), and persists `alerts-latest.json`.

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_analyze.py
from projects.fleet_monitoring.analyze import build_histories, analyze_snapshot


def test_build_histories_groups_prior_entries_by_key_oldest_first():
    older = {"date": "2026-05-14", "sites": [{"key": "a.com", "wpe": {"bandwidth_gb_30d": 10}}]}
    newer = {"date": "2026-05-15", "sites": [{"key": "a.com", "wpe": {"bandwidth_gb_30d": 20}}]}
    hist = build_histories([older, newer])
    assert [h["wpe"]["bandwidth_gb_30d"] for h in hist["a.com"]] == [10, 20]


def test_analyze_snapshot_attaches_alerts_and_counts():
    history_snaps = [
        {"date": f"2026-05-{d:02d}", "sites": [{"key": "x.com",
         "wpe": {"bandwidth_gb_30d": 40}}]} for d in range(1, 9)
    ]
    current = {"date": "2026-05-09", "schema_version": 1, "sites": [
        {"key": "x.com", "join_state": "wpe-only",
         "wpe": {"bandwidth_gb_30d": 90}, "cf": None, "probe": None, "overlay": None},
    ]}
    enriched, alerts = analyze_snapshot(current, history_snaps,
                                        previous_alerts=[], mute_entries=[])
    assert enriched["sites"][0]["alerts_count"] >= 1
    assert any(a.rule == "bandwidth_spike" for a in alerts)
    assert all(a.state in ("new", "ongoing", "resolved", "muted") for a in alerts)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_analyze.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/analyze.py
"""Analyze stage — baselines + rule registry + lifecycle + mutes over the latest snapshot."""
from __future__ import annotations
import argparse
import json
import sys

from .models import SNAPSHOTS_DIR
from .rules import run_all
from .rules.config_drift import load_rule_changes
from .lifecycle import assign_states, load_previous_alerts, save_alerts
from .mutes import apply_mutes, load_mute_entries


def load_snapshots() -> list[dict]:
    """Every snapshot JSON, oldest first."""
    out = []
    for path in sorted(SNAPSHOTS_DIR.glob("*.json")):
        out.append(json.loads(path.read_text(encoding="utf-8")))
    return out


def build_histories(snapshots: list[dict]) -> dict[str, list[dict]]:
    """key -> [site-entry, ...] across the given snapshots, oldest first."""
    hist: dict[str, list[dict]] = {}
    for snap in snapshots:
        for site in snap.get("sites", []):
            hist.setdefault(site["key"], []).append(site)
    return hist


def analyze_snapshot(current: dict, history_snaps: list[dict],
                     previous_alerts: list, mute_entries: list[dict]) -> tuple[dict, list]:
    """Run rules over `current`. Returns (enriched_snapshot, alerts_with_states).

    `history_snaps` are PRIOR snapshots only (current excluded).
    """
    histories = build_histories(history_snaps)
    rule_changes = load_rule_changes()

    all_alerts = []
    per_site_counts: dict[str, int] = {}
    for site in current.get("sites", []):
        site_history = histories.get(site["key"], [])
        # config_drift needs rule_changes — pass via the site's history call:
        site_alerts = []
        for module in __import__("projects.fleet_monitoring.rules",
                                 fromlist=["REGISTRY"]).REGISTRY:
            if module.__name__.endswith("config_drift"):
                site_alerts.extend(module.evaluate(site, site_history,
                                                   rule_changes=rule_changes))
            else:
                site_alerts.extend(module.evaluate(site, site_history))
        all_alerts.extend(site_alerts)
        per_site_counts[site["key"]] = len(site_alerts)

    all_alerts = assign_states(all_alerts, previous_alerts)
    all_alerts = apply_mutes(all_alerts, mute_entries)

    # Recompute counts to exclude muted/resolved from the per-site badge.
    active_counts: dict[str, int] = {}
    for a in all_alerts:
        if a.state in ("new", "ongoing"):
            active_counts[a.site_key] = active_counts.get(a.site_key, 0) + 1
    for site in current.get("sites", []):
        site["alerts_count"] = active_counts.get(site["key"], 0)

    current["alerts"] = [a.to_dict() for a in all_alerts]
    return current, all_alerts


def analyze() -> tuple[dict, list]:
    """Load all snapshots, analyze the latest, write results back. Returns (snapshot, alerts)."""
    snapshots = load_snapshots()
    if not snapshots:
        raise SystemExit("No snapshots found. Run collect first.")
    current = snapshots[-1]
    history = snapshots[:-1]
    enriched, alerts = analyze_snapshot(current, history, load_previous_alerts(),
                                        load_mute_entries())
    # Write the enriched snapshot back
    out = SNAPSHOTS_DIR / f"{enriched['date']}.json"
    out.write_text(json.dumps(enriched, indent=2, default=str), encoding="utf-8")
    save_alerts(alerts)
    new_count = sum(1 for a in alerts if a.state == "new")
    print(f"Analyzed {enriched['date']}: {len(alerts)} alerts, {new_count} new")
    return enriched, alerts


def main():
    argparse.ArgumentParser(description="Fleet monitoring — analyze stage").parse_args()
    try:
        analyze()
    except Exception as e:
        print(f"ANALYZE FAILED: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_analyze.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/analyze.py tests/fleet_monitoring/test_analyze.py
git commit -m "feat(fleet-monitoring): analyze stage — rules + lifecycle + mutes"
```

---

## Phase 3 — Render

### Task 18: Render the tabbed dashboard (`render.py`)

**Files:**
- Create: `projects/fleet_monitoring/render.py`
- Test: `tests/fleet_monitoring/test_render.py`

`render.py` builds a single self-contained `dashboard.html` with four tabs (Overview, Sites, Trends, Changelog) using plain Python string formatting, an inline `<style>` design system, and one inline `<script>` for tab switching, table sort, and site search. No template engine, no external assets.

**This dashboard must be genuinely polished and user-friendly** — it is the thing the operator opens every day. UX requirements:
- An inline CSS design system (CSS custom properties for colors/spacing): calm light theme, white cards with subtle borders + shadow, consistent severity colors (critical red / warning amber / info blue / ok green).
- **Overview tab leads with a row of 4 KPI stat cards** (Total fleet bandwidth · Sites monitored · New alerts · Collection coverage) so the state is readable in 2 seconds, then the prominent "Needs Attention" panel (left red border), then the Fleet Rollup with per-account bandwidth bars.
- Sticky dark header (with a fresh/stale freshness pill) and sticky tab nav.
- Friendly empty states — "All clear ✓" with a green check when there are no new alerts.
- Sites tab: a live search/filter box, zebra-striped rows, hover highlight, right-aligned monospace numerics, click-to-sort columns, alert-count badges.
- Trends tab: a pure-CSS bar chart of fleet bandwidth over time (no charting library), with a friendly "history builds over time" empty state.
- Changelog tab: drift table with severity pills and us/external attribution pills.
- Responsive enough to not break on a narrow window.

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_render.py
from projects.fleet_monitoring.render import render_html


def _snapshot():
    return {
        "date": "2026-05-16",
        "captured_at": "2026-05-16T06:04:00+00:00",
        "run": {"duration_s": 840, "coverage": {"wpe": "243/248", "cf_config": "266/268"}},
        "roster_summary": {"total": 247, "wpe+cf": 200, "wpe-only": 30, "cf-only": 17},
        "sites": [
            {"key": "client-d.example.com", "join_state": "wpe+cf",
             "wpe": {"account": "a1", "bandwidth_gb_30d": 113.8, "mb_per_visit": 34.4,
                     "billable_visits_30d": 3313},
             "cf": {"analytics": {"cache_hit_rate": 78.0, "threats": 12}},
             "alerts_count": 0},
        ],
        "alerts": [
            {"site_key": "client-r.com", "rule": "config_drift", "severity": "critical",
             "summary": "ssl: strict -> full", "detail": {"kind": "ssl_downgrade",
             "attribution": "external"},
             "state": "new", "mute_reason": None, "fingerprint": "x:y:z"},
        ],
    }


def test_render_html_includes_tabs_and_alert_and_site():
    html = render_html(_snapshot(), timeseries_rows=[])
    assert "<!DOCTYPE html>" in html
    for tab in ("Overview", "Sites", "Trends", "Changelog"):
        assert tab in html
    assert "client-r.com" in html        # the NEW alert shows on Overview
    assert "client-d.example.com" in html              # the site shows in the Sites table
    assert "243/248" in html                # coverage indicator in the header


def test_render_html_has_summary_stat_cards():
    html = render_html(_snapshot(), timeseries_rows=[])
    assert "stat-card" in html              # the KPI cards row
    assert "Total fleet bandwidth" in html
    assert "New alerts" in html


def test_render_html_empty_state_when_no_new_alerts():
    snap = _snapshot()
    snap["alerts"] = []
    html = render_html(snap, timeseries_rows=[])
    assert "All clear" in html


def test_render_html_is_self_contained():
    # no external CSS/JS references — the file must open anywhere
    html = render_html(_snapshot(), timeseries_rows=[])
    assert "<link" not in html
    assert "<script src" not in html
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_render.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/render.py
"""Render stage — latest snapshot + alerts -> a single self-contained dashboard.html.

Four tabs (Overview, Sites, Trends, Changelog). Plain string formatting, an inline
<style> design system, and one inline <script> for tab switching, table sort, and
site search. No template engine, no external assets — the file opens anywhere.
"""
from __future__ import annotations
import argparse
import html as html_mod
import json
import sys
from datetime import datetime, timezone

from .models import SNAPSHOTS_DIR, DASHBOARD_FILE, SEVERITY_ORDER
from .timeseries import read_all

_STALE_HOURS = 36


def _esc(v) -> str:
    return html_mod.escape(str(v))


def _freshness(captured_at: str) -> tuple[str, str]:
    """Returns (label, css_class). css_class is 'fresh' or 'stale'."""
    try:
        when = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return "freshness unknown", "stale"
    age_h = (datetime.now(timezone.utc) - when).total_seconds() / 3600
    if age_h <= _STALE_HOURS:
        return "fresh", "fresh"
    return f"stale - {age_h:.0f}h old", "stale"


def _account_bandwidth(snapshot: dict) -> dict[str, float]:
    acct: dict[str, float] = {}
    for s in snapshot.get("sites", []):
        wpe = s.get("wpe") or {}
        a = wpe.get("account")
        if a and wpe.get("bandwidth_gb_30d") is not None:
            acct[a] = acct.get(a, 0) + wpe["bandwidth_gb_30d"]
    return acct


def _stat_cards(snapshot: dict) -> str:
    alerts = snapshot.get("alerts", [])
    new_count = sum(1 for a in alerts if a["state"] == "new")
    total_bw = sum(_account_bandwidth(snapshot).values())
    cov = snapshot.get("run", {}).get("coverage", {})
    total_sites = snapshot.get("roster_summary", {}).get("total", 0)
    cards = [
        ("Total fleet bandwidth", f"{total_bw:,.0f} GB", "30-day rollup", ""),
        ("Sites monitored", f"{total_sites:,}", "WPE installs + CF zones", ""),
        ("New alerts", str(new_count), "since last run",
         "danger" if new_count else "ok"),
        ("Collection coverage", f"WPE {_esc(cov.get('wpe', '?'))}",
         f"CF {_esc(cov.get('cf_config', '?'))}", ""),
    ]
    out = []
    for label, value, sub, cls in cards:
        out.append(
            f'<div class="stat-card {cls}">'
            f'<div class="stat-label">{_esc(label)}</div>'
            f'<div class="stat-value">{_esc(value)}</div>'
            f'<div class="stat-sub">{_esc(sub)}</div></div>')
    return f'<div class="stat-grid">{"".join(out)}</div>'


def _needs_attention(snapshot: dict) -> str:
    alerts = snapshot.get("alerts", [])
    new_alerts = sorted([a for a in alerts if a["state"] == "new"],
                        key=lambda a: SEVERITY_ORDER.get(a["severity"], 9))
    ongoing = sum(1 for a in alerts if a["state"] == "ongoing")
    resolved = sum(1 for a in alerts if a["state"] == "resolved")
    muted = sum(1 for a in alerts if a["state"] == "muted")

    if new_alerts:
        items = []
        for a in new_alerts:
            items.append(
                f'<li class="alert sev-{_esc(a["severity"])}">'
                f'<span class="sev-pill sev-{_esc(a["severity"])}">{_esc(a["severity"])}</span>'
                f'<span class="alert-site">{_esc(a["site_key"])}</span>'
                f'<span class="alert-rule">{_esc(a["rule"])}</span>'
                f'<span class="alert-summary">{_esc(a["summary"])}</span></li>')
        body = f'<ul class="alert-list">{"".join(items)}</ul>'
    else:
        total = snapshot.get("roster_summary", {}).get("total", 0)
        body = ('<div class="all-clear"><span class="all-clear-mark">&#10003;</span>'
                f'<div><strong>All clear</strong><br>'
                f'<span class="muted">{total} sites checked, last run '
                f'{_esc(snapshot.get("date", "?"))}, nothing new.</span></div></div>')

    badge_cls = "danger" if new_alerts else "ok"
    return f"""
    <section class="panel attention">
      <div class="panel-head">
        <h2>Needs Attention</h2>
        <span class="count-badge {badge_cls}">{len(new_alerts)} NEW</span>
      </div>
      {body}
      <div class="lifecycle-line">
        <span>{ongoing} ongoing</span><span>{resolved} resolved this run</span>
        <span>{muted} muted</span>
      </div>
    </section>"""


def _fleet_rollup(snapshot: dict) -> str:
    acct = _account_bandwidth(snapshot)
    if not acct:
        return ('<section class="panel"><div class="panel-head"><h2>Fleet Rollup</h2></div>'
                '<p class="muted">No WPE bandwidth data in this snapshot.</p></section>')
    peak = max(acct.values()) or 1
    bars = []
    for a, gb in sorted(acct.items(), key=lambda kv: -kv[1]):
        pct = gb / peak * 100
        bars.append(
            f'<div class="bar-row"><span class="bar-label">{_esc(a)}</span>'
            f'<span class="bar-track"><span class="bar-fill" style="width:{pct:.1f}%">'
            f'</span></span><span class="bar-value">{gb:,.0f} GB</span></div>')
    rs = snapshot.get("roster_summary", {})
    return f"""
    <section class="panel">
      <div class="panel-head"><h2>Fleet Rollup &mdash; bandwidth by WPE account</h2></div>
      <div class="bars">{"".join(bars)}</div>
      <p class="muted rollup-foot">{rs.get('wpe+cf', 0)} WPE+CF &middot;
        {rs.get('wpe-only', 0)} WPE-only &middot; {rs.get('cf-only', 0)} CF-only</p>
    </section>"""


def _overview_tab(snapshot: dict) -> str:
    return (_stat_cards(snapshot) + _needs_attention(snapshot)
            + _fleet_rollup(snapshot))


def _sites_tab(snapshot: dict) -> str:
    rows = []
    for s in sorted(snapshot.get("sites", []),
                    key=lambda s: -((s.get("wpe") or {}).get("bandwidth_gb_30d") or 0)):
        wpe = s.get("wpe") or {}
        cf_an = (s.get("cf") or {}).get("analytics") or {}
        ac = s.get("alerts_count", 0)
        badge = (f'<span class="count-badge danger">{ac}</span>' if ac
                 else '<span class="count-badge ok">0</span>')
        rows.append(
            f'<tr><td class="site">{_esc(s["key"])}</td>'
            f'<td>{_esc(wpe.get("account") or "&mdash;")}</td>'
            f'<td class="num">{_esc(wpe.get("bandwidth_gb_30d", "&mdash;"))}</td>'
            f'<td class="num">{_esc(wpe.get("mb_per_visit", "&mdash;"))}</td>'
            f'<td class="num">{_esc(wpe.get("billable_visits_30d", "&mdash;"))}</td>'
            f'<td class="num">{_esc(cf_an.get("cache_hit_rate", "&mdash;"))}</td>'
            f'<td class="num">{_esc(cf_an.get("threats", "&mdash;"))}</td>'
            f'<td class="join">{_esc(s.get("join_state", "&mdash;"))}</td>'
            f'<td class="num">{badge}</td></tr>')
    return f"""
    <section class="panel">
      <div class="panel-head">
        <h2>Sites</h2>
        <input id="site-search" type="search" placeholder="Filter sites..."
               oninput="filterSites()">
      </div>
      <div class="table-wrap">
      <table id="sites-table"><thead><tr>
        <th>Site</th><th>Account</th><th class="num">BW GB</th><th class="num">MB/v</th>
        <th class="num">Visits</th><th class="num">Cache %</th><th class="num">Threats</th>
        <th>Join</th><th class="num">Alerts</th>
      </tr></thead><tbody>{"".join(rows)}</tbody></table>
      </div>
      <p class="muted">{len(rows)} sites &middot; click a column header to sort &middot;
        type to filter</p>
    </section>"""


def _trends_tab(timeseries_rows: list[dict]) -> str:
    by_date: dict[str, float] = {}
    for r in timeseries_rows:
        if r.get("bandwidth_gb") is not None:
            by_date[r["date"]] = by_date.get(r["date"], 0) + r["bandwidth_gb"]
    if not by_date:
        return ('<section class="panel"><div class="panel-head"><h2>Trends</h2></div>'
                '<p class="muted">No history yet &mdash; trends build as snapshots '
                'accumulate. Come back after a few daily runs.</p></section>')
    peak = max(by_date.values()) or 1
    cols = []
    for d, gb in sorted(by_date.items()):
        h = gb / peak * 100
        cols.append(
            f'<div class="chart-col" title="{_esc(d)}: {gb:,.0f} GB">'
            f'<span class="chart-bar" style="height:{h:.1f}%"></span>'
            f'<span class="chart-x">{_esc(d[5:])}</span></div>')
    return f"""
    <section class="panel">
      <div class="panel-head"><h2>Fleet bandwidth over time</h2></div>
      <div class="chart">{"".join(cols)}</div>
      <p class="muted">Total fleet bandwidth per snapshot. Hover a bar for the value.</p>
    </section>"""


def _changelog_tab(snapshot: dict) -> str:
    drift = [a for a in snapshot.get("alerts", []) if a["rule"] == "config_drift"]
    if not drift:
        return ('<section class="panel"><div class="panel-head">'
                '<h2>Config Changelog</h2></div>'
                '<p class="muted">No Cloudflare config changes detected this run.</p>'
                '</section>')
    rows = []
    for a in drift:
        attr = a["detail"].get("attribution", "&mdash;")
        rows.append(
            f'<tr><td>{_esc(snapshot["date"])}</td>'
            f'<td class="site">{_esc(a["site_key"])}</td>'
            f'<td>{_esc(a["summary"])}</td>'
            f'<td><span class="sev-pill sev-{_esc(a["severity"])}">'
            f'{_esc(a["severity"])}</span></td>'
            f'<td><span class="attr-pill attr-{_esc(attr)}">{_esc(attr)}</span></td></tr>')
    return f"""
    <section class="panel">
      <div class="panel-head">
        <h2>Config Changelog &mdash; Cloudflare drift this run</h2>
      </div>
      <div class="table-wrap">
      <table><thead><tr>
        <th>Date</th><th>Site</th><th>Change</th><th>Severity</th><th>By</th>
      </tr></thead><tbody>{"".join(rows)}</tbody></table>
      </div>
    </section>"""


_CSS = """
:root{
  --bg:#f5f6f8;--card:#fff;--border:#e5e7eb;--ink:#111827;--muted:#6b7280;
  --accent:#2563eb;--crit:#dc2626;--crit-bg:#fef2f2;--warn:#d97706;--warn-bg:#fffbeb;
  --info:#2563eb;--info-bg:#eff6ff;--ok:#16a34a;--ok-bg:#f0fdf4;
}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
  background:var(--bg);color:var(--ink);font-size:14px;line-height:1.5}
header{position:sticky;top:0;z-index:10;background:var(--ink);color:#fff;
  padding:12px 24px;display:flex;align-items:center;gap:14px;font-size:13px}
header .logo{font-weight:700;font-size:15px}
header .meta{color:#9ca3af}
header .pill{margin-left:auto;padding:3px 10px;border-radius:999px;font-weight:600;
  font-size:12px}
header .pill.fresh{background:var(--ok-bg);color:var(--ok)}
header .pill.stale{background:var(--crit-bg);color:var(--crit)}
nav{position:sticky;top:45px;z-index:9;background:var(--card);
  border-bottom:1px solid var(--border);padding:0 24px;display:flex;gap:2px}
nav button{padding:12px 18px;border:0;background:0;cursor:pointer;font-size:14px;
  color:var(--muted);border-bottom:2px solid transparent}
nav button:hover{color:var(--ink)}
nav button.active{color:var(--accent);border-bottom-color:var(--accent);font-weight:600}
main{padding:24px;max-width:1180px;margin:0 auto}
.tab{display:none}.tab.active{display:block}
.stat-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:18px}
.stat-card{background:var(--card);border:1px solid var(--border);border-radius:10px;
  padding:16px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.stat-card.danger{border-color:var(--crit);background:var(--crit-bg)}
.stat-card.ok .stat-value{color:var(--ok)}
.stat-label{color:var(--muted);font-size:12px;text-transform:uppercase;
  letter-spacing:.03em}
.stat-value{font-size:26px;font-weight:700;margin:4px 0}
.stat-sub{color:var(--muted);font-size:12px}
.panel{background:var(--card);border:1px solid var(--border);border-radius:10px;
  padding:18px;margin-bottom:18px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.panel-head{display:flex;align-items:center;gap:12px;margin-bottom:12px}
.panel-head h2{font-size:15px;margin:0}
.panel.attention{border-left:4px solid var(--crit)}
.count-badge{padding:2px 9px;border-radius:999px;font-size:12px;font-weight:700}
.count-badge.danger{background:var(--crit-bg);color:var(--crit)}
.count-badge.ok{background:var(--ok-bg);color:var(--ok)}
.alert-list{list-style:none;margin:0;padding:0}
.alert{display:flex;align-items:center;gap:10px;padding:9px 12px;border-radius:8px;
  margin:6px 0}
.alert.sev-critical{background:var(--crit-bg)}
.alert.sev-warning{background:var(--warn-bg)}
.alert.sev-info{background:var(--info-bg)}
.sev-pill{padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;
  text-transform:uppercase;color:#fff}
.sev-pill.sev-critical{background:var(--crit)}
.sev-pill.sev-warning{background:var(--warn)}
.sev-pill.sev-info{background:var(--info)}
.alert-site{font-weight:600}
.alert-rule{color:var(--muted);font-family:ui-monospace,monospace;font-size:12px}
.all-clear{display:flex;align-items:center;gap:14px;padding:14px;background:var(--ok-bg);
  border-radius:8px}
.all-clear-mark{font-size:28px;color:var(--ok);font-weight:700}
.lifecycle-line{display:flex;gap:18px;margin-top:10px;color:var(--muted);font-size:12px}
.muted{color:var(--muted)}
.bars{display:flex;flex-direction:column;gap:8px}
.bar-row{display:flex;align-items:center;gap:10px}
.bar-label{width:120px;font-size:13px}
.bar-track{flex:1;background:#f0f1f3;border-radius:6px;height:18px;overflow:hidden}
.bar-fill{display:block;height:100%;background:linear-gradient(90deg,#3b82f6,#2563eb)}
.bar-value{width:80px;text-align:right;font-family:ui-monospace,monospace;font-size:13px}
.rollup-foot{margin:12px 0 0}
.table-wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--border)}
th{background:#fafbfc;cursor:pointer;user-select:none;white-space:nowrap;font-size:12px;
  text-transform:uppercase;letter-spacing:.02em;color:var(--muted)}
th:hover{color:var(--ink)}
td.num,th.num{text-align:right;font-family:ui-monospace,monospace}
td.site{font-weight:600}
td.join{color:var(--muted);font-size:12px}
tbody tr:nth-child(even){background:#fafbfc}
tbody tr:hover{background:var(--info-bg)}
#site-search{margin-left:auto;padding:6px 10px;border:1px solid var(--border);
  border-radius:7px;font-size:13px;width:220px}
.chart{display:flex;align-items:flex-end;gap:4px;height:200px;padding:10px 0;
  border-bottom:1px solid var(--border)}
.chart-col{flex:1;display:flex;flex-direction:column;align-items:center;
  justify-content:flex-end;height:100%}
.chart-bar{width:100%;background:linear-gradient(180deg,#3b82f6,#2563eb);
  border-radius:3px 3px 0 0;min-height:2px}
.chart-col:hover .chart-bar{background:#1d4ed8}
.chart-x{font-size:10px;color:var(--muted);margin-top:4px;white-space:nowrap}
.attr-pill{padding:2px 8px;border-radius:999px;font-size:11px;font-weight:600}
.attr-us{background:var(--info-bg);color:var(--info)}
.attr-external{background:var(--crit-bg);color:var(--crit)}
@media(max-width:760px){.stat-grid{grid-template-columns:repeat(2,1fr)}}
"""

_JS = """
function showTab(i,btn){
  document.querySelectorAll('.tab').forEach(function(t,j){
    t.classList.toggle('active',i===j);});
  document.querySelectorAll('nav button').forEach(function(b){
    b.classList.remove('active');});
  btn.classList.add('active');
}
function filterSites(){
  var q=document.getElementById('site-search').value.toLowerCase();
  document.querySelectorAll('#sites-table tbody tr').forEach(function(r){
    r.style.display=r.textContent.toLowerCase().indexOf(q)>-1?'':'none';
  });
}
document.querySelectorAll('#sites-table th').forEach(function(th,idx){
  th.addEventListener('click',function(){
    var tb=th.closest('table').querySelector('tbody');
    var rows=[].slice.call(tb.rows).filter(function(r){
      return r.style.display!=='none';});
    var num=function(v){
      var n=parseFloat(v.replace(/[^0-9.\\-]/g,''));return isNaN(n)?null:n;};
    var asc=th.dataset.asc==='1';th.dataset.asc=asc?'0':'1';
    rows.sort(function(a,b){
      var x=a.cells[idx].textContent.trim(),y=b.cells[idx].textContent.trim();
      var nx=num(x),ny=num(y);
      var c=(nx!==null&&ny!==null)?nx-ny:x.localeCompare(y);
      return asc?c:-c;
    });
    rows.forEach(function(r){tb.appendChild(r);});
  });
});
"""


def render_html(snapshot: dict, timeseries_rows: list[dict]) -> str:
    """Build the full dashboard HTML string."""
    fresh_label, fresh_class = _freshness(snapshot.get("captured_at", ""))
    cov = snapshot.get("run", {}).get("coverage", {})
    dur = snapshot.get("run", {}).get("duration_s", 0)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fleet Monitoring &mdash; {_esc(snapshot.get("date", "?"))}</title>
<style>{_CSS}</style></head><body>
<header>
  <span class="logo">Fleet Monitoring</span>
  <span class="meta">last run {_esc(snapshot.get("date", "?"))} &middot; {_esc(dur)}s
    &middot; coverage WPE {_esc(cov.get("wpe", "?"))}
    &middot; CF {_esc(cov.get("cf_config", "?"))}</span>
  <span class="pill {fresh_class}">{_esc(fresh_label)}</span>
</header>
<nav>
  <button class="active" onclick="showTab(0,this)">Overview</button>
  <button onclick="showTab(1,this)">Sites</button>
  <button onclick="showTab(2,this)">Trends</button>
  <button onclick="showTab(3,this)">Changelog</button>
</nav>
<main>
  <div class="tab active">{_overview_tab(snapshot)}</div>
  <div class="tab">{_sites_tab(snapshot)}</div>
  <div class="tab">{_trends_tab(timeseries_rows)}</div>
  <div class="tab">{_changelog_tab(snapshot)}</div>
</main>
<script>{_JS}</script>
</body></html>"""


def render() -> str:
    """Load the latest analyzed snapshot + timeseries, write dashboard.html. Returns its path."""
    snaps = sorted(SNAPSHOTS_DIR.glob("*.json"))
    if not snaps:
        raise SystemExit("No snapshots found. Run collect + analyze first.")
    snapshot = json.loads(snaps[-1].read_text(encoding="utf-8"))
    html = render_html(snapshot, read_all())
    DASHBOARD_FILE.write_text(html, encoding="utf-8")
    print(f"Dashboard written: {DASHBOARD_FILE}")
    return str(DASHBOARD_FILE)


def main():
    argparse.ArgumentParser(description="Fleet monitoring — render stage").parse_args()
    try:
        render()
    except Exception as e:
        print(f"RENDER FAILED: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_render.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/fleet_monitoring/render.py tests/fleet_monitoring/test_render.py
git commit -m "feat(fleet-monitoring): render stage — tabbed dashboard.html"
```

---

## Phase 4 — Orchestration & scheduling

### Task 19: Orchestrator + timeseries wiring + run log (`run.py`)

**Files:**
- Create: `projects/fleet_monitoring/run.py`
- Test: `tests/fleet_monitoring/test_run.py`

`run.py` chains the three stages, appends the timeseries rollup after analyze, writes a `run-log.jsonl` line, and prints the one-line headline. It accepts `--collect`, `--analyze`, `--render` (any subset; default = all three).

- [ ] **Step 1: Write the failing test**

```python
# tests/fleet_monitoring/test_run.py
from projects.fleet_monitoring.run import headline, run_log_entry


def test_headline_summarizes_new_alerts():
    snapshot = {"date": "2026-05-16", "roster_summary": {"total": 247}}
    alerts = [
        {"state": "new", "severity": "critical", "site_key": "client-r.com",
         "rule": "config_drift", "summary": "ssl downgraded"},
        {"state": "new", "severity": "warning", "site_key": "x.com",
         "rule": "bot_ratio", "summary": "bots"},
        {"state": "ongoing", "severity": "warning", "site_key": "y.com",
         "rule": "bot_ratio", "summary": "bots"},
    ]
    line = headline(snapshot, alerts)
    assert "247 sites" in line
    assert "2 NEW" in line
    assert "client-r.com" in line          # the critical is named


def test_headline_all_clear():
    line = headline({"date": "2026-05-16", "roster_summary": {"total": 247}}, [])
    assert "0 NEW" in line or "all clear" in line.lower()


def test_run_log_entry_has_required_fields():
    entry = run_log_entry("2026-05-16", duration_s=840, coverage={"wpe": "243/248"},
                          alert_counts={"new": 2, "ongoing": 5})
    assert entry["date"] == "2026-05-16"
    assert entry["duration_s"] == 840
    assert entry["alert_counts"]["new"] == 2
    assert "logged_at" in entry
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/fleet_monitoring/test_run.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# projects/fleet_monitoring/run.py
"""Orchestrator — chain collect → analyze → render, append timeseries, log the run.

Usage:
    python projects/fleet_monitoring/run.py                 # all three stages
    python projects/fleet_monitoring/run.py --collect       # one or more stages
    python projects/fleet_monitoring/run.py --analyze --render
    python projects/fleet_monitoring/run.py --no-probes     # collect without probes
"""
from __future__ import annotations
import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone

from .models import RUN_LOG_FILE
from . import collect as collect_mod
from . import analyze as analyze_mod
from . import render as render_mod
from .timeseries import rollup_rows, append_rollup


def headline(snapshot: dict, alerts: list[dict]) -> str:
    """One-line terminal summary printed after a run."""
    total = snapshot.get("roster_summary", {}).get("total", "?")
    new = [a for a in alerts if a.get("state") == "new"]
    crits = [a for a in new if a.get("severity") == "critical"]
    base = f"Fleet monitor: {total} sites · {len(new)} NEW"
    if crits:
        c = crits[0]
        more = f" +{len(crits)-1} more" if len(crits) > 1 else ""
        return f"{base} ({len(crits)} critical: {c['site_key']} {c['rule']}{more})"
    if not new:
        return f"{base} — all clear"
    return base


def run_log_entry(date_str: str, duration_s: int, coverage: dict,
                  alert_counts: dict) -> dict:
    return {
        "logged_at": datetime.now(timezone.utc).isoformat(),
        "date": date_str,
        "duration_s": duration_s,
        "coverage": coverage,
        "alert_counts": alert_counts,
    }


def _append_run_log(entry: dict) -> None:
    RUN_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with RUN_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def main():
    p = argparse.ArgumentParser(description="Fleet monitoring orchestrator")
    p.add_argument("--collect", action="store_true")
    p.add_argument("--analyze", action="store_true")
    p.add_argument("--render", action="store_true")
    p.add_argument("--no-probes", action="store_true", help="collect without bot probes")
    args = p.parse_args()
    do_all = not (args.collect or args.analyze or args.render)

    try:
        if do_all or args.collect:
            asyncio.run(collect_mod.collect(run_probes=not args.no_probes))

        alerts: list[dict] = []
        snapshot: dict = {}
        if do_all or args.analyze:
            snapshot, alert_objs = analyze_mod.analyze()
            alerts = [a.to_dict() for a in alert_objs]
            # timeseries rollup append (after analyze so alerts_count is populated)
            append_rollup(rollup_rows(snapshot))
            # run log
            counts = {"new": sum(1 for a in alerts if a["state"] == "new"),
                      "ongoing": sum(1 for a in alerts if a["state"] == "ongoing"),
                      "resolved": sum(1 for a in alerts if a["state"] == "resolved"),
                      "muted": sum(1 for a in alerts if a["state"] == "muted")}
            _append_run_log(run_log_entry(
                snapshot["date"], snapshot.get("run", {}).get("duration_s", 0),
                snapshot.get("run", {}).get("coverage", {}), counts))

        if do_all or args.render:
            render_mod.render()

        if snapshot:
            print(headline(snapshot, alerts))
    except Exception as e:
        print(f"RUN FAILED: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_run.py -v`
Expected: PASS

- [ ] **Step 5: Run the full test suite**

Run: `python -m pytest tests/fleet_monitoring/ -v`
Expected: PASS — every test from Tasks 2–19

- [ ] **Step 6: Commit**

```bash
git add projects/fleet_monitoring/run.py tests/fleet_monitoring/test_run.py
git commit -m "feat(fleet-monitoring): orchestrator — chain stages, timeseries, run log, headline"
```

---

### Task 20: End-to-end fixture integration test

**Files:**
- Create: `tests/fleet_monitoring/fixtures/snapshot-before.json`
- Create: `tests/fleet_monitoring/fixtures/snapshot-after.json`
- Test: `tests/fleet_monitoring/test_integration.py`

Proves `analyze` + `render` work end-to-end on realistic data without any network calls.

- [ ] **Step 1: Create the fixture snapshots**

Create `tests/fleet_monitoring/fixtures/snapshot-before.json` — 8 daily snapshots' worth is needed for a baseline, so this fixture is a single early snapshot used as one history entry. Contents:

```json
{
  "schema_version": 1,
  "date": "2026-05-08",
  "captured_at": "2026-05-08T06:00:00+00:00",
  "run": {"duration_s": 800, "coverage": {"wpe": "2/2", "cf_config": "2/2"}},
  "roster_summary": {"total": 2, "wpe+cf": 2, "wpe-only": 0, "cf-only": 0},
  "sites": [
    {"key": "calm.com", "apex": "calm.com", "join_state": "wpe+cf",
     "wpe": {"install": "calmprd", "account": "a1", "bandwidth_gb_30d": 40.0,
             "origin_gb_30d": 4.0, "cdn_gb_30d": 36.0, "billable_visits_30d": 3000,
             "total_visits_30d": 9000, "storage_gb": 2.0, "mb_per_visit": 13.3},
     "cf": {"zone_id": "z1", "config": {"settings": {"ssl": "strict", "min_tls_version": "1.2"},
            "bot": {"ai_bots_protection": "block"}, "waf_rules": [], "cache_rules": [],
            "dns_proxy_apex": null, "dns_proxy_www": true}, "analytics": {"requests_30d": 100000,
            "threats": 50, "cache_hit_rate": 70.0}},
     "probe": null, "overlay": null},
    {"key": "spiker.com", "apex": "spiker.com", "join_state": "wpe+cf",
     "wpe": {"install": "spikerprd", "account": "a1", "bandwidth_gb_30d": 45.0,
             "origin_gb_30d": 5.0, "cdn_gb_30d": 40.0, "billable_visits_30d": 2000,
             "total_visits_30d": 8000, "storage_gb": 2.0, "mb_per_visit": 22.5},
     "cf": {"zone_id": "z2", "config": {"settings": {"ssl": "strict", "min_tls_version": "1.2"},
            "bot": {"ai_bots_protection": "block"}, "waf_rules": [], "cache_rules": [],
            "dns_proxy_apex": null, "dns_proxy_www": true}, "analytics": {"requests_30d": 90000,
            "threats": 40, "cache_hit_rate": 72.0}},
     "probe": null, "overlay": null}
  ]
}
```

Create `tests/fleet_monitoring/fixtures/snapshot-after.json` — the current run. `spiker.com` has a bandwidth spike and an SSL downgrade:

```json
{
  "schema_version": 1,
  "date": "2026-05-16",
  "captured_at": "2026-05-16T06:00:00+00:00",
  "run": {"duration_s": 840, "coverage": {"wpe": "2/2", "cf_config": "2/2"}},
  "roster_summary": {"total": 2, "wpe+cf": 2, "wpe-only": 0, "cf-only": 0},
  "sites": [
    {"key": "calm.com", "apex": "calm.com", "join_state": "wpe+cf",
     "wpe": {"install": "calmprd", "account": "a1", "bandwidth_gb_30d": 41.0,
             "origin_gb_30d": 4.0, "cdn_gb_30d": 37.0, "billable_visits_30d": 3100,
             "total_visits_30d": 9200, "storage_gb": 2.0, "mb_per_visit": 13.2},
     "cf": {"zone_id": "z1", "config": {"settings": {"ssl": "strict", "min_tls_version": "1.2"},
            "bot": {"ai_bots_protection": "block"}, "waf_rules": [], "cache_rules": [],
            "dns_proxy_apex": null, "dns_proxy_www": true}, "analytics": {"requests_30d": 102000,
            "threats": 55, "cache_hit_rate": 71.0}},
     "probe": null, "overlay": null},
    {"key": "spiker.com", "apex": "spiker.com", "join_state": "wpe+cf",
     "wpe": {"install": "spikerprd", "account": "a1", "bandwidth_gb_30d": 120.0,
             "origin_gb_30d": 8.0, "cdn_gb_30d": 112.0, "billable_visits_30d": 2100,
             "total_visits_30d": 8200, "storage_gb": 2.0, "mb_per_visit": 57.1},
     "cf": {"zone_id": "z2", "config": {"settings": {"ssl": "full", "min_tls_version": "1.2"},
            "bot": {"ai_bots_protection": "block"}, "waf_rules": [], "cache_rules": [],
            "dns_proxy_apex": null, "dns_proxy_www": true}, "analytics": {"requests_30d": 250000,
            "threats": 400, "cache_hit_rate": 40.0}},
     "probe": null, "overlay": null}
  ]
}
```

- [ ] **Step 2: Write the failing test**

```python
# tests/fleet_monitoring/test_integration.py
import json
from pathlib import Path
from projects.fleet_monitoring.analyze import analyze_snapshot
from projects.fleet_monitoring.render import render_html

FIX = Path(__file__).parent / "fixtures"


def test_analyze_then_render_end_to_end():
    before = json.loads((FIX / "snapshot-before.json").read_text())
    after = json.loads((FIX / "snapshot-after.json").read_text())
    # 7 copies of `before` gives spiker.com a baseline of 45 → 120 is a clear spike
    history = [before] * 7

    enriched, alerts = analyze_snapshot(after, history, previous_alerts=[], mute_entries=[])

    rules_fired = {a.rule for a in alerts}
    assert "bandwidth_spike" in rules_fired      # spiker.com 120 vs ~45 baseline
    assert "config_drift" in rules_fired         # spiker.com ssl strict→full
    assert "mb_per_visit_high" in rules_fired    # spiker.com 57 MB/visit
    # calm.com is steady — it should not spike
    assert not any(a.site_key == "calm.com" and a.rule == "bandwidth_spike" for a in alerts)

    html = render_html(enriched, timeseries_rows=[])
    assert "<!DOCTYPE html>" in html
    assert "spiker.com" in html
```

- [ ] **Step 3: Run test to verify it fails, then passes**

Run: `python -m pytest tests/fleet_monitoring/test_integration.py -v`
Expected: PASS immediately (all implementation already exists from Tasks 2–18) — if it FAILS, the failure points to a real bug in an earlier task; fix that task's module, do not patch the test.

- [ ] **Step 4: Commit**

```bash
git add tests/fleet_monitoring/fixtures/ tests/fleet_monitoring/test_integration.py
git commit -m "test(fleet-monitoring): end-to-end analyze+render fixture integration"
```

---

### Task 21: Operator docs + scheduling setup

**Files:**
- Modify: `projects/fleet_monitoring/README.md`
- Modify: `docs/build-log.md`

- [ ] **Step 1: Replace the README with operator documentation**

Replace the full contents of `projects/fleet_monitoring/README.md` with:

```markdown
# Fleet Monitoring Dashboard

Fleet-wide monitoring — bandwidth trends, Cloudflare config-drift detection, and
bot-attack alerting across all WP installs and CF zones. Produces a local tabbed
`dashboard.html`.

**Spec:** `docs/superpowers/specs/2026-05-15-fleet-monitoring-dashboard-design.md`
**Plan:** `docs/superpowers/plans/2026-05-15-fleet-monitoring-dashboard.md`

## Running it

From the repo root (`d:\wp-fleet-toolkit`):

    python projects/fleet_monitoring/run.py                # collect + analyze + render
    python projects/fleet_monitoring/run.py --no-probes    # faster — skip bot probes
    python projects/fleet_monitoring/run.py --render        # just rebuild dashboard.html

Then open `projects/fleet_monitoring/dashboard.html` in a browser.

A full run takes ~10–20 minutes (the WP installs installs + 268 CF zones). Requires
`WPE_API_USER`, `WPE_API_PASSWORD`, and `CF_API_TOKEN` in `.env`.

## Pipeline

| Stage | Module | Output |
|-------|--------|--------|
| collect | `collect.py` | `data/snapshots/YYYY-MM-DD.json` + `data/roster.json` |
| analyze | `analyze.py` | alerts written into the snapshot + `data/alerts-latest.json` |
| render  | `render.py`  | `dashboard.html` |
| orchestrate | `run.py` | chains all three, appends `data/timeseries.jsonl`, writes `data/run-log.jsonl` |

## Files you hand-edit

- `config/alerts-mute.yml` — mute known/accepted alerts (permanent or with an expiry date)

## Data files

- `data/snapshots/*.json` — raw dated snapshots (committed — audit trail)
- `data/timeseries.jsonl` — compact per-site daily rollup, chart source (committed)
- `data/roster.json`, `data/alerts-latest.json`, `data/run-log.jsonl` — run state (gitignored)
- `dashboard.html` — generated (gitignored)

## Daily scheduled run (Windows Task Scheduler)

Create a daily task that fires at 06:00:

    schtasks /create /tn "FleetMonitoring" /tr "python d:\wp-fleet-toolkit\projects\fleet_monitoring\run.py" /sc daily /st 06:00 /rl LIMITED

The run appends to `data/run-log.jsonl` — check that file to confirm the task fired.
On-demand runs use the same command. If a whole API source is unreachable the run
aborts cleanly and the previous `dashboard.html` is left in place with a staleness banner.
```

- [ ] **Step 2: Add a build-log entry**

Prepend a dated entry to the top of `docs/build-log.md` (newest first — match the existing format of that file):

```markdown
## 2026-05-15 — Fleet Monitoring Dashboard

Built `projects/fleet_monitoring/` — fleet-wide monitoring pipeline (collect →
analyze → render) producing a local tabbed `dashboard.html`. Covers all WPE
installs + CF zones. Per-site rolling baselines (14-snapshot trailing median),
9-rule alert registry with new/ongoing/resolved/muted lifecycle, CF config-drift
detection with us/external attribution, timeseries rollup for fast history.
Scheduled daily 06:00 via Windows Task Scheduler; on-demand via `run.py`.
Spec + plan under `docs/superpowers/`.
```

- [ ] **Step 3: Verify the suite still passes**

Run: `python -m pytest tests/fleet_monitoring/ -v`
Expected: PASS — full suite

- [ ] **Step 4: Commit**

```bash
git add projects/fleet_monitoring/README.md docs/build-log.md
git commit -m "docs(fleet-monitoring): operator README + scheduling + build-log entry"
```

---

### Task 22: QA pass — full suite + pipeline smoke + render a real dashboard

**Files:**
- Create: `tests/fleet_monitoring/test_smoke.py`

Final QA gate. Proves the whole pipeline holds together end-to-end and that
`render` produces a real, openable, non-trivial dashboard file — using the Task 20
fixtures, no live API calls. The implementer must also render a real dashboard
from the fixture and report its path so the controller can open and eyeball it.

- [ ] **Step 1: Write the smoke test**

```python
# tests/fleet_monitoring/test_smoke.py
import json
from pathlib import Path
from projects.fleet_monitoring.analyze import analyze_snapshot
from projects.fleet_monitoring.render import render_html

FIX = Path(__file__).parent / "fixtures"


def test_full_pipeline_smoke_produces_openable_dashboard(tmp_path):
    before = json.loads((FIX / "snapshot-before.json").read_text())
    after = json.loads((FIX / "snapshot-after.json").read_text())
    enriched, alerts = analyze_snapshot(after, [before] * 7,
                                        previous_alerts=[], mute_entries=[])
    html = render_html(enriched, timeseries_rows=[
        {"date": "2026-05-08", "key": "calm.com", "bandwidth_gb": 40.0},
        {"date": "2026-05-16", "key": "calm.com", "bandwidth_gb": 41.0},
    ])
    out = tmp_path / "dashboard.html"
    out.write_text(html, encoding="utf-8")
    assert out.exists()
    assert out.stat().st_size > 2000                  # real content, not a stub
    text = out.read_text(encoding="utf-8")
    for marker in ("Needs Attention", "Fleet Rollup", "stat-card", "spiker.com"):
        assert marker in text
    assert "bandwidth over time" in text               # trends rendered from rows
    # the analyze pipeline produced alerts and they reached the dashboard
    assert enriched["sites"]                            # snapshot survived analyze
    assert any(a.rule == "bandwidth_spike" for a in alerts)
```

- [ ] **Step 2: Run test to verify it passes**

Run: `python -m pytest tests/fleet_monitoring/test_smoke.py -v`
Expected: PASS (all implementation exists from Tasks 2–21) — if it FAILS, the
failure points to a real integration bug; fix the offending module, not the test.

- [ ] **Step 3: Run the full suite**

Run: `python -m pytest tests/fleet_monitoring/ -v`
Expected: PASS — every test from Tasks 2–22, zero failures.

- [ ] **Step 4: Render a real dashboard from the fixture for visual inspection**

Run this one-liner from the repo root:

```bash
python -c "import json; from pathlib import Path; from projects.fleet_monitoring.analyze import analyze_snapshot; from projects.fleet_monitoring.render import render_html; from projects.fleet_monitoring.models import DASHBOARD_FILE; FIX=Path('tests/fleet_monitoring/fixtures'); before=json.loads((FIX/'snapshot-before.json').read_text()); after=json.loads((FIX/'snapshot-after.json').read_text()); enriched,_=analyze_snapshot(after,[before]*7,previous_alerts=[],mute_entries=[]); rows=[{'date':'2026-05-08','key':'calm.com','bandwidth_gb':40.0},{'date':'2026-05-12','key':'calm.com','bandwidth_gb':42.0},{'date':'2026-05-16','key':'calm.com','bandwidth_gb':41.0}]; DASHBOARD_FILE.write_text(render_html(enriched,rows),encoding='utf-8'); print('Dashboard written:', DASHBOARD_FILE)"
```

Expected: prints `Dashboard written: ...projects\fleet_monitoring\dashboard.html`.
Report that path back so the controller can open and visually QA it.

- [ ] **Step 5: Commit**

```bash
git add tests/fleet_monitoring/test_smoke.py
git commit -m "test(fleet-monitoring): QA pass — full-pipeline smoke + openable dashboard"
```

---

## Self-Review

**1. Spec coverage:**

| Spec section | Implemented by |
|---|---|
| §3 three-stage pipeline | Tasks 11 (collect), 17 (analyze), 18 (render), 19 (run.py) |
| §3 file layout | Task 1 scaffold; modules created across Tasks 2–19 |
| §4.1 roster discovery + join_state | Task 7 |
| §4.2 fixed-sites.yml overlay | Task 8 |
| §4.3 snapshot schema + schema_version | Task 2 (`SCHEMA_VERSION`), Task 11 (`assemble_snapshot`) |
| §4.4 config digest | Task 5 |
| §4.5 timeseries rollup | Task 10, wired in Task 19 |
| §4.6 alerts-latest.json + alerts-mute.yml | Tasks 3 (mute), 16 (alerts-latest) |
| §5 collect — WPE/CF/analytics + probe sampling | Tasks 4, 6, 9, 11 |
| §6.1 rolling baselines | Task 12 |
| §6.2 alert rule registry (9 rules) | Tasks 13, 14, 15 |
| §6.3 alert lifecycle | Task 16 |
| §7 longevity — schema_version, coverage, roster churn, retention | Task 2, Task 11 (coverage), Task 7 (`roster_diff`) |
| §8 tabbed dashboard (polished, user-friendly) | Task 18 — inline design system, KPI stat cards, sticky header/nav, sortable+filterable Sites table, CSS bar-chart Trends, friendly empty states |
| §9 scheduling + degrade-never-die | Task 21 (scheduling); per-site isolation in Tasks 6 + 11; stage abort in Tasks 11/17/18 `main()` |
| §10 testing | Every task is TDD; Task 20 is the end-to-end fixture integration test; Task 22 is the final QA gate (full-pipeline smoke + openable dashboard + full-suite green) |

**Gap noted and resolved:** the spec §7 "roster churn — added/removed sites cross-referenced to Monday.com" is only partially covered — `roster_diff` (Task 7) computes added/removed, but the Monday.com cross-reference and surfacing churn *in the dashboard* is **not** in this plan. This is deferred: it depends on the Monday cache (`scripts/build_monday_cache.py`) and is a dashboard-display enhancement, not core pipeline. Added as a follow-up note below rather than a task, to keep this plan shippable.

**2. Placeholder scan:** No "TBD"/"handle edge cases"/"similar to Task N". Every code step has complete code. Every command has expected output.

**3. Type consistency:** `Alert` dataclass fields and `to_dict`/`from_dict` consistent across Tasks 2, 16, 17, 19. Rule signature `evaluate(site, history)` consistent across Tasks 13–15; `config_drift.evaluate` takes the extra `rule_changes=` kwarg, and Task 17's `analyze_snapshot` special-cases it explicitly. `assemble_snapshot` output keys (`wpe`, `cf`, `probe`, `overlay`, `alerts_count`) match what Tasks 12–18 read. `cf.config` digest shape from Task 5 (`build_digest`) matches what Task 14 `config_drift` and Task 18 render consume.

## Follow-ups (not in this plan)

- **Roster churn in the dashboard** — surface `roster_diff` added/removed sites in the Overview tab, cross-referenced to the Monday.com cache ("cancelled per Monday" vs "vanished — investigate"). Depends on `scripts/build_monday_cache.py`.
- **Yearly snapshot archival** — zip snapshots older than 365 days (spec §7 retention). Not needed until there's a year of data.
- **`fleet run` skill wrapper** — if `fleet run fleet-monitor` is wanted later, add a thin wrapper under `skills/`.

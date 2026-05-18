# Infrastructure Performance Report — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a fleet-wide infrastructure performance report that collects WPE server health + CF O2O compliance data, saves snapshots for month-over-month trending, and outputs HTML + PDF.

**Architecture:** Three new files — `snapshot.py` (save/load/compare JSON snapshots), `infra_report.py` (orchestration skill that pulls from existing CF and WPE skills), and `infra.html` (Jinja2 template). Uses existing `ReportRenderer`, `BaseSkill`, API clients, and template components.

**Tech Stack:** Python 3.12, asyncio, Jinja2, weasyprint (PDF), pytest

**Spec:** `docs/superpowers/specs/2026-04-02-infra-performance-report-design.md`

---

### Task 1: Snapshot Manager — Tests

**Files:**
- Create: `tests/test_skills/test_reporting_snapshot.py`

- [ ] **Step 1: Write tests for SnapshotManager**

```python
# tests/test_skills/test_reporting_snapshot.py
import json
import pytest
from pathlib import Path
from skills.reporting.snapshot import SnapshotManager


@pytest.fixture
def snap_dir(tmp_path):
    d = tmp_path / "snapshots"
    d.mkdir()
    return d


@pytest.fixture
def sample_snapshot():
    return {
        "date": "2026-04-02",
        "wpe": {
            "totals": {
                "total_installs": 509,
                "avg_req_per_visit": 28,
                "total_php_fatals": 34,
                "warning_sites": 8,
                "critical_sites": 2,
            },
            "by_account": {},
        },
        "cloudflare": {
            "total_zones": 273,
            "o2o_compliant": 93,
            "o2o_non_compliant": 177,
            "not_on_cf": 3,
            "compliance_pct": 34.4,
            "performance": {
                "avg_cache_hit_rate": 82.5,
                "total_requests_24h": 1250000,
                "total_threats_blocked": 4500,
                "threat_pct": 0.36,
            },
            "by_account": {},
            "top_issues": [],
        },
    }


class TestSnapshotSave:
    def test_save_creates_json_file(self, snap_dir, sample_snapshot):
        mgr = SnapshotManager(snap_dir)
        path = mgr.save(sample_snapshot)
        assert path.exists()
        assert path.name == "2026-04-02.json"
        data = json.loads(path.read_text())
        assert data["date"] == "2026-04-02"

    def test_save_overwrites_same_day(self, snap_dir, sample_snapshot):
        mgr = SnapshotManager(snap_dir)
        mgr.save(sample_snapshot)
        sample_snapshot["wpe"]["totals"]["total_installs"] = 510
        path = mgr.save(sample_snapshot)
        data = json.loads(path.read_text())
        assert data["wpe"]["totals"]["total_installs"] == 510

    def test_save_creates_directory_if_missing(self, tmp_path, sample_snapshot):
        snap_dir = tmp_path / "new" / "snapshots"
        mgr = SnapshotManager(snap_dir)
        path = mgr.save(sample_snapshot)
        assert path.exists()


class TestSnapshotLoadPrevious:
    def test_no_previous_returns_none(self, snap_dir):
        mgr = SnapshotManager(snap_dir)
        assert mgr.load_previous("2026-04-02") is None

    def test_finds_most_recent_before_date(self, snap_dir):
        # Create two snapshots
        for date, val in [("2026-03-01", 500), ("2026-03-15", 505)]:
            data = {"date": date, "wpe": {"totals": {"total_installs": val}}, "cloudflare": {}}
            (snap_dir / f"{date}.json").write_text(json.dumps(data))

        mgr = SnapshotManager(snap_dir)
        prev = mgr.load_previous("2026-04-02")
        assert prev is not None
        assert prev["date"] == "2026-03-15"

    def test_excludes_same_day(self, snap_dir):
        data = {"date": "2026-04-02", "wpe": {}, "cloudflare": {}}
        (snap_dir / "2026-04-02.json").write_text(json.dumps(data))
        mgr = SnapshotManager(snap_dir)
        assert mgr.load_previous("2026-04-02") is None


class TestComputeDeltas:
    def test_computes_numeric_deltas(self, snap_dir):
        mgr = SnapshotManager(snap_dir)
        current = {
            "wpe": {"totals": {"total_installs": 512, "total_php_fatals": 30, "critical_sites": 1}},
            "cloudflare": {"o2o_compliant": 100, "compliance_pct": 36.6, "performance": {"avg_cache_hit_rate": 85.0}},
        }
        previous = {
            "wpe": {"totals": {"total_installs": 509, "total_php_fatals": 34, "critical_sites": 2}},
            "cloudflare": {"o2o_compliant": 93, "compliance_pct": 34.4, "performance": {"avg_cache_hit_rate": 82.5}},
        }
        deltas = mgr.compute_deltas(current, previous)

        assert deltas["wpe"]["totals"]["total_installs"]["value"] == 3
        assert deltas["wpe"]["totals"]["total_installs"]["direction"] == "up"
        assert deltas["wpe"]["totals"]["total_php_fatals"]["value"] == -4
        assert deltas["wpe"]["totals"]["total_php_fatals"]["direction"] == "down"
        assert deltas["cloudflare"]["o2o_compliant"]["value"] == 7
        assert deltas["cloudflare"]["performance"]["avg_cache_hit_rate"]["value"] == pytest.approx(2.5)

    def test_returns_empty_when_no_previous(self, snap_dir):
        mgr = SnapshotManager(snap_dir)
        deltas = mgr.compute_deltas({"wpe": {}, "cloudflare": {}}, None)
        assert deltas == {}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_reporting_snapshot.py -v`
Expected: ImportError — `skills.reporting.snapshot` does not exist yet.

---

### Task 2: Snapshot Manager — Implementation

**Files:**
- Create: `skills/reporting/snapshot.py`

- [ ] **Step 1: Implement SnapshotManager**

```python
# skills/reporting/snapshot.py
"""Save, load, and compare infrastructure performance snapshots."""

import json
from pathlib import Path

_DEFAULT_DIR = Path("data/snapshots")


class SnapshotManager:
    """Manages dated JSON snapshots for month-over-month comparison."""

    def __init__(self, snapshot_dir: str | Path = _DEFAULT_DIR) -> None:
        self.snapshot_dir = Path(snapshot_dir)

    def save(self, data: dict) -> Path:
        """Save snapshot as YYYY-MM-DD.json. Overwrites if same day."""
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        date_str = data["date"]
        path = self.snapshot_dir / f"{date_str}.json"
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return path

    def load_previous(self, before_date: str) -> dict | None:
        """Find and load most recent snapshot before given date. Returns None if none found."""
        if not self.snapshot_dir.exists():
            return None

        candidates = sorted(
            [f for f in self.snapshot_dir.glob("*.json") if f.stem < before_date],
            reverse=True,
        )
        if not candidates:
            return None
        return json.loads(candidates[0].read_text(encoding="utf-8"))

    def compute_deltas(self, current: dict, previous: dict | None) -> dict:
        """Compare two snapshots. Returns nested dict with direction/value for each metric."""
        if not previous:
            return {}
        return {
            "wpe": self._diff_section(
                current.get("wpe", {}), previous.get("wpe", {})
            ),
            "cloudflare": self._diff_section(
                current.get("cloudflare", {}), previous.get("cloudflare", {})
            ),
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _diff_section(self, cur: dict, prev: dict) -> dict:
        """Recursively diff two dicts, producing {value, direction} for numeric leaves."""
        result = {}
        for key in cur:
            if key not in prev:
                continue
            cv, pv = cur[key], prev[key]
            if isinstance(cv, dict) and isinstance(pv, dict):
                sub = self._diff_section(cv, pv)
                if sub:
                    result[key] = sub
            elif isinstance(cv, (int, float)) and isinstance(pv, (int, float)):
                diff = cv - pv
                result[key] = {
                    "value": diff,
                    "direction": "up" if diff > 0 else "down" if diff < 0 else "flat",
                }
        return result
```

- [ ] **Step 2: Run tests to verify they pass**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_reporting_snapshot.py -v`
Expected: All 7 tests PASS.

- [ ] **Step 3: Commit**

```bash
cd d:/wp-fleet-toolkit
git add skills/reporting/snapshot.py tests/test_skills/test_reporting_snapshot.py
git commit -m "feat: add SnapshotManager for infra report trending"
```

---

### Task 3: Jinja2 Template — infra.html

**Files:**
- Create: `skills/reporting/templates/infra.html`

- [ ] **Step 1: Create the infra report template**

```jinja2
{# skills/reporting/templates/infra.html #}
{% extends "base.html" %}
{% from "components/kpi_card.html" import kpi_card %}
{% from "components/badge.html" import badge %}
{% from "components/action_item.html" import action_item %}

{% block title %}Infrastructure Performance Report{% endblock %}
{% block report_title %}Infrastructure Performance Report{% endblock %}
{% block subtitle %}{{ period }}{% endblock %}

{% block extra_css %}
<style>
.compliance-bar { display:flex; height:32px; border-radius:6px; overflow:hidden; margin:1rem 0; }
.compliance-bar .segment { display:flex; align-items:center; justify-content:center; color:#fff; font-size:.85rem; font-weight:600; }
.compliance-bar .compliant { background:var(--success); }
.compliance-bar .non-compliant { background:var(--danger); }
.compliance-bar .not-on-cf { background:#94a3b8; }
.delta-up { color:var(--danger); }
.delta-down { color:var(--success); }
.delta-flat { color:#64748b; }
.delta-up.positive { color:var(--success); }
.delta-down.positive { color:var(--danger); }
.baseline-note { background:#f0f9ff; border-left:4px solid var(--secondary); padding:1rem; margin:1rem 0; border-radius:0 6px 6px 0; }
.data-issues { background:#fffbeb; border-left:4px solid var(--warning); padding:1rem; margin:1rem 0; border-radius:0 6px 6px 0; font-size:.9rem; }
</style>
{% endblock %}

{% block content %}

{# ---------- Baseline note (first run) ---------- #}
{% if not has_previous %}
<div class="baseline-note">
  <strong>Baseline snapshot collected.</strong> Run again next month for month-over-month trending.
</div>
{% endif %}

{# ---------- KPI Row ---------- #}
<div class="kpi-grid">
  {{ kpi_card(
      wpe.totals.total_installs,
      "Total Installs",
      deltas.wpe.totals.total_installs | delta_fmt if has_previous else "",
      deltas.wpe.totals.total_installs | delta_class("neutral") if has_previous else "neutral"
  ) }}
  {{ kpi_card(
      cf.compliance_pct ~ "%",
      "O2O Compliance",
      deltas.cloudflare.compliance_pct | delta_fmt_pct if has_previous else "",
      deltas.cloudflare.compliance_pct | delta_class("positive") if has_previous else "neutral"
  ) }}
  {{ kpi_card(
      cf.performance.avg_cache_hit_rate ~ "%",
      "Avg Cache Hit Rate",
      deltas.cloudflare.performance.avg_cache_hit_rate | delta_fmt_pct if has_previous else "",
      deltas.cloudflare.performance.avg_cache_hit_rate | delta_class("positive") if has_previous else "neutral"
  ) }}
  {{ kpi_card(
      wpe.totals.critical_sites,
      "Critical Sites",
      deltas.wpe.totals.critical_sites | delta_fmt if has_previous else "",
      deltas.wpe.totals.critical_sites | delta_class("negative") if has_previous else "neutral"
  ) }}
  {{ kpi_card(
      wpe.totals.total_php_fatals,
      "PHP Fatals",
      deltas.wpe.totals.total_php_fatals | delta_fmt if has_previous else "",
      deltas.wpe.totals.total_php_fatals | delta_class("negative") if has_previous else "neutral"
  ) }}
  {{ kpi_card(
      cf.performance.total_threats_blocked | format_number,
      "Threats Blocked",
      deltas.cloudflare.performance.total_threats_blocked | delta_fmt if has_previous else "",
      "neutral"
  ) }}
</div>

{# ---------- Section A: WPE Server Performance ---------- #}
<div class="section">
  <h2>WP Engine Server Performance</h2>

  <table>
    <thead>
      <tr>
        <th>Account</th>
        <th>Installs</th>
        <th>Avg Req/Visit</th>
        <th>PHP Fatals</th>
        <th>PHP Warnings</th>
        <th>Warning Sites</th>
        <th>Critical Sites</th>
      </tr>
    </thead>
    <tbody>
    {% for name, acct in wpe.by_account.items() %}
      <tr>
        <td><strong>{{ name }}</strong></td>
        <td>{{ acct.total_installs }}</td>
        <td>{{ acct.cpu_usage.avg_req_per_visit }}</td>
        <td>{{ acct.php_errors.fatal }}</td>
        <td>{{ acct.php_errors.warnings }}</td>
        <td>{{ acct.cpu_usage.warning_count }}</td>
        <td>
          {% if acct.cpu_usage.critical_count > 0 %}
            {{ badge(acct.cpu_usage.critical_count, "danger") }}
          {% else %}
            {{ badge(0, "success") }}
          {% endif %}
        </td>
      </tr>
    {% endfor %}
    </tbody>
  </table>

  {% if wpe.top_offenders %}
  <h3>Top Offenders</h3>
  <table>
    <thead>
      <tr><th>Install</th><th>Domain</th><th>Req/Visit</th><th>PHP Fatals</th></tr>
    </thead>
    <tbody>
    {% for site in wpe.top_offenders %}
      <tr>
        <td><strong>{{ site.install }}</strong></td>
        <td>{{ site.domain }}</td>
        <td>{{ badge(site.req_per_visit, "danger" if site.req_per_visit > 100 else "warning") }}</td>
        <td>{{ site.php_fatals }}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
  {% endif %}
</div>

{# ---------- Section B: Cloudflare O2O Status ---------- #}
<div class="section">
  <h2>Cloudflare O2O Status</h2>

  {# Compliance bar #}
  {% set total = cf.o2o_compliant + cf.o2o_non_compliant + cf.not_on_cf %}
  {% if total > 0 %}
  <div class="compliance-bar">
    <div class="segment compliant" style="width:{{ (cf.o2o_compliant / total * 100) | round(1) }}%">{{ cf.o2o_compliant }} compliant</div>
    <div class="segment non-compliant" style="width:{{ (cf.o2o_non_compliant / total * 100) | round(1) }}%">{{ cf.o2o_non_compliant }} non-compliant</div>
    {% if cf.not_on_cf > 0 %}
    <div class="segment not-on-cf" style="width:{{ (cf.not_on_cf / total * 100) | round(1) }}%">{{ cf.not_on_cf }} not on CF</div>
    {% endif %}
  </div>
  {% endif %}

  <h3>Compliance by Account</h3>
  <table>
    <thead>
      <tr><th>Account</th><th>Total Zones</th><th>Compliant</th><th>Non-Compliant</th><th>Compliance %</th></tr>
    </thead>
    <tbody>
    {% for name, acct in cf.by_account.items() %}
      <tr>
        <td><strong>{{ name }}</strong></td>
        <td>{{ acct.total_zones }}</td>
        <td>{{ acct.compliant }}</td>
        <td>{{ acct.non_compliant }}</td>
        <td>{{ badge(acct.compliance_pct ~ "%", "success" if acct.compliance_pct >= 90 else "warning" if acct.compliance_pct >= 50 else "danger") }}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>

  {% if cf.top_failing_checks %}
  <h3>Most Common Failures</h3>
  <table>
    <thead>
      <tr><th>Check</th><th>Failure Count</th></tr>
    </thead>
    <tbody>
    {% for check in cf.top_failing_checks %}
      <tr>
        <td>{{ check.name }}</td>
        <td>{{ badge(check.count, "danger" if check.count > 50 else "warning") }}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
  {% endif %}

  <h3>Performance Metrics</h3>
  <table>
    <thead>
      <tr><th>Metric</th><th>Value</th>{% if has_previous %}<th>Change</th>{% endif %}</tr>
    </thead>
    <tbody>
      <tr>
        <td>Avg Cache Hit Rate</td>
        <td>{{ cf.performance.avg_cache_hit_rate }}%</td>
        {% if has_previous %}<td class="{{ deltas.cloudflare.performance.avg_cache_hit_rate | delta_class('positive') }}">{{ deltas.cloudflare.performance.avg_cache_hit_rate | delta_fmt_pct }}</td>{% endif %}
      </tr>
      <tr>
        <td>Total Requests (24h)</td>
        <td>{{ cf.performance.total_requests_24h | format_number }}</td>
        {% if has_previous %}<td>{{ deltas.cloudflare.performance.total_requests_24h | delta_fmt }}</td>{% endif %}
      </tr>
      <tr>
        <td>Threats Blocked</td>
        <td>{{ cf.performance.total_threats_blocked | format_number }}</td>
        {% if has_previous %}<td>{{ deltas.cloudflare.performance.total_threats_blocked | delta_fmt }}</td>{% endif %}
      </tr>
      <tr>
        <td>Threat %</td>
        <td>{{ cf.performance.threat_pct }}%</td>
        {% if has_previous %}<td>{{ deltas.cloudflare.performance.threat_pct | delta_fmt_pct }}</td>{% endif %}
      </tr>
    </tbody>
  </table>
</div>

{# ---------- Section C: Action Items ---------- #}
{% if action_items %}
<div class="section">
  <h2>Action Items</h2>
  {% for item in action_items %}
    {{ action_item(item.priority, item.text) }}
  {% endfor %}
</div>
{% endif %}

{# ---------- Data Collection Issues ---------- #}
{% if collection_errors %}
<div class="data-issues">
  <strong>Data Collection Issues:</strong> {{ collection_errors | length }} site(s) unreachable during data collection.
  <ul>
  {% for err in collection_errors %}
    <li>{{ err.domain }}: {{ err.error }}</li>
  {% endfor %}
  </ul>
</div>
{% endif %}

{% endblock %}
```

- [ ] **Step 2: Commit**

```bash
cd d:/wp-fleet-toolkit
git add skills/reporting/templates/infra.html
git commit -m "feat: add infra report Jinja2 template"
```

---

### Task 4: Infrastructure Report Skill — Tests

**Files:**
- Create: `tests/test_skills/test_reporting_infra.py`

- [ ] **Step 1: Write tests for InfraReportSkill**

```python
# tests/test_skills/test_reporting_infra.py
import json
import pytest
from pathlib import Path
from skills.base import SkillStatus
from skills.reporting.infra_report import InfraReportSkill


def _full_data():
    """Pre-collected data dict that skips API calls."""
    return {
        "wpe": {
            "by_account": {
                "account-1": {
                    "total_installs": 85,
                    "cpu_usage": {"avg_req_per_visit": 32, "warning_count": 3, "critical_count": 1},
                    "php_errors": {"fatal": 12, "warnings": 45},
                }
            },
            "totals": {
                "total_installs": 85,
                "avg_req_per_visit": 32,
                "total_php_fatals": 12,
                "warning_sites": 3,
                "critical_sites": 1,
            },
            "top_offenders": [
                {"install": "badsite", "domain": "bad.com", "req_per_visit": 120, "php_fatals": 5}
            ],
        },
        "cloudflare": {
            "total_zones": 50,
            "o2o_compliant": 30,
            "o2o_non_compliant": 18,
            "not_on_cf": 2,
            "compliance_pct": 60.0,
            "performance": {
                "avg_cache_hit_rate": 78.5,
                "total_requests_24h": 500000,
                "total_threats_blocked": 1200,
                "threat_pct": 0.24,
            },
            "by_account": {
                "account-1": {
                    "total_zones": 50,
                    "compliant": 30,
                    "non_compliant": 18,
                    "compliance_pct": 60.0,
                    "cache_hit_rate": 78.5,
                },
            },
            "top_issues": [
                {"domain": "bad.com", "failures": ["ssl_not_strict"]}
            ],
            "top_failing_checks": [
                {"name": "ssl_strict", "count": 18}
            ],
        },
        "collection_errors": [],
    }


@pytest.mark.asyncio
async def test_infra_report_generates_html(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data" / "reports").mkdir(parents=True)
    (tmp_path / "data" / "snapshots").mkdir(parents=True)

    skill = InfraReportSkill()
    result = await skill.run(target="all", data=_full_data())

    assert result.status == SkillStatus.SUCCESS
    assert "html_path" in result.data["paths"]

    html_path = Path(result.data["paths"]["html_path"])
    assert html_path.exists()
    html = html_path.read_text()
    assert "Infrastructure Performance Report" in html
    assert "account-1" in html
    assert "bad.com" in html


@pytest.mark.asyncio
async def test_infra_report_saves_snapshot(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data" / "reports").mkdir(parents=True)
    (tmp_path / "data" / "snapshots").mkdir(parents=True)

    skill = InfraReportSkill()
    result = await skill.run(target="all", data=_full_data())

    snap_path = Path(result.data["snapshot_path"])
    assert snap_path.exists()
    snap = json.loads(snap_path.read_text())
    assert snap["wpe"]["totals"]["total_installs"] == 85


@pytest.mark.asyncio
async def test_infra_report_computes_deltas(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data" / "reports").mkdir(parents=True)
    snap_dir = tmp_path / "data" / "snapshots"
    snap_dir.mkdir(parents=True)

    # Write a previous snapshot
    prev = {
        "date": "2026-03-01",
        "wpe": {
            "totals": {"total_installs": 80, "avg_req_per_visit": 30, "total_php_fatals": 20, "warning_sites": 5, "critical_sites": 3},
            "by_account": {},
        },
        "cloudflare": {
            "total_zones": 48, "o2o_compliant": 25, "o2o_non_compliant": 21, "not_on_cf": 2,
            "compliance_pct": 52.1,
            "performance": {"avg_cache_hit_rate": 75.0, "total_requests_24h": 450000, "total_threats_blocked": 1000, "threat_pct": 0.22},
            "by_account": {},
            "top_issues": [],
        },
    }
    (snap_dir / "2026-03-01.json").write_text(json.dumps(prev))

    skill = InfraReportSkill()
    result = await skill.run(target="all", data=_full_data())

    html = Path(result.data["paths"]["html_path"]).read_text()
    # Should contain delta indicators since previous snapshot exists
    assert "Baseline snapshot" not in html


@pytest.mark.asyncio
async def test_infra_report_empty_data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data" / "reports").mkdir(parents=True)
    (tmp_path / "data" / "snapshots").mkdir(parents=True)

    skill = InfraReportSkill()
    result = await skill.run(target="all", data={
        "wpe": {"by_account": {}, "totals": {"total_installs": 0, "avg_req_per_visit": 0, "total_php_fatals": 0, "warning_sites": 0, "critical_sites": 0}, "top_offenders": []},
        "cloudflare": {"total_zones": 0, "o2o_compliant": 0, "o2o_non_compliant": 0, "not_on_cf": 0, "compliance_pct": 0, "performance": {"avg_cache_hit_rate": 0, "total_requests_24h": 0, "total_threats_blocked": 0, "threat_pct": 0}, "by_account": {}, "top_issues": [], "top_failing_checks": []},
        "collection_errors": [],
    })
    assert result.status == SkillStatus.SUCCESS
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_reporting_infra.py -v`
Expected: ImportError — `skills.reporting.infra_report` does not exist yet.

---

### Task 5: Infrastructure Report Skill — Implementation

**Files:**
- Create: `skills/reporting/infra_report.py`

- [ ] **Step 1: Implement InfraReportSkill**

```python
# skills/reporting/infra_report.py
"""Fleet-wide infrastructure performance report with month-over-month trending."""

from datetime import datetime
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.reporting.renderer import ReportRenderer
from skills.reporting.snapshot import SnapshotManager
from core.logger import get_logger

log = get_logger("reporting.infra_report")


class InfraReportSkill(BaseSkill):
    name = "reporting.infrastructure_performance"
    description = (
        "Generate fleet-wide infrastructure performance report: "
        "WPE server health + CF O2O compliance with month-over-month trending"
    )
    required_inputs = ["target"]
    optional_inputs = ["data"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        data = kwargs.get("data")

        today = datetime.now().strftime("%Y-%m-%d")

        try:
            # ---- Collect data (or use pre-supplied) ----
            if data:
                collected = data
            else:
                collected = await self._collect_data(target)

            # ---- Build snapshot and save ----
            snapshot = {
                "date": today,
                "wpe": collected["wpe"],
                "cloudflare": collected["cloudflare"],
            }

            snap_mgr = SnapshotManager()
            snap_path = snap_mgr.save(snapshot)
            log.info("Snapshot saved: %s", snap_path)

            # ---- Load previous snapshot and compute deltas ----
            previous = snap_mgr.load_previous(today)
            deltas = snap_mgr.compute_deltas(snapshot, previous)
            has_previous = previous is not None

            if has_previous:
                prev_date = previous["date"]
                period = f"{prev_date} \u2192 {today}"
                log.info("Comparing against previous snapshot: %s", prev_date)
            else:
                period = today

            # ---- Build action items from current data ----
            action_items = self._build_action_items(collected)

            # ---- Render report ----
            renderer = ReportRenderer()
            self._register_filters(renderer)

            report_data = {
                "report_date": datetime.now().strftime("%B %d, %Y"),
                "period": period,
                "has_previous": has_previous,
                "wpe": collected["wpe"],
                "cf": collected["cloudflare"],
                "deltas": deltas,
                "action_items": action_items,
                "collection_errors": collected.get("collection_errors", []),
            }

            html = renderer.render_html("infra.html", report_data)
            filename = f"infra-report-{today}.html"
            saved = renderer.save(html, "data/reports", filename, pdf=True)

            paths = {
                "html_path": str(saved["html"]) if "html" in saved else None,
                "pdf_path": str(saved["pdf"]) if "pdf" in saved else None,
            }

            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={
                    "paths": paths,
                    "snapshot_path": str(snap_path),
                    "report_type": "infrastructure_performance",
                    "target": target,
                    "has_previous": has_previous,
                },
                message=f"Infrastructure report saved: {paths.get('html_path', 'unknown')}",
            )
        except Exception as e:
            log.error("Infra report failed: %s", e)
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Infrastructure report generation failed: {e}",
                errors=[str(e)],
            )

    async def _collect_data(self, target: str) -> dict:
        """Pull live data from CF and WPE APIs."""
        import asyncio
        from core.config import ToolkitConfig
        from skills.cloudflare.client import get_cf_client
        from skills.cloudflare._resolve import resolve_targets
        from skills.cloudflare.o2o_verify import O2OVerifySkill
        from skills.cloudflare.bot_analysis import BotAnalysisSkill
        from skills.wpengine.cpu_monitor import CPUMonitorSkill

        config = ToolkitConfig()
        accounts = config.get_all_accounts()
        collection_errors = []

        # ---- WPE data by account ----
        cpu_skill = CPUMonitorSkill()
        wpe_by_account = {}
        all_offenders = []
        totals = {"total_installs": 0, "avg_req_per_visit": 0, "total_php_fatals": 0, "warning_sites": 0, "critical_sites": 0}

        for acct_name in accounts:
            result = await cpu_skill.run(target=acct_name)
            if result.status == SkillStatus.FAILURE:
                collection_errors.append({"domain": acct_name, "error": result.message})
                continue

            envs = result.data.get("environments", [])
            flagged = result.data.get("flagged", [])

            fatal_count = 0
            warning_count_php = 0
            req_per_visit_values = []

            for env in envs:
                rpv = env.get("req_per_visit", 0)
                req_per_visit_values.append(rpv)

            warnings = [f for f in flagged if f.get("level") == "warning"]
            criticals = [f for f in flagged if f.get("level") == "critical"]

            avg_rpv = round(sum(req_per_visit_values) / max(len(req_per_visit_values), 1), 1)

            acct_data = {
                "total_installs": len(envs),
                "cpu_usage": {
                    "avg_req_per_visit": avg_rpv,
                    "warning_count": len(warnings),
                    "critical_count": len(criticals),
                },
                "php_errors": {"fatal": fatal_count, "warnings": warning_count_php},
            }
            wpe_by_account[acct_name] = acct_data

            totals["total_installs"] += len(envs)
            totals["warning_sites"] += len(warnings)
            totals["critical_sites"] += len(criticals)

            for f in flagged:
                all_offenders.append({
                    "install": f.get("name", "unknown"),
                    "domain": f.get("domain", "unknown"),
                    "req_per_visit": f.get("req_per_visit", 0),
                    "php_fatals": 0,
                })

        if wpe_by_account:
            all_rpv = [a["cpu_usage"]["avg_req_per_visit"] for a in wpe_by_account.values()]
            totals["avg_req_per_visit"] = round(sum(all_rpv) / len(all_rpv), 1)

        # Sort offenders by req_per_visit descending, take top 10
        all_offenders.sort(key=lambda x: x["req_per_visit"], reverse=True)

        # ---- CF data ----
        cf_client = get_cf_client()
        zones = await resolve_targets(target, cf_client)
        o2o_skill = O2OVerifySkill()
        bot_skill = BotAnalysisSkill()

        o2o_compliant = 0
        o2o_non_compliant = 0
        cf_by_account = {}
        top_issues = []
        check_failure_counts = {}
        cache_rates = []
        total_requests = 0
        total_threats = 0

        for zone in zones:
            domain = zone["domain"]
            site_config = config.get_site(domain)
            acct_name = site_config.get("wpe_account", "unknown") if site_config else "unknown"

            # O2O check
            o2o_result = await o2o_skill.run(target=domain)
            if o2o_result.status == SkillStatus.FAILURE:
                collection_errors.append({"domain": domain, "error": o2o_result.message})
                continue

            checks = o2o_result.data.get("checks", [])
            passed = o2o_result.data.get("passed", 0)
            total_checks = o2o_result.data.get("total", 0)
            is_compliant = passed == total_checks

            if is_compliant:
                o2o_compliant += 1
            else:
                o2o_non_compliant += 1
                failures = [c["name"] for c in checks if not c["passed"]]
                if failures:
                    top_issues.append({"domain": domain, "failures": failures})
                for f in failures:
                    check_failure_counts[f] = check_failure_counts.get(f, 0) + 1

            # Aggregate by account
            if acct_name not in cf_by_account:
                cf_by_account[acct_name] = {"total_zones": 0, "compliant": 0, "non_compliant": 0}
            cf_by_account[acct_name]["total_zones"] += 1
            if is_compliant:
                cf_by_account[acct_name]["compliant"] += 1
            else:
                cf_by_account[acct_name]["non_compliant"] += 1

            # Bot analysis for performance metrics
            bot_result = await bot_skill.run(target=domain, days=1)
            if bot_result.status == SkillStatus.SUCCESS:
                cache_rates.append(bot_result.data.get("cache_hit_rate", 0))
                total_requests += bot_result.data.get("total_requests", 0)
                total_threats += bot_result.data.get("total_threats", 0)

        # Compute compliance percentages per account
        for acct_name, acct in cf_by_account.items():
            tz = acct["total_zones"]
            acct["compliance_pct"] = round(acct["compliant"] / tz * 100, 1) if tz > 0 else 0

        total_zones = o2o_compliant + o2o_non_compliant
        compliance_pct = round(o2o_compliant / total_zones * 100, 1) if total_zones > 0 else 0
        avg_cache = round(sum(cache_rates) / max(len(cache_rates), 1), 1)
        threat_pct = round(total_threats / max(total_requests, 1) * 100, 2)

        top_failing_checks = sorted(
            [{"name": k, "count": v} for k, v in check_failure_counts.items()],
            key=lambda x: x["count"], reverse=True,
        )[:10]

        return {
            "wpe": {
                "by_account": wpe_by_account,
                "totals": totals,
                "top_offenders": all_offenders[:10],
            },
            "cloudflare": {
                "total_zones": total_zones,
                "o2o_compliant": o2o_compliant,
                "o2o_non_compliant": o2o_non_compliant,
                "not_on_cf": max(0, len(config.get_active_sites()) - total_zones),
                "compliance_pct": compliance_pct,
                "performance": {
                    "avg_cache_hit_rate": avg_cache,
                    "total_requests_24h": total_requests,
                    "total_threats_blocked": total_threats,
                    "threat_pct": threat_pct,
                },
                "by_account": cf_by_account,
                "top_issues": top_issues[:10],
                "top_failing_checks": top_failing_checks,
            },
            "collection_errors": collection_errors,
        }

    def _build_action_items(self, data: dict) -> list[dict]:
        """Generate prioritized action items from collected data."""
        items = []

        # P1: Critical CPU sites
        for offender in data.get("wpe", {}).get("top_offenders", []):
            if offender.get("req_per_visit", 0) > 100:
                items.append({
                    "priority": "P1",
                    "text": f"Critical CPU: {offender['install']} ({offender['domain']}) — {offender['req_per_visit']} req/visit",
                })

        # P1: Critical O2O failures (ssl_not_strict)
        for issue in data.get("cloudflare", {}).get("top_issues", []):
            if "ssl_strict" in issue.get("failures", []):
                items.append({
                    "priority": "P1",
                    "text": f"SSL not strict on {issue['domain']}",
                })

        # P2: Warning CPU sites
        for offender in data.get("wpe", {}).get("top_offenders", []):
            rpv = offender.get("req_per_visit", 0)
            if 50 < rpv <= 100:
                items.append({
                    "priority": "P2",
                    "text": f"High CPU: {offender['install']} ({offender['domain']}) — {rpv} req/visit",
                })

        # P3: Low compliance accounts
        for acct_name, acct in data.get("cloudflare", {}).get("by_account", {}).items():
            if acct.get("compliance_pct", 100) < 50:
                items.append({
                    "priority": "P3",
                    "text": f"Low O2O compliance on {acct_name}: {acct['compliance_pct']}%",
                })

        return items

    def _register_filters(self, renderer: ReportRenderer) -> None:
        """Register custom Jinja2 filters for delta formatting."""

        def _safe_get(obj, default=None):
            """Handle both dicts and None values from nested delta lookups."""
            if obj is None or obj == "":
                return default
            return obj

        def delta_fmt(delta_obj):
            d = _safe_get(delta_obj)
            if d is None or not isinstance(d, dict):
                return ""
            val = d.get("value", 0)
            direction = d.get("direction", "flat")
            arrow = "\u2191" if direction == "up" else "\u2193" if direction == "down" else "\u2194"
            return f"{arrow} {abs(val)}"

        def delta_fmt_pct(delta_obj):
            d = _safe_get(delta_obj)
            if d is None or not isinstance(d, dict):
                return ""
            val = d.get("value", 0)
            direction = d.get("direction", "flat")
            arrow = "\u2191" if direction == "up" else "\u2193" if direction == "down" else "\u2194"
            return f"{arrow} {abs(round(val, 1))}%"

        def delta_class(delta_obj, semantic="neutral"):
            """Return CSS class. semantic: 'positive' means up=good, 'negative' means up=bad."""
            d = _safe_get(delta_obj)
            if d is None or not isinstance(d, dict):
                return "neutral"
            direction = d.get("direction", "flat")
            if direction == "flat":
                return "delta-flat"
            if semantic == "positive":
                return f"delta-{direction} positive" if direction == "up" else f"delta-{direction}"
            elif semantic == "negative":
                return f"delta-{direction}" if direction == "up" else f"delta-{direction} positive"
            return f"delta-{direction}"

        def format_number(value):
            try:
                return f"{int(value):,}"
            except (ValueError, TypeError):
                return str(value)

        renderer.env.filters["delta_fmt"] = delta_fmt
        renderer.env.filters["delta_fmt_pct"] = delta_fmt_pct
        renderer.env.filters["delta_class"] = delta_class
        renderer.env.filters["format_number"] = format_number
```

- [ ] **Step 2: Run tests to verify they pass**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_reporting_infra.py -v`
Expected: All 4 tests PASS.

- [ ] **Step 3: Commit**

```bash
cd d:/wp-fleet-toolkit
git add skills/reporting/infra_report.py tests/test_skills/test_reporting_infra.py
git commit -m "feat: add InfraReportSkill with data collection and rendering"
```

---

### Task 6: Update SKILL.md

**Files:**
- Modify: `skills/reporting/SKILL.md`

- [ ] **Step 1: Add infra report to the skills table**

Append the following row to the skills table in `skills/reporting/SKILL.md`:

```markdown
| `reporting.infrastructure_performance` | Fleet-wide WPE + CF report with trending | target, optional: data |
```

And add a new section:

```markdown
## Snapshot System
- `snapshot.py` — Save/load/compare dated JSON snapshots
- Snapshots stored in `data/snapshots/YYYY-MM-DD.json`
- Enables month-over-month comparison when multiple snapshots exist
```

- [ ] **Step 2: Commit**

```bash
cd d:/wp-fleet-toolkit
git add skills/reporting/SKILL.md
git commit -m "docs: add infra report skill to SKILL.md"
```

---

### Task 7: Run Full Test Suite

**Files:** None (verification only)

- [ ] **Step 1: Run all reporting tests**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_reporting_snapshot.py tests/test_skills/test_reporting_infra.py tests/test_skills/test_reporting_skills.py -v`
Expected: All tests PASS. No regressions in existing reporting tests.

- [ ] **Step 2: Run full test suite to check for regressions**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/ -v --timeout=60`
Expected: No new failures introduced.

---

### Task 8: Manual Verification with Pre-Supplied Data

**Files:** None (verification only)

- [ ] **Step 1: Generate a report with sample data to verify output**

Run:
```bash
cd d:/wp-fleet-toolkit && python -c "
import asyncio
from skills.reporting.infra_report import InfraReportSkill

data = {
    'wpe': {
        'by_account': {
            'account-1': {'total_installs': 85, 'cpu_usage': {'avg_req_per_visit': 32, 'warning_count': 3, 'critical_count': 1}, 'php_errors': {'fatal': 12, 'warnings': 45}},
            'account-2': {'total_installs': 92, 'cpu_usage': {'avg_req_per_visit': 25, 'warning_count': 1, 'critical_count': 0}, 'php_errors': {'fatal': 5, 'warnings': 20}},
        },
        'totals': {'total_installs': 177, 'avg_req_per_visit': 28, 'total_php_fatals': 17, 'warning_sites': 4, 'critical_sites': 1},
        'top_offenders': [{'install': 'heavysite', 'domain': 'heavy.com', 'req_per_visit': 120, 'php_fatals': 5}],
    },
    'cloudflare': {
        'total_zones': 100, 'o2o_compliant': 65, 'o2o_non_compliant': 32, 'not_on_cf': 3,
        'compliance_pct': 65.0,
        'performance': {'avg_cache_hit_rate': 82.5, 'total_requests_24h': 1250000, 'total_threats_blocked': 4500, 'threat_pct': 0.36},
        'by_account': {
            'account-1': {'total_zones': 50, 'compliant': 35, 'non_compliant': 15, 'compliance_pct': 70.0},
            'account-2': {'total_zones': 50, 'compliant': 30, 'non_compliant': 17, 'compliance_pct': 60.0},
        },
        'top_issues': [{'domain': 'bad.com', 'failures': ['ssl_strict', 'rocket_loader']}],
        'top_failing_checks': [{'name': 'ssl_strict', 'count': 18}, {'name': 'rocket_loader', 'count': 12}],
    },
    'collection_errors': [],
}

async def main():
    skill = InfraReportSkill()
    result = await skill.run(target='all', data=data)
    print(result.message)
    print(f'Paths: {result.data[\"paths\"]}')
    print(f'Snapshot: {result.data[\"snapshot_path\"]}')

asyncio.run(main())
"
```

Expected: Report files created in `data/reports/` and snapshot in `data/snapshots/`.

- [ ] **Step 2: Open the HTML report in a browser and visually verify**

Check:
- company branding renders correctly
- KPI cards show values (no delta arrows on first run)
- "Baseline snapshot collected" note is visible
- WPE account table renders with both accounts
- Top Offenders table shows heavysite
- CF compliance bar shows 65/32/3 split
- Compliance by account table renders
- Top failing checks table renders
- Action items section has P1 for heavy.com and ssl_strict

- [ ] **Step 3: Commit any fixes if needed**

---

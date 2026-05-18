"""WPE consolidation planner with load simulation.

Goes beyond install-count + visits. Models each install's actual server
load (Load Units) using:

  LU = origin_requests × autoload_mult × divi_mult × risk_mult

  origin_requests  uncached PHP/MySQL hits (the 504 driver), from the
                   504 risk scan's origin_7d × 30/7. Falls back to
                   visits_30d × 4 when no scan data.
  autoload_mult    1 + (autoloaded_kb / 500), capped at 3.0. Every PHP
                   request reads autoloaded options.
  divi_mult        1.35 if Divi is active, 1.10 if installed-not-active,
                   else 1.0. Divi adds significant render overhead.
  risk_mult        1 + (risk / 10). Already-504-prone sites burn extra
                   workers on retries.

Per-survivor capacity is modeled as a **maximum growth delta**, not an
absolute cap. Without WPE billing data we cannot know the true cap, so
we constrain each survivor to ≤25% LU growth (MAX_LU_GROWTH_PCT) above
its current load. This is honest about what we know and avoids
fictional caps.

Indicator scale per migration step:
  GREEN   delta from start < 15%
  YELLOW  15-25%
  RED     > 25%   (rejected by bin-packer)

The install-count and visit-cap gates stay as secondary checks.

Inputs:
  data/accounts.json
  data/reports/wpe-fleet-cleanup-2026-04-15.json
  data/reports/wpe-504-risk-scan.json
  data/reports/divi-vs-nondivi-2026-04-09.json

Outputs:
  data/reports/wpe-consolidation-assignments-YYYY-MM-DD.json
  data/reports/wpe-consolidation-assignments-YYYY-MM-DD.csv
  data/reports/wpe-consolidation-summary-YYYY-MM-DD.md
  data/reports/wpe-consolidation-simulation-YYYY-MM-DD.md
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TODAY = date.today().isoformat()

ACCOUNTS_PATH = ROOT / "data" / "accounts.json"
FLEET_PATH = ROOT / "data" / "reports" / "wpe-fleet-cleanup-2026-04-15.json"
RISK_PATH = ROOT / "data" / "reports" / "wpe-504-risk-scan.json"
DIVI_PATH = ROOT / "data" / "reports" / "divi-vs-nondivi-2026-04-09.json"
OUT_DIR = ROOT / "data" / "reports" / f"wpe-decommission-{TODAY}"
OUT_DIR.mkdir(parents=True, exist_ok=True)

OUT_JSON = OUT_DIR / f"wpe-consolidation-assignments-{TODAY}.json"
OUT_CSV = OUT_DIR / f"wpe-consolidation-assignments-{TODAY}.csv"
OUT_MD = OUT_DIR / f"wpe-consolidation-summary-{TODAY}.md"
OUT_SIM = OUT_DIR / f"wpe-consolidation-simulation-{TODAY}.md"

HEADROOM = 0.80
HIGH_RISK_THRESHOLD = 4
MAX_HIGH_RISK_ADD_PER_BATCH = 1
BATCH_SIZE = 10
DEFAULT_ORIGIN_VISIT_RATIO = 4.0  # fallback when no risk-scan data
MAX_LU_GROWTH_PCT = 0.25          # post-migration ≤ +25% over starting LU
GREEN_DELTA = 0.15                # <15% growth = GREEN
YELLOW_DELTA = 0.25               # 15-25% = YELLOW; above = RED

CANCELLED_STATUSES = {"Cancelled", "Notified", "Cancelling"}

WEIGHTS = {
    "active_installs": 0.20,
    "load_units": 0.35,         # primary signal — replaces raw visits
    "high_risk_count": 0.20,
    "db_gb": 0.15,
    "monthly_cost": 0.10,
}


# -------------------------------------------------------------- inputs

def _load_inputs():
    accounts_raw = json.loads(ACCOUNTS_PATH.read_text())["wpengine"]
    fleet = json.loads(FLEET_PATH.read_text())
    risk = json.loads(RISK_PATH.read_text())
    risk_by_install = {(r["account"], r["install"]): r for r in risk}
    divi_data = json.loads(DIVI_PATH.read_text())
    divi_by_domain = {}
    for s in divi_data.get("divi_sites", []) + divi_data.get("non_divi_sites", []):
        divi_by_domain[s["domain"].lower().replace("www.", "")] = s
    return accounts_raw, fleet, risk_by_install, divi_by_domain


# -------------------------------------------------------- load units

def _autoload_mult(autoloaded_kb: float) -> float:
    return min(3.0, 1.0 + (autoloaded_kb or 0) / 500.0)


def _divi_mult(divi_row: dict | None) -> float:
    if not divi_row:
        return 1.0
    if divi_row.get("divi_active"):
        return 1.35
    if divi_row.get("has_divi_installed"):
        return 1.10
    return 1.0


def _risk_mult(risk_score: int) -> float:
    return 1.0 + (risk_score or 0) / 10.0


def _origin_30d(visits_30d: int, risk_row: dict) -> float:
    origin_7d = risk_row.get("origin_7d") if risk_row else None
    if origin_7d:
        return origin_7d * 30 / 7
    return (visits_30d or 0) * DEFAULT_ORIGIN_VISIT_RATIO


def _load_units(visits_30d: int, risk_row: dict, divi_row: dict | None) -> dict:
    origin = _origin_30d(visits_30d, risk_row or {})
    am = _autoload_mult((risk_row or {}).get("autoloaded_kb", 0))
    dm = _divi_mult(divi_row)
    rm = _risk_mult((risk_row or {}).get("risk", 0))
    lu = origin * am * dm * rm
    return {
        "lu": lu,
        "origin_30d_est": origin,
        "autoload_mult": am,
        "divi_mult": dm,
        "risk_mult": rm,
        "data_source": "risk_scan" if risk_row else "fallback_visits×4",
    }


# ------------------------------------------------------ enrichment

def _is_active(row: dict) -> bool:
    if (row.get("monday_status") or "") in CANCELLED_STATUSES:
        return False
    if (row.get("recommendation") or "") in {"DELETE", "ARCHIVE"}:
        return False
    if row.get("environment") != "production":
        return False
    return True


def _domain_key(domain: str | None) -> str:
    return (domain or "").lower().replace("www.", "")


def _enrich(fleet: list[dict], risk_by_install: dict, divi_by_domain: dict) -> list[dict]:
    out = []
    for row in fleet:
        risk_row = risk_by_install.get((row["account"], row["install"]))
        divi_row = divi_by_domain.get(_domain_key(row.get("primary_domain")))
        lu_info = _load_units(row.get("visits_30d", 0), risk_row, divi_row)
        out.append({
            **row,
            "risk_score": (risk_row or {}).get("risk", 0),
            "db_gb": (risk_row or {}).get("db_gb", row.get("storage_mb", 0) / 1024),
            "autoloaded_kb": (risk_row or {}).get("autoloaded_kb", 0),
            "divi_active": bool((divi_row or {}).get("divi_active")),
            "divi_installed": bool((divi_row or {}).get("has_divi_installed")),
            "is_active": _is_active(row),
            "is_high_risk": (risk_row or {}).get("risk", 0) >= HIGH_RISK_THRESHOLD,
            **lu_info,
        })
    return out


# ----------------------------------------------------- account stats

def _per_account_stats(enriched: list[dict]) -> dict:
    by_acct: dict[str, dict] = defaultdict(lambda: {
        "active_installs": 0,
        "cancelled_installs": 0,
        "total_installs": 0,
        "visits_30d": 0,
        "lu": 0.0,
        "db_gb": 0.0,
        "high_risk_count": 0,
    })
    for row in enriched:
        s = by_acct[row["account"]]
        s["total_installs"] += 1
        if row["is_active"]:
            s["active_installs"] += 1
            s["visits_30d"] += row.get("visits_30d", 0) or 0
            s["lu"] += row["lu"]
            s["db_gb"] += row.get("db_gb", 0) or 0
            if row["is_high_risk"]:
                s["high_risk_count"] += 1
        else:
            s["cancelled_installs"] += 1
    for acct, s in by_acct.items():
        s["lu_growth_budget"] = s["lu"] * MAX_LU_GROWTH_PCT
    return dict(by_acct)


# ------------------------------------------------------ scoring

def _normalize(values: dict[str, float], invert: bool = False) -> dict[str, float]:
    if not values:
        return {}
    lo, hi = min(values.values()), max(values.values())
    span = hi - lo or 1.0
    out = {k: (v - lo) / span for k, v in values.items()}
    return {k: 1.0 - v for k, v in out.items()} if invert else out


def _score_accounts(stats: dict, accounts_raw: dict) -> list[dict]:
    plan_cost = {a: 1.0 for a in stats}
    norms = {
        "active_installs": _normalize({a: s["active_installs"] for a, s in stats.items()}),
        "load_units": _normalize({a: s["lu"] for a, s in stats.items()}),
        "high_risk_count": _normalize({a: s["high_risk_count"] for a, s in stats.items()}),
        "db_gb": _normalize({a: s["db_gb"] for a, s in stats.items()}),
        "monthly_cost": _normalize(plan_cost, invert=True),
    }
    rows = []
    for acct, s in stats.items():
        score = sum(WEIGHTS[k] * norms[k][acct] for k in WEIGHTS)
        rows.append({
            "account": acct,
            "score": round(score, 4),
            "active_installs": s["active_installs"],
            "cancelled_installs": s["cancelled_installs"],
            "visits_30d": s["visits_30d"],
            "load_units": int(s["lu"]),
            "lu_growth_budget": int(s["lu_growth_budget"]),
            "db_gb": round(s["db_gb"], 2),
            "high_risk_count": s["high_risk_count"],
            "nominal_site_count": accounts_raw.get(acct, {}).get("site_count", 0),
        })
    rows.sort(key=lambda r: r["score"])
    for r in rows:
        r["score"] = round(r["score"], 4)
    return rows


# ---------------------------------------------- bin-packing + simulation

def _assign(target_acct: str, survivors: list[str], enriched: list[dict],
            stats: dict, accounts_raw: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """Returns (assignments, unplaced, simulation_steps)."""
    target_installs = [r for r in enriched if r["account"] == target_acct and r["is_active"]]
    target_installs.sort(key=lambda r: (-r["is_high_risk"], -r["lu"]))

    state = {}
    for s in survivors:
        nominal_cap = max(accounts_raw[s]["site_count"], stats[s]["active_installs"])
        state[s] = {
            "install_cap": int(nominal_cap / HEADROOM),
            "visit_cap": max(int(stats[s]["visits_30d"] / HEADROOM), 1),
            "starting_lu": stats[s]["lu"],
            "lu_growth_budget": stats[s]["lu_growth_budget"],
            "lu_limit": stats[s]["lu"] * (1 + MAX_LU_GROWTH_PCT),
            "current_installs": stats[s]["active_installs"],
            "current_visits": stats[s]["visits_30d"],
            "current_lu": stats[s]["lu"],
            "current_high_risk": stats[s]["high_risk_count"],
        }

    assignments: list[dict] = []
    unplaced: list[dict] = []
    sim_steps: list[dict] = []
    batch_high_risk_added: dict[tuple[str, int], int] = defaultdict(int)
    batch_idx = 1
    placed_in_batch = 0

    for inst in target_installs:
        candidates = []
        rejection_reasons = {}
        for s in survivors:
            cap = state[s]
            new_installs = cap["current_installs"] + 1
            new_visits = cap["current_visits"] + (inst.get("visits_30d") or 0)
            new_lu = cap["current_lu"] + inst["lu"]
            if new_lu > cap["lu_limit"]:
                growth_pct = (new_lu - cap["starting_lu"]) / cap["starting_lu"] * 100
                rejection_reasons[s] = (
                    f"LU growth {growth_pct:.1f}% > {MAX_LU_GROWTH_PCT*100:.0f}% cap"
                )
                continue
            if new_installs > cap["install_cap"]:
                rejection_reasons[s] = f"installs {new_installs} > cap {cap['install_cap']}"
                continue
            if new_visits > cap["visit_cap"]:
                rejection_reasons[s] = f"visits {new_visits:,} > cap {cap['visit_cap']:,}"
                continue
            if inst["is_high_risk"]:
                key = (s, batch_idx)
                if batch_high_risk_added[key] >= MAX_HIGH_RISK_ADD_PER_BATCH:
                    rejection_reasons[s] = f"already 1 high-risk added in batch {batch_idx}"
                    continue
            score = (cap["lu_limit"] - new_lu) / cap["lu_limit"]
            # Tie-break: prefer survivor with most absolute headroom remaining,
            # then alphabetical for determinism
            candidates.append((score, cap["lu_limit"] - new_lu, s))

        if not candidates:
            unplaced.append({
                "install": inst["install"],
                "primary_domain": inst.get("primary_domain"),
                "visits_30d": inst.get("visits_30d", 0),
                "lu": int(inst["lu"]),
                "is_high_risk": inst["is_high_risk"],
                "risk_score": inst["risk_score"],
                "divi_active": inst["divi_active"],
                "rejections": rejection_reasons,
                "reason": "no survivor passes capacity + risk gates",
            })
            continue

        candidates.sort(key=lambda c: (-c[0], -c[1], c[2]))
        target = candidates[0][2]
        cap = state[target]

        before_lu = cap["current_lu"]
        before_growth = (before_lu - cap["starting_lu"]) / cap["starting_lu"] * 100
        cap["current_installs"] += 1
        cap["current_visits"] += inst.get("visits_30d") or 0
        cap["current_lu"] += inst["lu"]
        if inst["is_high_risk"]:
            cap["current_high_risk"] += 1
            batch_high_risk_added[(target, batch_idx)] += 1
        after_lu = cap["current_lu"]
        after_growth = (after_lu - cap["starting_lu"]) / cap["starting_lu"] * 100

        if after_growth < GREEN_DELTA * 100:
            light = "GREEN"
        elif after_growth < YELLOW_DELTA * 100:
            light = "YELLOW"
        else:
            light = "RED"

        sim_steps.append({
            "step": len(assignments) + 1,
            "batch": batch_idx,
            "install": inst["install"],
            "domain": inst.get("primary_domain"),
            "target_account": target,
            "lu_added": int(inst["lu"]),
            "before_lu": int(before_lu),
            "after_lu": int(after_lu),
            "starting_lu": int(cap["starting_lu"]),
            "before_growth_pct": round(before_growth, 1),
            "after_growth_pct": round(after_growth, 1),
            "this_step_pct": round(after_growth - before_growth, 1),
            "indicator": light,
            "is_high_risk": inst["is_high_risk"],
            "divi_active": inst["divi_active"],
        })

        assignments.append({
            "install": inst["install"],
            "primary_domain": inst.get("primary_domain"),
            "source_account": target_acct,
            "target_account": target,
            "visits_30d": inst.get("visits_30d", 0),
            "lu": int(inst["lu"]),
            "origin_30d_est": int(inst["origin_30d_est"]),
            "autoload_mult": round(inst["autoload_mult"], 2),
            "divi_mult": round(inst["divi_mult"], 2),
            "risk_mult": round(inst["risk_mult"], 2),
            "db_gb": round(inst.get("db_gb", 0), 2),
            "is_high_risk": inst["is_high_risk"],
            "divi_active": inst["divi_active"],
            "risk_score": inst["risk_score"],
            "monday_status": inst.get("monday_status"),
            "migration_batch": batch_idx,
            "target_lu_after": int(cap["current_lu"]),
            "target_lu_growth_pct": round(after_growth, 1),
            "target_installs_after": cap["current_installs"],
            "target_install_cap": cap["install_cap"],
        })
        placed_in_batch += 1
        if placed_in_batch >= BATCH_SIZE:
            batch_idx += 1
            placed_in_batch = 0

    return assignments, unplaced, sim_steps


# ----------------------------------------------------- output writers

def _write_summary_md(scoring, target_acct, fallback_acct, assignments,
                      unplaced, stats):
    by_target = defaultdict(list)
    for a in assignments:
        by_target[a["target_account"]].append(a)

    lines = [
        f"# WPE Consolidation Assignments — {TODAY}",
        "",
        f"**Decommission target:** `{target_acct}`  ",
        f"**Fallback target:** `{fallback_acct}`",
        "",
        "## Account scoring (lower score = safer to empty)",
        "",
        "| Rank | Account | Score | Active | Cancelled | Load Units | LU budget (+25%) | High-risk |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, r in enumerate(scoring, 1):
        lines.append(
            f"| {i} | `{r['account']}` | {r['score']:.4f} | {r['active_installs']} | "
            f"{r['cancelled_installs']} | {r['load_units']:,} | "
            f"{r['lu_growth_budget']:,} | {r['high_risk_count']} |"
        )

    lines += [
        "",
        f"## Migration plan — {len(assignments)} active installs from `{target_acct}`",
        "",
    ]
    if unplaced:
        lines += [
            f"⚠️ **{len(unplaced)} installs could not be placed**. Resolve before execution.",
            "",
        ]

    for survivor, items in sorted(by_target.items()):
        s_stats = stats[survivor]
        last = items[-1]
        lines += [
            f"### → `{survivor}` ({len(items)} installs)",
            "",
            f"Before: {s_stats['active_installs']} active, "
            f"{int(s_stats['lu']):,} LU.  ",
            f"After: {last['target_installs_after']} active "
            f"(cap {last['target_install_cap']}), "
            f"{last['target_lu_after']:,} LU "
            f"(+{last['target_lu_growth_pct']}% growth).",
            "",
            "| Batch | Install | Domain | Visits 30d | LU | Divi | High-risk |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for it in items:
            lines.append(
                f"| {it['migration_batch']} | `{it['install']}` | "
                f"{it['primary_domain'] or '—'} | {it['visits_30d']:,} | "
                f"{it['lu']:,} | {'D' if it['divi_active'] else ''} | "
                f"{'⚠️' if it['is_high_risk'] else ''} |"
            )
        lines.append("")

    if unplaced:
        lines += [
            "## Unplaced installs",
            "",
            "| Install | Domain | Visits | LU | Reason |",
            "| --- | --- | --- | --- | --- |",
        ]
        for it in unplaced:
            lines.append(
                f"| `{it['install']}` | {it.get('primary_domain') or '—'} | "
                f"{it['visits_30d']:,} | {it['lu']:,} | {it['reason']} |"
            )

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")


def _write_simulation_md(sim_steps, target_acct, stats, survivors):
    lines = [
        f"# Migration Load Simulation — {TODAY}",
        "",
        f"**Source account:** `{target_acct}`",
        "",
        "Each row shows the projected load growth on the target survivor *after* the "
        "install lands. Growth % is measured against the survivor's starting LU "
        "(pre-migration baseline).",
        "",
        f"**Indicator:** GREEN <{GREEN_DELTA*100:.0f}% growth · "
        f"YELLOW {GREEN_DELTA*100:.0f}-{YELLOW_DELTA*100:.0f}% · "
        f"RED >{YELLOW_DELTA*100:.0f}% (rejected)",
        "",
        "**Load Units (LU)** = origin_requests_30d × autoload_mult × divi_mult × risk_mult",
        "",
        "| # | Batch | Install | → Target | LU added | Growth before | Growth after | Status |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in sim_steps:
        lines.append(
            f"| {s['step']} | {s['batch']} | `{s['install']}` | "
            f"`{s['target_account']}` | {s['lu_added']:,} | "
            f"+{s['before_growth_pct']}% | +{s['after_growth_pct']}% | "
            f"**{s['indicator']}** |"
        )

    lines += ["", "## Per-survivor final state", "",
              "| Account | Starting LU | Final LU | Δ LU | Δ % | Status |",
              "| --- | --- | --- | --- | --- | --- |"]
    final_lu = {s: stats[s]["lu"] for s in survivors}
    for step in sim_steps:
        final_lu[step["target_account"]] = step["after_lu"]
    for acct in sorted(final_lu):
        start = stats[acct]["lu"]
        final = final_lu[acct]
        delta = final - start
        delta_pct = (delta / start * 100) if start else 0
        if delta_pct < GREEN_DELTA * 100:
            light = "GREEN"
        elif delta_pct < YELLOW_DELTA * 100:
            light = "YELLOW"
        else:
            light = "RED"
        lines.append(
            f"| `{acct}` | {int(start):,} | {int(final):,} | "
            f"+{int(delta):,} | +{delta_pct:.1f}% | **{light}** |"
        )

    lines += [
        "",
        "## Simulation assumptions & limits",
        "",
        f"- **Growth cap** is set at +{MAX_LU_GROWTH_PCT*100:.0f}% LU per survivor. "
        "We do not have WPE plan caps, so we constrain *relative growth*, not absolute "
        "utilization. This is conservative; real headroom is likely higher.",
        "- LU does not model **concurrent-peak risk** — two large sites peaking the same "
        "hour can 504 even when 30d totals look fine. Mitigated by the ≤1 high-risk-per-"
        "batch rule.",
        "- Origin requests for installs without a 504-risk-scan entry fall back to "
        f"`visits_30d × {DEFAULT_ORIGIN_VISIT_RATIO}`.",
        "- Divi multiplier is flat 1.35 (active) / 1.10 (installed) — actual overhead "
        "varies by builder usage and Pro modules.",
        "- Recommended Phase 1.5: pull WPE billing/CPU-minute data and replace the "
        "growth-cap model with absolute plan caps before final cutover sign-off.",
    ]
    OUT_SIM.write_text("\n".join(lines), encoding="utf-8")


def _write_outputs(scoring, target_acct, fallback_acct, assignments, unplaced,
                   sim_steps, stats, accounts_raw, survivors):
    OUT_JSON.write_text(json.dumps({
        "generated": TODAY,
        "scoring": scoring,
        "decommission_target": target_acct,
        "fallback_target": fallback_acct,
        "assignments": assignments,
        "unplaced": unplaced,
        "simulation_steps": sim_steps,
        "constants": {
            "headroom": HEADROOM,
            "max_lu_growth_pct": MAX_LU_GROWTH_PCT,
            "green_delta_pct": GREEN_DELTA,
            "yellow_delta_pct": YELLOW_DELTA,
            "high_risk_threshold": HIGH_RISK_THRESHOLD,
            "max_high_risk_add_per_batch": MAX_HIGH_RISK_ADD_PER_BATCH,
            "batch_size": BATCH_SIZE,
            "default_origin_visit_ratio": DEFAULT_ORIGIN_VISIT_RATIO,
            "weights": WEIGHTS,
        },
    }, indent=2))

    if assignments:
        with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(assignments[0].keys()))
            writer.writeheader()
            writer.writerows(assignments)

    _write_summary_md(scoring, target_acct, fallback_acct, assignments, unplaced, stats)
    _write_simulation_md(sim_steps, target_acct, stats, survivors)


def main():
    accounts_raw, fleet, risk_by_install, divi_by_domain = _load_inputs()
    enriched = _enrich(fleet, risk_by_install, divi_by_domain)
    stats = _per_account_stats(enriched)
    scoring = _score_accounts(stats, accounts_raw)
    target_acct = scoring[0]["account"]
    fallback_acct = scoring[1]["account"]
    survivors = [r["account"] for r in scoring if r["account"] != target_acct]
    assignments, unplaced, sim_steps = _assign(
        target_acct, survivors, enriched, stats, accounts_raw
    )
    _write_outputs(scoring, target_acct, fallback_acct, assignments, unplaced,
                   sim_steps, stats, accounts_raw, survivors)
    print(f"Decommission target: {target_acct} (fallback: {fallback_acct})")
    print(f"Assigned: {len(assignments)}  Unplaced: {len(unplaced)}")
    high_red = sum(1 for s in sim_steps if s["indicator"] == "RED")
    high_yellow = sum(1 for s in sim_steps if s["indicator"] == "YELLOW")
    print(f"Sim status: {high_red} RED, {high_yellow} YELLOW, "
          f"{len(sim_steps) - high_red - high_yellow} GREEN")
    print(f"Outputs:\n  {OUT_JSON}\n  {OUT_CSV}\n  {OUT_MD}\n  {OUT_SIM}")


if __name__ == "__main__":
    main()

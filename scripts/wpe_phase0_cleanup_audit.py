"""Phase 0 cleanup audit — produce a candidate list of installs safe to delete
across all 6 WPE accounts, classified into 4 buckets:

  CANCELLED      production install with Monday.com status = Cancelled/Notified/Cancelling
  ARCHIVE        production install with fleet recommendation = ARCHIVE (zero traffic, demo-only)
  STALE_STAGING  staging environment with no recent traffic AND age > 90 days
  STALE_DEV      development environment with no recent traffic AND age > 90 days

Read-only. No deletions. No API calls. Output is a CSV for ops review.

Inputs:
  data/reports/wpe-fleet-cleanup-2026-04-15.json
  data/monday-status-cache.json
  data/reports/wpe-decommission-2026-04-27/WPE CSV/premium-performance-by-environment-*.csv
  data/reports/wpe-decommission-2026-04-27/WPE CSV/premium-usage-by-environment-*.csv

Output:
  data/reports/wpe-decommission-2026-04-27/phase-0-cleanup-candidates-YYYY-MM-DD.csv
  data/reports/wpe-decommission-2026-04-27/phase-0-cleanup-summary-YYYY-MM-DD.md
"""
from __future__ import annotations

import csv
import glob
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TODAY = date.today().isoformat()
REPORT_DIR = ROOT / "data" / "reports" / "wpe-decommission-2026-04-27"
WPE_CSV_DIR = REPORT_DIR / "WPE CSV"

OUT_CSV = REPORT_DIR / f"phase-0-cleanup-candidates-{TODAY}.csv"
OUT_MD = REPORT_DIR / f"phase-0-cleanup-summary-{TODAY}.md"

CANCELLED_STATUSES = {"Cancelled", "Notified", "Cancelling"}
STALE_AGE_DAYS = 90
STALE_VISITS_THRESHOLD = 10  # total visits in 30d


def _load_csv(pattern: str) -> list[dict]:
    paths = glob.glob(str(WPE_CSV_DIR / pattern))
    if not paths:
        return []
    with open(paths[0], "r", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _load_inputs():
    fleet = json.loads((ROOT / "data" / "reports" / "wpe-fleet-cleanup-2026-04-15.json").read_text())
    monday_cache = json.loads((ROOT / "data" / "monday-status-cache.json").read_text())
    monday_by_domain = monday_cache.get("statuses", {})
    perf = _load_csv("premium-performance-by-environment-*.csv")
    use = _load_csv("premium-usage-by-environment-*.csv")
    perf_by_env = {(r["Account"], r["Environment"]): r for r in perf}
    use_by_env = {(r["Account"], r["Environment"]): r for r in use}
    return fleet, monday_by_domain, perf_by_env, use_by_env


def _domain_key(d: str | None) -> str:
    return (d or "").lower().replace("www.", "").strip()


def _safe_int(v) -> int:
    try:
        return int(v or 0)
    except (ValueError, TypeError):
        return 0


def _classify(row: dict, perf_csv: dict, use_csv: dict) -> tuple[str | None, str]:
    """Return (bucket, suggested_action) or (None, '') if not a candidate."""
    env = (row.get("environment") or "").lower()
    monday_status = (row.get("monday_status") or "").strip()
    rec = row.get("recommendation") or ""
    age = row.get("install_age_days") or 0
    total_visits = _safe_int(use_csv.get("Total Visits"))

    if env == "production":
        if monday_status in CANCELLED_STATUSES:
            return ("CANCELLED", "DELETE_AFTER_BACKUP")
        if rec == "ARCHIVE":
            return ("ARCHIVE", "ARCHIVE_AFTER_BACKUP")
        if rec == "DELETE":
            return ("DELETE_REC", "REVIEW_THEN_DELETE")
        return (None, "")

    if env == "staging":
        if total_visits <= STALE_VISITS_THRESHOLD and (age or 0) >= STALE_AGE_DAYS:
            return ("STALE_STAGING", "REVIEW_AND_DELETE_IF_UNUSED")
        return (None, "")

    if env in ("development", "dev"):
        if total_visits <= STALE_VISITS_THRESHOLD and (age or 0) >= STALE_AGE_DAYS:
            return ("STALE_DEV", "REVIEW_AND_DELETE_IF_UNUSED")
        return (None, "")

    return (None, "")


def main():
    fleet, monday_by_domain, perf_by_env, use_by_env = _load_inputs()

    candidates = []
    for row in fleet:
        install = row["install"]
        account = row["account"]
        perf_csv = perf_by_env.get((account, install), {})
        use_csv = use_by_env.get((account, install), {})

        bucket, action = _classify(row, perf_csv, use_csv)
        if bucket is None:
            continue

        storage_gb = _safe_int(use_csv.get("Storage Bytes")) / 1e9
        billable = _safe_int(use_csv.get("Billable Visits"))
        total_visits = _safe_int(use_csv.get("Total Visits"))
        codes_5xx = _safe_int(perf_csv.get("Total 5xx Codes"))
        codes_504 = _safe_int(perf_csv.get("504 Codes"))

        notes = []
        if total_visits > STALE_VISITS_THRESHOLD and bucket.startswith("STALE"):
            notes.append(f"has_traffic={total_visits}")
        if codes_504 > 100:
            notes.append(f"504s={codes_504}")
        if storage_gb > 5:
            notes.append(f"large_storage={storage_gb:.1f}GB")
        if not row.get("primary_domain"):
            notes.append("no_primary_domain")

        candidates.append({
            "account": account,
            "install": install,
            "primary_domain": row.get("primary_domain") or "",
            "environment": row.get("environment") or "",
            "monday_status": (row.get("monday_status") or "").strip(),
            "fleet_recommendation": row.get("recommendation") or "",
            "age_days": row.get("install_age_days") or "",
            "billable_visits_30d": billable,
            "total_visits_30d": total_visits,
            "storage_gb": round(storage_gb, 2),
            "total_5xx_30d": codes_5xx,
            "504s_30d": codes_504,
            "bucket": bucket,
            "suggested_action": action,
            "ops_decision": "",
            "notes": "; ".join(notes),
        })

    # Sort: by bucket priority then by account then by install
    bucket_order = {"CANCELLED": 0, "ARCHIVE": 1, "DELETE_REC": 2, "STALE_STAGING": 3, "STALE_DEV": 4}
    candidates.sort(key=lambda r: (bucket_order.get(r["bucket"], 99), r["account"], r["install"]))

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(candidates[0].keys()))
        writer.writeheader()
        writer.writerows(candidates)

    # Summary
    by_bucket = defaultdict(int)
    by_acct_bucket = defaultdict(lambda: defaultdict(int))
    storage_to_free = defaultdict(float)
    for c in candidates:
        by_bucket[c["bucket"]] += 1
        by_acct_bucket[c["account"]][c["bucket"]] += 1
        storage_to_free[c["account"]] += c["storage_gb"]

    SITE_CAPS = {"account-1": 107, "account-2": 44, "account-3": 89,
                 "account-4": 85, "account-5": 83, "account-6": 108}

    md = [
        f"# Phase 0 — Cleanup Candidate Audit ({TODAY})",
        "",
        f"**Total candidates:** {len(candidates)}",
        "",
        "## By bucket",
        "",
        "| Bucket | Count | Suggested action |",
        "| --- | --- | --- |",
        f"| CANCELLED (Monday status = Cancelled/Notified/Cancelling, production) | {by_bucket['CANCELLED']} | Delete after backup |",
        f"| ARCHIVE (zero traffic, demo-only, production) | {by_bucket['ARCHIVE']} | Archive backup, then delete |",
        f"| DELETE_REC (fleet recommended DELETE but not Monday-cancelled) | {by_bucket['DELETE_REC']} | Manual review, then delete |",
        f"| STALE_STAGING (staging env, ≤{STALE_VISITS_THRESHOLD} visits/30d, age ≥{STALE_AGE_DAYS}d) | {by_bucket['STALE_STAGING']} | Confirm unused, then delete |",
        f"| STALE_DEV (dev env, same criteria) | {by_bucket['STALE_DEV']} | Confirm unused, then delete |",
        "",
        "## By account (slot recovery if all candidates deleted)",
        "",
        "| Account | Cap | Current | Cancelled | Archive | Del-rec | Stale staging | Stale dev | Free if all deleted |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for a in sorted(by_acct_bucket):
        cap = SITE_CAPS.get(a, "?")
        b = by_acct_bucket[a]
        total_freed = sum(b.values())
        md.append(
            f"| `{a}` | {cap} | {cap} | {b.get('CANCELLED',0)} | {b.get('ARCHIVE',0)} | "
            f"{b.get('DELETE_REC',0)} | {b.get('STALE_STAGING',0)} | {b.get('STALE_DEV',0)} | "
            f"**{total_freed}** |"
        )

    survivors = ["account-1", "account-3", "account-4", "account-5", "account-6"]
    survivor_freed = sum(sum(by_acct_bucket[a].values()) for a in survivors)

    md += [
        "",
        f"## Headroom analysis",
        "",
        f"- Active sites on **account-2** that need to be migrated: **39**",
        f"- Total slots that could be freed across the 5 survivors if every candidate is deleted: **{survivor_freed}**",
        f"- Headroom delta: **{survivor_freed - 39:+d}** vs the 39 needed",
        "",
        "## Notes & caveats",
        "",
        "- This is a **candidate** list — every row needs ops review before any delete runs.",
        "- The `ops_decision` column is intentionally blank. Fill with KEEP / DELETE / ARCHIVE / NEED_REVIEW per row.",
        "- STALE_STAGING and STALE_DEV are the largest bucket but also the riskiest — staging may be active for client work even when traffic is low. Confirm with Studio team before deleting any staging environment.",
        "- A few cancelled/archive candidates may have `total_visits > 10` due to bot traffic or recent traffic spikes — check the `notes` column for `has_traffic` flags.",
        "- All deletions go through the existing offboarding pipeline at `d:/knowledge base/wpengine_porject/client-offboarding/` — backup to Drive happens before delete.",
        "- The fleet data is from 2026-04-15 (12 days old). Re-confirm Monday status before deleting any CANCELLED candidate.",
        "",
        f"**Output CSV:** `{OUT_CSV.relative_to(ROOT)}`",
    ]
    OUT_MD.write_text("\n".join(md), encoding="utf-8")

    print(f"Candidates written: {len(candidates)}")
    print(f"  CANCELLED: {by_bucket['CANCELLED']}")
    print(f"  ARCHIVE: {by_bucket['ARCHIVE']}")
    print(f"  DELETE_REC: {by_bucket['DELETE_REC']}")
    print(f"  STALE_STAGING: {by_bucket['STALE_STAGING']}")
    print(f"  STALE_DEV: {by_bucket['STALE_DEV']}")
    print(f"Survivor slots freed if all approved: {survivor_freed} / 39 needed")
    print(f"\nOutputs:\n  {OUT_CSV}\n  {OUT_MD}")


if __name__ == "__main__":
    main()

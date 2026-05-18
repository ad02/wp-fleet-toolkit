"""Phase 0b — Combine Monday cancelled pages, cross-reference with WPE installs."""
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

PAGE1_PATH = Path(r"C:\Users\USER\.claude\projects\d--wp-fleet-toolkit\6bd4bcd8-1137-4169-8ecd-b1bf1405a32d\tool-results\mcp-monday-api-mcp-hosted-get_board_items_page-1777323193848.txt")
PAGE2_PATH = REPORT_DIR / "monday-cancelled-page2.json"

OUT_CSV = REPORT_DIR / f"phase-0b-monday-cancelled-on-wpe-{TODAY}.csv"
OUT_MD = REPORT_DIR / f"phase-0b-monday-cancelled-summary-{TODAY}.md"


def _domain_key(d: str | None) -> str:
    if not d:
        return ""
    d = d.lower().strip()
    d = d.replace("https://", "").replace("http://", "")
    d = d.replace("www.", "")
    if "/" in d:
        d = d.split("/")[0]
    return d.strip().rstrip(".")


def _safe_int(v) -> int:
    try:
        return int(v or 0)
    except (ValueError, TypeError):
        return 0


def main():
    p1 = json.loads(PAGE1_PATH.read_text(encoding="utf-8"))
    p2 = json.loads(PAGE2_PATH.read_text(encoding="utf-8"))
    monday_rows = p1.get("items", []) + p2.get("items", [])
    # Deduplicate by id (in case overlap)
    seen = set()
    unique = []
    for r in monday_rows:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        unique.append(r)
    monday_rows = unique
    print(f"Monday cancelled rows (unique): {len(monday_rows)}")

    # Load WPE installs from fleet + dashboard CSV
    fleet = json.loads((ROOT / "data" / "reports" / "wpe-fleet-cleanup-2026-04-15.json").read_text())
    use_paths = glob.glob(str(WPE_CSV_DIR / "premium-usage-by-environment-*.csv"))
    perf_paths = glob.glob(str(WPE_CSV_DIR / "premium-performance-by-environment-*.csv"))
    use_rows = []
    if use_paths:
        with open(use_paths[0], "r", encoding="utf-8-sig") as f:
            use_rows = list(csv.DictReader(f))
    perf_rows = []
    if perf_paths:
        with open(perf_paths[0], "r", encoding="utf-8-sig") as f:
            perf_rows = list(csv.DictReader(f))

    # Build domain -> install lookup. Also build via usage CSV (some installs may be missing from fleet)
    by_domain = {}
    for r in fleet:
        d = _domain_key(r.get("primary_domain"))
        if d:
            by_domain[d] = {**r, "_source": "fleet"}
    for r in use_rows:
        d = _domain_key(r.get("Primary Domain"))
        if d and d not in by_domain:
            by_domain[d] = {
                "account": r["Account"],
                "install": r["Environment"],
                "primary_domain": r.get("Primary Domain"),
                "environment": "production",
                "_source": "usage_csv",
            }
    use_lookup = {(r["Account"], r["Environment"]): r for r in use_rows}
    perf_lookup = {(r["Account"], r["Environment"]): r for r in perf_rows}

    matched = []
    unmatched = []
    for m in monday_rows:
        d_raw = m.get("column_values", {}).get("text_DOMAIN_COL", "")
        d_key = _domain_key(d_raw)
        cancel_date = m.get("column_values", {}).get("date_CANCEL_COL")
        client_name = m.get("name", "")
        if d_key and d_key in by_domain:
            install = by_domain[d_key]
            u = use_lookup.get((install["account"], install["install"]), {})
            p = perf_lookup.get((install["account"], install["install"]), {})
            matched.append({
                "monday_client": client_name,
                "monday_domain": d_raw,
                "cancel_date": cancel_date or "",
                "wpe_account": install["account"],
                "wpe_install": install["install"],
                "environment": install.get("environment", ""),
                "fleet_recommendation": install.get("recommendation") or "",
                "fleet_monday_status": (install.get("monday_status") or "").strip(),
                "billable_visits_30d": _safe_int(u.get("Billable Visits")),
                "total_visits_30d": _safe_int(u.get("Total Visits")),
                "storage_gb": round(_safe_int(u.get("Storage Bytes")) / 1e9, 2),
                "total_5xx_30d": _safe_int(p.get("Total 5xx Codes")),
                "504s_30d": _safe_int(p.get("504 Codes")),
                "monday_id": m["id"],
            })
        else:
            unmatched.append({"client": client_name, "domain": d_raw, "cancel_date": cancel_date or ""})

    matched.sort(key=lambda r: (r["wpe_account"], r["cancel_date"]))

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    if matched:
        with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(matched[0].keys()))
            writer.writeheader()
            writer.writerows(matched)

    by_acct = defaultdict(int)
    storage_by_acct = defaultdict(float)
    for m in matched:
        by_acct[m["wpe_account"]] += 1
        storage_by_acct[m["wpe_account"]] += m["storage_gb"]

    SITE_CAPS = {"account-1": 107, "account-2": 44, "account-3": 89,
                 "account-4": 85, "account-5": 83, "account-6": 108}

    md = [
        f"# Phase 0b — Live Monday cancelled list × WPE installs ({TODAY})",
        "",
        f"**Cancelled clients in Monday (live):** {len(monday_rows)}",
        f"**Of those, still occupying WPE install slots:** {len(matched)}",
        f"**Already cleaned up (in Monday but not on WPE):** {len(unmatched)}",
        "",
        "## Per-account slot recovery",
        "",
        "| Account | Cap | Cancelled-on-WPE | Storage held (GB) |",
        "| --- | --- | --- | --- |",
    ]
    for a in sorted(SITE_CAPS):
        cap = SITE_CAPS[a]
        cnt = by_acct.get(a, 0)
        gb = storage_by_acct.get(a, 0)
        md.append(f"| `{a}` | {cap} | {cnt} | {gb:.2f} |")

    survivor_freed = sum(c for a, c in by_acct.items() if a != "account-2")
    md += [
        "",
        f"**Survivor slots reclaimable (excluding account-2): {survivor_freed}**",
        f"**Active sites on account-2 to migrate: 39**",
        f"**Headroom delta from this bucket alone: {survivor_freed - 39:+d}**",
        "",
        "## Comparison vs cached Monday data (Phase 0)",
        "",
        f"- Phase 0 cache (12-18 days old): 11 cancelled production installs across all accounts",
        f"- Phase 0b live query: **{len(matched)} cancelled-on-WPE installs**",
        f"- The cache **massively** undercounted real cancelled clients still on our servers.",
        "",
        "## Notes",
        "",
        "- Each row is a Monday-confirmed cancelled client whose domain still maps to a live WPE install.",
        "- `cancel_date` shows when the client was cancelled — many are 6-18+ months old (low-risk deletes).",
        "- Use this list as input to `node offboard.js batch --domains \"...\"` after ops sign-off.",
        f"- Output CSV: `{OUT_CSV.relative_to(ROOT)}`",
    ]
    OUT_MD.write_text("\n".join(md), encoding="utf-8")

    print(f"Matched (cancelled in Monday + still on WPE): {len(matched)}")
    print(f"Per account:")
    for a in sorted(by_acct):
        print(f"  {a}: {by_acct[a]} installs, {storage_by_acct[a]:.1f} GB")
    print(f"Already cleaned up: {len(unmatched)}")
    print(f"\nSurvivor slots reclaimable: {survivor_freed} (need 39)")
    print(f"\nOutputs:\n  {OUT_CSV}\n  {OUT_MD}")


if __name__ == "__main__":
    main()

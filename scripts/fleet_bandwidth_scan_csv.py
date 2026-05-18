"""Fleet-wide bandwidth scan from existing WPE CSV (faster than live API).

Uses data/reports/wpe-decommission-2026-04-27/WPE CSV/premium-usage-by-environment-*.csv.

Ranks installs by bandwidth + bot-impact ratio. Excludes already-fixed sites.
Connects findings to the WPE consolidation goal — account-level rollups
inform which account is best to drop and which surviving accounts can absorb.
"""
from __future__ import annotations
import csv, glob, sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import yaml

WPE_CSV_DIR = ROOT / "data" / "reports" / "wpe-decommission-2026-04-27" / "WPE CSV"
TRACKER = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30" / "monitoring" / "fixed-sites.yml"
OUT_DIR = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30"
TODAY = date.today().isoformat()
OUT_CSV = OUT_DIR / f"high-bandwidth-candidates-{TODAY}.csv"
OUT_MD = OUT_DIR / f"high-bandwidth-candidates-{TODAY}.md"


def _safe_int(v) -> int:
    try:
        return int(v or 0)
    except (ValueError, TypeError):
        return 0


def _classify(mb_per_visit: float, bw_gb: float) -> str:
    if bw_gb < 5:
        return "LOW_TRAFFIC"
    if mb_per_visit > 200:
        return "EXTREME_BOT"
    if mb_per_visit > 70:
        return "SEVERELY_BOT"
    if mb_per_visit > 30:
        return "BOT_IMPACTED"
    if mb_per_visit > 15:
        return "HEAVY_MEDIA"
    return "NORMAL"


def main():
    use_csv_paths = glob.glob(str(WPE_CSV_DIR / "premium-usage-by-environment-*.csv"))
    if not use_csv_paths:
        print(f"ERROR: no usage CSV in {WPE_CSV_DIR}")
        return
    print(f"Reading: {use_csv_paths[0]}")

    rows = []
    with open(use_csv_paths[0], "r", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            bw_bytes = _safe_int(r.get("Bandwidth Bytes"))
            visits = _safe_int(r.get("Billable Visits"))
            total_visits = _safe_int(r.get("Total Visits"))
            storage = _safe_int(r.get("Storage Bytes"))
            bw_gb = bw_bytes / 1e9
            mb_per_visit = (bw_bytes / 1e6 / visits) if visits else 0
            rows.append({
                "install": r["Environment"],
                "account": r["Account"],
                "primary_domain": r.get("Primary Domain") or "",
                "bandwidth_gb_30d": round(bw_gb, 2),
                "billable_visits_30d": visits,
                "total_visits_30d": total_visits,
                "mb_per_visit": round(mb_per_visit, 1),
                "storage_gb": round(storage / 1e9, 2),
                "classification": _classify(mb_per_visit, bw_gb),
            })
    print(f"Total install rows: {len(rows)}")

    # Already-fixed installs (exclude from candidates)
    fixed = set()
    if TRACKER.exists():
        sites = yaml.safe_load(TRACKER.read_text(encoding="utf-8")).get("sites", []) or []
        fixed = {s["install"] for s in sites}
    print(f"Already-fixed sites (excluded): {len(fixed)}")

    # Filter: production, ≥5 GB, not fixed
    candidates = [r for r in rows if r["bandwidth_gb_30d"] >= 5 and r["install"] not in fixed]

    by_bw = sorted(candidates, key=lambda r: -r["bandwidth_gb_30d"])
    by_mbv = sorted(candidates, key=lambda r: -r["mb_per_visit"])

    bw_rank = {r["install"]: i for i, r in enumerate(by_bw)}
    mbv_rank = {r["install"]: i for i, r in enumerate(by_mbv)}
    for r in candidates:
        r["combined_score"] = bw_rank[r["install"]] + mbv_rank[r["install"]]
    by_combined = sorted(candidates, key=lambda r: r["combined_score"])

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fieldnames = ["combined_score", "install", "account", "primary_domain",
                  "bandwidth_gb_30d", "billable_visits_30d", "mb_per_visit",
                  "classification", "storage_gb"]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        w.writerows(by_combined)

    # Account rollup — connects to consolidation goal
    acc_rollup = defaultdict(lambda: {"bw": 0.0, "cands": 0, "EXTREME_BOT": 0,
                                       "SEVERELY_BOT": 0, "BOT_IMPACTED": 0,
                                       "HEAVY_MEDIA": 0, "site_count": 0})
    for r in rows:
        ar = acc_rollup[r["account"]]
        ar["site_count"] += 1
        ar["bw"] += r["bandwidth_gb_30d"]
        if r["bandwidth_gb_30d"] >= 5 and r["install"] not in fixed:
            ar["cands"] += 1
        if r["classification"] in ar:
            ar[r["classification"]] += 1

    # Total recoverable bandwidth per account if we fix all candidates (rough estimate)
    estimated_savings_per_account = defaultdict(float)
    for r in candidates:
        if r["classification"] == "EXTREME_BOT":
            estimated_savings_per_account[r["account"]] += r["bandwidth_gb_30d"] * 0.85
        elif r["classification"] == "SEVERELY_BOT":
            estimated_savings_per_account[r["account"]] += r["bandwidth_gb_30d"] * 0.65
        elif r["classification"] == "BOT_IMPACTED":
            estimated_savings_per_account[r["account"]] += r["bandwidth_gb_30d"] * 0.40
        elif r["classification"] == "HEAVY_MEDIA":
            estimated_savings_per_account[r["account"]] += r["bandwidth_gb_30d"] * 0.20

    md = [
        f"# Fleet High-Bandwidth Scan — {TODAY}",
        "",
        "**Goal:** find sites likely bot-bombarded or media-heavy, fix them, reduce server load, "
        "and inform the WPE consolidation decision (which account to cancel).",
        "",
        f"- **Source:** WPE Usage CSV ({Path(use_csv_paths[0]).name})",
        f"- **Total candidates** (≥5 GB, not yet fixed): **{len(candidates)}**",
        f"- **Total bandwidth across candidates:** {sum(r['bandwidth_gb_30d'] for r in candidates):,.0f} GB/30d",
        f"- **Already-fixed** (excluded): {len(fixed)} sites",
        "",
        "## Account-level rollup (informs consolidation target)",
        "",
        "| Account | Total prod BW GB | Site count | Candidates ≥5GB | EXT | SEV | BOT | HM | Est savings (GB/mo) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for a in sorted(acc_rollup):
        ar = acc_rollup[a]
        md.append(f"| `{a}` | {ar['bw']:,.1f} | {ar['site_count']} | {ar['cands']} | "
                  f"{ar['EXTREME_BOT']} | {ar['SEVERELY_BOT']} | {ar['BOT_IMPACTED']} | "
                  f"{ar['HEAVY_MEDIA']} | {estimated_savings_per_account[a]:,.0f} |")

    md += [
        "",
        "**Reading:**",
        "- `EXT/SEV/BOT/HM` = sites in EXTREME_BOT / SEVERELY_BOT / BOT_IMPACTED / HEAVY_MEDIA classes.",
        "- High EXT/SEV count = strong bot-impact, high savings potential per fix.",
        "- The account with the LOWEST total bandwidth post-fix is likely the safest decommission target.",
        "",
        "## Top 30 candidates by combined priority (bandwidth × bot-ratio)",
        "",
        "| # | Install | Account | Domain | BW GB | Billable | MB/v | Class |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, r in enumerate(by_combined[:30], 1):
        md.append(f"| {i} | `{r['install']}` | {r['account']} | {r['primary_domain'][:40]} | "
                  f"{r['bandwidth_gb_30d']:,.1f} | {r['billable_visits_30d']:,} | "
                  f"{r['mb_per_visit']:,.1f} | {r['classification']} |")

    md += ["", "## Top 15 by raw bandwidth (biggest absolute $ savings)", "",
           "| # | Install | Account | BW GB | MB/v | Class |",
           "| --- | --- | --- | --- | --- | --- |"]
    for i, r in enumerate(by_bw[:15], 1):
        md.append(f"| {i} | `{r['install']}` | {r['account']} | {r['bandwidth_gb_30d']:,.1f} | "
                  f"{r['mb_per_visit']:,.1f} | {r['classification']} |")

    md += ["", "## Top 15 by MB/visit (highest bot suspicion)", "",
           "| # | Install | Account | BW GB | Visits | MB/v | Class |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for i, r in enumerate(by_mbv[:15], 1):
        md.append(f"| {i} | `{r['install']}` | {r['account']} | {r['bandwidth_gb_30d']:,.1f} | "
                  f"{r['billable_visits_30d']:,} | {r['mb_per_visit']:,.1f} | {r['classification']} |")

    md += ["", f"**Full CSV:** `{OUT_CSV.relative_to(ROOT)}`"]
    OUT_MD.write_text("\n".join(md), encoding="utf-8")

    # Print top 10 for the user
    print(f"\n{'#':>3}  {'install':25s} {'account':13s} {'BW GB':>8s} {'MB/v':>10s}  Class")
    print("-" * 100)
    for i, r in enumerate(by_combined[:15], 1):
        print(f"{i:>3}  {r['install']:25s} {r['account']:13s} {r['bandwidth_gb_30d']:>7,.1f}  "
              f"{r['mb_per_visit']:>9,.1f}  {r['classification']}")
    print(f"\nOutputs:")
    print(f"  {OUT_CSV}")
    print(f"  {OUT_MD}")


if __name__ == "__main__":
    main()

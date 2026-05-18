"""Fleet bandwidth audit — identify sites whose bandwidth is dominated by bots.

Reads WPE per-install usage CSV. Computes MB/visit ratio. Ranks by suspicion.
Optionally pulls Cloudflare bot-management settings for each candidate domain.

Read-only. No CF or WPE writes.

Inputs:
  data/reports/wpe-decommission-2026-04-27/WPE CSV/premium-usage-by-environment-*.csv

Outputs:
  data/reports/fleet-bandwidth-audit-YYYY-MM-DD/candidates.csv
  data/reports/fleet-bandwidth-audit-YYYY-MM-DD/summary.md
"""
from __future__ import annotations

import csv
import glob
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TODAY = date.today().isoformat()
WPE_CSV_DIR = ROOT / "data" / "reports" / "wpe-decommission-2026-04-27" / "WPE CSV"
OUT_DIR = ROOT / "data" / "reports" / f"fleet-bandwidth-audit-{TODAY}"
OUT_DIR.mkdir(parents=True, exist_ok=True)

OUT_CSV = OUT_DIR / "candidates.csv"
OUT_MD = OUT_DIR / "summary.md"

# Thresholds
NORMAL_RATIO = 15
HEAVY_MEDIA_RATIO = 30
BOT_IMPACTED_RATIO = 70
MIN_BANDWIDTH_GB = 10  # ignore tiny sites


def _safe_int(v) -> int:
    try:
        return int(v or 0)
    except (ValueError, TypeError):
        return 0


def _classify(mb_per_visit: float) -> str:
    if mb_per_visit < NORMAL_RATIO:
        return "NORMAL"
    if mb_per_visit < HEAVY_MEDIA_RATIO:
        return "HEAVY_MEDIA"
    if mb_per_visit < BOT_IMPACTED_RATIO:
        return "BOT_IMPACTED"
    return "SEVERELY_BOT_IMPACTED"


def main():
    paths = glob.glob(str(WPE_CSV_DIR / "premium-usage-by-environment-*.csv"))
    if not paths:
        print(f"No usage CSV in {WPE_CSV_DIR}")
        return
    with open(paths[0], "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    candidates = []
    for r in rows:
        bw_bytes = _safe_int(r.get("Bandwidth Bytes"))
        billable = _safe_int(r.get("Billable Visits"))
        if bw_bytes == 0:
            continue
        bw_gb = bw_bytes / 1e9
        if bw_gb < MIN_BANDWIDTH_GB:
            continue
        if billable <= 0:
            mb_per_visit = float("inf")
        else:
            mb_per_visit = bw_gb * 1024 / billable
        classification = _classify(mb_per_visit)
        if classification == "NORMAL":
            continue

        # Estimate savings if AI bot block fixes 70% of bot-driven bandwidth
        if classification == "SEVERELY_BOT_IMPACTED":
            est_savings_gb = bw_gb * 0.70
        elif classification == "BOT_IMPACTED":
            est_savings_gb = bw_gb * 0.50
        else:
            est_savings_gb = bw_gb * 0.20

        candidates.append({
            "account": r["Account"],
            "install": r["Environment"],
            "primary_domain": r.get("Primary Domain", ""),
            "bandwidth_gb_30d": round(bw_gb, 1),
            "billable_visits_30d": billable,
            "total_visits_30d": _safe_int(r.get("Total Visits")),
            "mb_per_visit": (
                round(mb_per_visit, 1) if mb_per_visit != float("inf") else "INF"
            ),
            "classification": classification,
            "estimated_monthly_savings_gb": round(est_savings_gb, 1),
            "storage_gb": round(_safe_int(r.get("Storage Bytes")) / 1e9, 2),
            "cf_zone_status": "",  # filled by separate CF audit
            "cf_ai_bot_block": "",  # filled by separate CF audit
            "ops_decision": "",
            "fix_step_1_done": "",
            "fix_step_2_done": "",
            "fix_step_3_done": "",
            "fix_step_4_done": "",
        })

    candidates.sort(key=lambda r: r["estimated_monthly_savings_gb"], reverse=True)

    if candidates:
        with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(candidates[0].keys()))
            writer.writeheader()
            writer.writerows(candidates)

    by_class = defaultdict(int)
    by_acct = defaultdict(lambda: {"count": 0, "bw_gb": 0.0, "savings_gb": 0.0})
    total_savings = 0.0
    for c in candidates:
        by_class[c["classification"]] += 1
        by_acct[c["account"]]["count"] += 1
        by_acct[c["account"]]["bw_gb"] += c["bandwidth_gb_30d"]
        by_acct[c["account"]]["savings_gb"] += c["estimated_monthly_savings_gb"]
        total_savings += c["estimated_monthly_savings_gb"]

    md = [
        f"# Fleet Bandwidth Audit — {TODAY}",
        "",
        f"**Total flagged installs:** {len(candidates)}",
        f"**Estimated bandwidth savings if all are fixed:** {total_savings:,.0f} GB/month",
        "",
        "## By classification",
        "",
        "| Class | Count | Definition |",
        "| --- | --- | --- |",
        f"| HEAVY_MEDIA | {by_class['HEAVY_MEDIA']} | 15-30 MB/visit — review media, possibly some bots |",
        f"| BOT_IMPACTED | {by_class['BOT_IMPACTED']} | 30-70 MB/visit — likely bot-impacted, fix recommended |",
        f"| SEVERELY_BOT_IMPACTED | {by_class['SEVERELY_BOT_IMPACTED']} | >70 MB/visit — bot-dominated, urgent fix |",
        "",
        "## By account",
        "",
        "| Account | Flagged installs | Total bandwidth (GB/30d) | Est savings (GB/mo) |",
        "| --- | --- | --- | --- |",
    ]
    for a in sorted(by_acct):
        s = by_acct[a]
        md.append(f"| `{a}` | {s['count']} | {s['bw_gb']:,.1f} | {s['savings_gb']:,.1f} |")

    md += [
        "",
        "## Top 20 candidates (by estimated savings)",
        "",
        "| # | Account | Install | Domain | BW (GB) | Billable | MB/visit | Class | Est savings (GB) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, c in enumerate(candidates[:20], 1):
        md.append(
            f"| {i} | `{c['account']}` | `{c['install']}` | {c['primary_domain'] or '—'} | "
            f"{c['bandwidth_gb_30d']:,.1f} | {c['billable_visits_30d']:,} | {c['mb_per_visit']} | "
            f"{c['classification']} | {c['estimated_monthly_savings_gb']:,.1f} |"
        )

    md += [
        "",
        "## Fix playbook (per offender, in order of impact)",
        "",
        "1. **CF 'Block AI Scrapers and Crawlers'** — Security → Bots → Configure → toggle on. 5 min, free, blocks 12+ major LLM bots at edge.",
        "2. **Replace self-hosted autoplay videos** — click-to-play poster, video CDN, or `ffmpeg -crf 28 -preset slow`.",
        "3. **Lock down WP-JSON REST API** — `rest_authentication_errors` filter, test on staging first.",
        "4. **Update robots.txt** — append AI bot disallow block (defense in depth).",
        "",
        "## Next step",
        "",
        f"Run `scripts/cf_bot_status_audit.py` to populate the `cf_ai_bot_block` column in `{OUT_CSV.name}`.",
        "Then ops review per-row, set `ops_decision`, and execute fixes batch by batch.",
    ]
    OUT_MD.write_text("\n".join(md), encoding="utf-8")

    print(f"Flagged: {len(candidates)} installs")
    for c, n in by_class.items():
        print(f"  {c}: {n}")
    print(f"Estimated total savings: {total_savings:,.0f} GB/month")
    print(f"\nOutputs:\n  {OUT_CSV}\n  {OUT_MD}")


if __name__ == "__main__":
    main()

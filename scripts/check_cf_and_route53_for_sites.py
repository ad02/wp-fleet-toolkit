"""For our 50 priority installs, cross-reference each apex against:
1. Our Cloudflare account zones (268 zones we manage)
2. Our AWS Route 53 domain list (saved file)

Read-only. No DNS lookups (uses authoritative lists we own).

Output:
  data/reports/fleet-bandwidth-audit-2026-04-30/cf-r53-access-YYYY-MM-DD.csv
"""
from __future__ import annotations

import asyncio
import csv
import glob
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa
load_dotenv(ROOT / ".env")
from skills.cloudflare.client import get_cf_client  # noqa

TODAY = date.today().isoformat()
WPE_CSV_DIR = ROOT / "data" / "reports" / "wpe-decommission-2026-04-27" / "WPE CSV"
ROUTE53_FILE = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30" / "route53-domains-2026-04-30.txt"
OUT_CSV = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30" / f"cf-r53-access-{TODAY}.csv"

INSTALLS = [
    # Replace with your own install -> account mapping. The script accepts any
    # list of (install_name, account_label) tuples.
    ("example-install-1", "account-1"),
    ("example-install-2", "account-1"),
    ("example-install-3", "account-2"),
]


def _apex(domain: str) -> str:
    if not domain:
        return ""
    d = domain.lower().strip().replace("https://", "").replace("http://", "")
    d = d.replace("www.", "")
    if "/" in d:
        d = d.split("/")[0]
    return d.strip().rstrip(".")


def _load_usage_lookup():
    paths = glob.glob(str(WPE_CSV_DIR / "premium-usage-by-environment-*.csv"))
    if not paths:
        return {}
    with open(paths[0], "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return {(r["Account"], r["Environment"]): r for r in rows}


def _load_route53_set():
    if not ROUTE53_FILE.exists():
        return set()
    return {line.strip().lower() for line in ROUTE53_FILE.read_text().splitlines()
            if line.strip() and not line.startswith("#")}


async def main():
    usage = _load_usage_lookup()
    r53_set = _load_route53_set()

    client = get_cf_client()
    zones = await client.get_all_zones()
    cf_set = {z["name"].lower() for z in zones}

    print(f"Loaded {len(cf_set)} CF zones in our account")
    print(f"Loaded {len(r53_set)} Route 53 domains in our AWS account")
    print(f"Checking {len(INSTALLS)} priority installs...\n")

    out_rows = []
    cf_yes = r53_yes = both_yes = neither = 0

    for install, account in INSTALLS:
        u = usage.get((account, install), {})
        domain = u.get("Primary Domain") or ""
        apex = _apex(domain)
        in_cf = apex in cf_set if apex else False
        in_r53 = apex in r53_set if apex else False

        if in_cf:
            cf_yes += 1
        if in_r53:
            r53_yes += 1
        if in_cf and in_r53:
            both_yes += 1
        elif not in_cf and not in_r53:
            neither += 1

        # Determine fix path
        if in_cf:
            fix_path = "Our CF dashboard (zone is in our CF account — toggle directly)"
        elif in_r53 and not in_cf:
            fix_path = "DNS in our R53, but CF zone not in our account → likely WPE GES or client CF (verify in WPE Security tab)"
        elif not apex:
            fix_path = "No domain on file — check WPE primary domain"
        else:
            fix_path = "Neither CF nor R53 in our accounts → fully client-managed (request access)"

        out_rows.append({
            "rank": len(out_rows) + 1,
            "account": account,
            "install": install,
            "primary_domain": domain,
            "apex_domain": apex,
            "in_our_cloudflare": "YES" if in_cf else "no",
            "in_our_route53": "YES" if in_r53 else "no",
            "fix_path": fix_path,
        })

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        writer.writeheader()
        writer.writerows(out_rows)

    # Print breakdown
    print(f"{'#':>3}  {'install':22s} {'apex':40s} CF    R53")
    print("-" * 100)
    for r in out_rows:
        print(f"{r['rank']:>3}  {r['install']:22s} {r['apex_domain']:40s} "
              f"{r['in_our_cloudflare']:5s} {r['in_our_route53']}")

    print(f"\n{'=' * 72}")
    print(f"Total installs:         {len(INSTALLS)}")
    print(f"  In our Cloudflare:    {cf_yes}")
    print(f"  In our Route 53:      {r53_yes}")
    print(f"  In BOTH (full ctrl):  {both_yes}")
    print(f"  In NEITHER:           {neither}")
    print(f"  In R53 only (no CF):  {r53_yes - both_yes}")
    print(f"  In CF only (no R53):  {cf_yes - both_yes}")
    print(f"{'=' * 72}")
    print(f"\nCSV: {OUT_CSV}")


if __name__ == "__main__":
    asyncio.run(main())

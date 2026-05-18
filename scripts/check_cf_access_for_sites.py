"""For a given list of install names, check:
1. Is the apex domain a zone in our Cloudflare account?
2. What DNS provider holds the NS records (Route 53? Cloudflare? other)?
3. Where does the site's traffic-flow CNAME point (WPE GES? direct CF? client CF?)?

Read-only. Outputs:
  data/reports/fleet-bandwidth-audit-2026-04-30/cf-access-check-YYYY-MM-DD.csv
"""
from __future__ import annotations

import asyncio
import csv
import glob
import socket
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa
load_dotenv(ROOT / ".env")
from skills.cloudflare.client import get_cf_client  # noqa

TODAY = date.today().isoformat()
WPE_CSV_DIR = ROOT / "data" / "reports" / "wpe-decommission-2026-04-27" / "WPE CSV"
OUT_CSV = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30" / f"cf-access-check-{TODAY}.csv"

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


def _ns_lookup(apex: str) -> tuple[str, str]:
    """Returns (dns_provider, raw_ns_records) using nslookup."""
    if not apex:
        return ("", "")
    try:
        r = subprocess.run(
            ["nslookup", "-type=NS", apex, "8.8.8.8"],
            capture_output=True, text=True, timeout=10,
        )
        out = (r.stdout + r.stderr).lower()
    except Exception as e:
        return ("ERROR", str(e))

    ns_lines = []
    for line in out.splitlines():
        if "nameserver" in line or "ns =" in line or "name server" in line:
            ns_lines.append(line.strip())

    raw = "; ".join(ns_lines) or "(no NS lines parsed)"
    if "awsdns" in out:
        return ("Route53", raw)
    if "cloudflare.com" in out or "ns.cloudflare" in out:
        return ("Cloudflare DNS", raw)
    if "wpengine" in out or "wpenginepowered" in out:
        return ("WPE DNS", raw)
    if "godaddy" in out or "domaincontrol" in out:
        return ("GoDaddy", raw)
    if "googledomains" in out or "google.com" in out:
        return ("Google Domains", raw)
    if "registrar-servers" in out or "namecheap" in out:
        return ("Namecheap", raw)
    if "bluehost" in out:
        return ("Bluehost", raw)
    if ns_lines:
        return ("Other/unknown", raw)
    return ("(no answer)", raw)


def _cname_lookup(www_host: str) -> tuple[str, str]:
    """Returns (resolved_target, target_kind) — what does www.<domain> resolve through?"""
    if not www_host:
        return ("", "")
    try:
        r = subprocess.run(
            ["nslookup", www_host, "8.8.8.8"],
            capture_output=True, text=True, timeout=10,
        )
        out = (r.stdout + r.stderr).lower()
    except Exception:
        return ("ERROR", "")

    targets = []
    for line in out.splitlines():
        line = line.strip()
        if "alias" in line or "canonical name" in line or line.startswith("name:"):
            targets.append(line)

    target_str = "; ".join(targets[-3:])
    if "wpenginepowered" in out:
        return ("→ wp.wpenginepowered.com (WPE GES likely)", target_str)
    if "wpengine.com" in out:
        return ("→ *.wpengine.com (WPE direct)", target_str)
    if "amazonaws" in out or "elb.amazonaws" in out or "cloudfront" in out:
        return ("→ AWS (CloudFront/ELB/EC2)", target_str)
    return ("→ other / no clear pattern", target_str)


def _load_usage_lookup():
    paths = glob.glob(str(WPE_CSV_DIR / "premium-usage-by-environment-*.csv"))
    if not paths:
        return {}
    with open(paths[0], "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return {(r["Account"], r["Environment"]): r for r in rows}


async def main():
    usage = _load_usage_lookup()
    client = get_cf_client()
    zones = await client.get_all_zones()
    zone_apex = {z["name"].lower(): z for z in zones}
    print(f"Loaded {len(zone_apex)} CF zones in our account")
    print(f"Checking {len(INSTALLS)} installs (DNS + CF + CNAME)...\n")

    out_rows = []
    counts = {"ON_OUR_CF": 0, "NOT_ON_OUR_CF": 0, "NO_DOMAIN": 0}
    dns_counts: dict[str, int] = {}

    for install, account in INSTALLS:
        u = usage.get((account, install), {})
        domain = u.get("Primary Domain") or ""
        apex = _apex(domain)
        zone = zone_apex.get(apex) if apex else None

        if not domain:
            cf_status = "NO_DOMAIN"
        elif zone:
            cf_status = "ON_OUR_CF"
        else:
            cf_status = "NOT_ON_OUR_CF"
        counts[cf_status] += 1

        dns_provider, raw_ns = _ns_lookup(apex) if apex else ("", "")
        cname_target, cname_raw = _cname_lookup(domain) if domain else ("", "")
        dns_counts[dns_provider] = dns_counts.get(dns_provider, 0) + 1

        # Build access path recommendation
        if cf_status == "ON_OUR_CF":
            fix_path = "Our CF dashboard"
        elif "wpenginepowered" in cname_target.lower() or "WPE GES" in cname_target:
            fix_path = "WPE User Portal → Security → Global Edge Security"
        elif dns_provider == "Cloudflare DNS":
            fix_path = "Client's CF account (DNS is on CF — needs Member invite)"
        elif dns_provider == "Route53":
            fix_path = "WPE GES likely (CF in front of WPE) OR client-managed CF"
        else:
            fix_path = "Investigate — verify with curl + WPE Security tab"

        out_rows.append({
            "rank": len(out_rows) + 1,
            "account": account,
            "install": install,
            "primary_domain": domain,
            "apex_domain": apex,
            "cf_in_our_account": cf_status,
            "dns_provider": dns_provider,
            "cname_target": cname_target,
            "fix_path": fix_path,
        })
        print(f"{len(out_rows):>3}  {install:22s} {apex:42s}  CF={cf_status:14s}  DNS={dns_provider}")

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        writer.writeheader()
        writer.writerows(out_rows)

    print(f"\n{'=' * 72}")
    print("Cloudflare zone in OUR account?")
    for k in ("ON_OUR_CF", "NOT_ON_OUR_CF", "NO_DOMAIN"):
        print(f"  {k:25s} {counts[k]}")
    print()
    print("DNS provider (NS records):")
    for k, v in sorted(dns_counts.items(), key=lambda x: -x[1]):
        print(f"  {k:25s} {v}")
    print(f"{'=' * 72}")
    print(f"\nCSV: {OUT_CSV}")


if __name__ == "__main__":
    asyncio.run(main())

"""CF bot-management status audit — for each domain in the bandwidth-audit
candidates list, check whether 'Block AI Scrapers' is enabled in Cloudflare.

Read-only. Pulls per-zone bot_management settings via CF API.

Inputs:
  data/reports/fleet-bandwidth-audit-YYYY-MM-DD/candidates.csv

Outputs:
  data/reports/fleet-bandwidth-audit-YYYY-MM-DD/cf-status.json
  data/reports/fleet-bandwidth-audit-YYYY-MM-DD/candidates.csv (updated cf_ai_bot_block column)
"""
from __future__ import annotations

import asyncio
import csv
import glob
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from skills.cloudflare.client import get_cf_client  # noqa
from core.errors import APIError  # noqa
from dotenv import load_dotenv  # noqa
load_dotenv(ROOT / ".env")

TODAY = date.today().isoformat()
AUDIT_DIRS = sorted(glob.glob(str(ROOT / "data" / "reports" / "fleet-bandwidth-audit-*")))
if not AUDIT_DIRS:
    print("No audit directory found. Run fleet_bandwidth_audit.py first.")
    sys.exit(1)
AUDIT_DIR = Path(AUDIT_DIRS[-1])
CANDIDATES_CSV = AUDIT_DIR / "candidates.csv"
CF_STATUS_JSON = AUDIT_DIR / "cf-status.json"


def _zone_name(domain: str) -> str:
    """Extract apex from www.example.com → example.com."""
    if not domain:
        return ""
    d = domain.lower().strip().replace("https://", "").replace("http://", "")
    d = d.replace("www.", "")
    if "/" in d:
        d = d.split("/")[0]
    return d.strip().rstrip(".")


async def _fetch_zone_status(client, zone_id: str) -> dict:
    """Get bot_management + bot_fight_mode for a zone."""
    out = {"zone_id": zone_id}
    try:
        bm = await client.get(f"/zones/{zone_id}/bot_management")
        result = bm.get("result", {}) if isinstance(bm, dict) else {}
        out["fight_mode"] = result.get("fight_mode")
        out["ai_bots_protection"] = result.get("ai_bots_protection")
        out["crawler_protection"] = result.get("crawler_protection")
        out["using_latest_model"] = result.get("using_latest_model")
    except APIError as e:
        out["bot_management_error"] = str(e)

    try:
        bfm = await client.get(f"/zones/{zone_id}/settings/bot_fight_mode")
        out["bot_fight_mode_setting"] = bfm.get("result", {}).get("value")
    except APIError as e:
        out["bot_fight_mode_error"] = str(e)
    return out


async def main():
    if not CANDIDATES_CSV.exists():
        print(f"Missing {CANDIDATES_CSV}")
        sys.exit(1)
    with CANDIDATES_CSV.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    apex_domains = sorted(set(_zone_name(r["primary_domain"]) for r in rows if r.get("primary_domain")))
    print(f"Looking up {len(apex_domains)} apex domains in Cloudflare...")

    client = get_cf_client()
    all_zones = await client.get_all_zones()
    zones_by_name = {z["name"].lower(): z for z in all_zones}

    cf_status_by_apex = {}
    for apex in apex_domains:
        zone = zones_by_name.get(apex)
        if not zone:
            cf_status_by_apex[apex] = {"status": "NOT_ON_CF"}
            continue
        zid = zone["id"]
        try:
            s = await _fetch_zone_status(client, zid)
            s["zone_name"] = zone["name"]
            s["zone_status"] = zone.get("status")
            cf_status_by_apex[apex] = s
        except Exception as e:
            cf_status_by_apex[apex] = {"status": "ERROR", "error": str(e)}

    CF_STATUS_JSON.write_text(json.dumps(cf_status_by_apex, indent=2))

    # Update candidates CSV with cf_ai_bot_block + cf_zone_status columns
    for r in rows:
        apex = _zone_name(r.get("primary_domain"))
        s = cf_status_by_apex.get(apex, {})
        if s.get("status") == "NOT_ON_CF":
            r["cf_zone_status"] = "NOT_ON_CF"
            r["cf_ai_bot_block"] = "n/a"
        elif s.get("status") == "ERROR":
            r["cf_zone_status"] = "ERROR"
            r["cf_ai_bot_block"] = "ERROR"
        else:
            r["cf_zone_status"] = s.get("zone_status", "")
            ai = s.get("ai_bots_protection") or "unknown"
            r["cf_ai_bot_block"] = ai

    if rows:
        with CANDIDATES_CSV.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    summary = {"on_cf_with_ai_block": 0, "on_cf_without_ai_block": 0,
               "not_on_cf": 0, "errors": 0}
    for r in rows:
        c = r["cf_ai_bot_block"]
        if c == "n/a":
            summary["not_on_cf"] += 1
        elif c in ("ERROR", "unknown"):
            summary["errors"] += 1
        elif c == "block":
            summary["on_cf_with_ai_block"] += 1
        else:
            summary["on_cf_without_ai_block"] += 1

    print(f"On CF with AI bot block enabled: {summary['on_cf_with_ai_block']}")
    print(f"On CF, AI bot block NOT enabled: {summary['on_cf_without_ai_block']}")
    print(f"Not on CF (or zone not found): {summary['not_on_cf']}")
    print(f"Errors / unknown: {summary['errors']}")
    print(f"\nUpdated: {CANDIDATES_CSV}")
    print(f"Raw CF status: {CF_STATUS_JSON}")


if __name__ == "__main__":
    asyncio.run(main())

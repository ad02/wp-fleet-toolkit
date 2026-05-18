"""Read the current custom WAF ruleset for client-d.example.com so we can see what's there
before making changes."""
from __future__ import annotations
import asyncio, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")
from skills.cloudflare.client import get_cf_client

ZONE_ID = "2fad988ca100d5cc17b32e24ab71ddaa"  # client-d.example.com

async def main():
    client = get_cf_client()
    # Get the entrypoint ruleset for the http_request_firewall_custom phase
    r = await client.get(
        f"/zones/{ZONE_ID}/rulesets/phases/http_request_firewall_custom/entrypoint"
    )
    ruleset = r.get("result", {}) if isinstance(r, dict) else {}
    rules = ruleset.get("rules", []) or []
    print(f"Ruleset ID: {ruleset.get('id')}")
    print(f"Ruleset name: {ruleset.get('name')}")
    print(f"Number of rules: {len(rules)}\n")
    for i, rule in enumerate(rules, 1):
        print(f"--- Rule {i} ---")
        print(f"  ID: {rule.get('id')}")
        print(f"  Description: {rule.get('description')}")
        print(f"  Action: {rule.get('action')}")
        if rule.get("action") == "skip":
            ap = rule.get("action_parameters", {})
            print(f"  Skip targets: {json.dumps(ap, indent=4)}")
        print(f"  Enabled: {rule.get('enabled')}")
        print(f"  Expression: {rule.get('expression')}")
        print()

    # Save raw response for reference
    out = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30" / "per-site" / "client-d" / "before-cf-waf-rules.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ruleset, indent=2))
    print(f"Saved raw ruleset to: {out}")

asyncio.run(main())

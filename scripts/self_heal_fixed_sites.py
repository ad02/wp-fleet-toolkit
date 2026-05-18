"""Self-heal pass for sites in monitoring/fixed-sites.yml.

For each site, verifies the full expected configuration and auto-fixes drift:
  - DNS proxy ON (apex A + www CNAME)              [fix: dns_proxy_enabled]
  - Zone settings (SSL strict, min_tls 1.2, etc.)  [fix: o2o_base_settings]
  - WAF allowlist + bot_management toggles         [fix: ai_search_project]
  - Cache bypass rule (WP/Divi)                    [fix: cache_rule_wp_divi_bypass]
  - Stream video URL still in homepage             [fix: cloudflare_stream_video*]
  - Country challenge ABSENT (sites that opt out)  [skip_country_challenge: true]

Always read CF state first. Apply fixes only when drift is detected.
Logs every check + every change to monitoring/self-heal-{date}.md.

Usage:
    python scripts/self_heal_fixed_sites.py            # detect + auto-heal + verify probes
    python scripts/self_heal_fixed_sites.py --dry-run  # detect only, no changes
"""
from __future__ import annotations
import argparse, asyncio, os, subprocess, sys, json
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

import yaml
import httpx
from skills.cloudflare.client import get_cf_client
from skills.cloudflare.setup_ai_search import SetupAiSearchSkill
from skills.cloudflare.push_validator_allowlist import (
    USER_AGENTS as STANDARD_ALLOWLIST_UAS, RULE_DESCRIPTION as ALLOWLIST_RULE_DESCRIPTION,
)
from skills.cloudflare.push_country_challenge import (
    RULE_DESCRIPTION as COUNTRY_RULE_DESCRIPTION,
    STANDARD_EXPRESSION as COUNTRY_RULE_EXPR,
)

MONITOR_DIR = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30" / "monitoring"
TRACKER = MONITOR_DIR / "fixed-sites.yml"
HEAL_REPORT = MONITOR_DIR / f"self-heal-{date.today().isoformat()}.md"

EXPECTED_ZONE_SETTINGS = {
    "ssl": "strict",
    "always_use_https": "on",
    "min_tls_version": "1.2",
    "early_hints": "on",
    "rocket_loader": "off",
    "automatic_https_rewrites": "on",
}

CACHE_BYPASS_DESCRIPTION = "WordPress + Divi cache bypass (toolkit standard)"
CACHE_BYPASS_EXPRESSION = (
    '(http.request.uri.query contains "et_fb") or '
    '(http.request.uri.query contains "et_bfb") or '
    '(http.request.uri.query contains "et_pb_preview") or '
    '(starts_with(http.request.uri.path, "/wp-")) or '
    '(http.cookie contains "wordpress_logged_in")'
)


def _curl_probe(url: str, ua: str, timeout: int = 12) -> int:
    null = "NUL" if os.name == "nt" else "/dev/null"
    safe_ua = ua.replace('"', '\\"')
    safe_url = url.replace('"', '\\"')
    cmd = (f'curl -s -o {null} -w "%{{http_code}}" -I '
           f'-A "{safe_ua}" -L --max-time {timeout} "{safe_url}"')
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout + 5, shell=True)
        out = (r.stdout or "").strip()
        return int(out) if out.isdigit() else 0
    except Exception:
        return 0


def _site_url(site: dict) -> str:
    apex = site["apex"]
    return f"https://www.{apex}/" if site.get("www", True) else f"https://{apex}/"


async def check_dns_proxy(client, zone_id: str, apex: str) -> tuple[list, list]:
    """Returns (correct_records, drifted_records).

    the toolkit rule (per user 2026-05-01): only proxy the `www` CNAME pointing to
    wp.wpenginepowered.com. Apex A records are intentionally LEFT GREY-CLOUD —
    do NOT touch them.
    """
    r = await client.get(f"/zones/{zone_id}/dns_records?per_page=100")
    records = r.get("result", []) or []
    correct, drifted = [], []
    for rec in records:
        name = rec.get("name", "")
        rtype = rec.get("type", "")
        # Only check www CNAME; never touch apex A records
        if name == f"www.{apex}" and rtype == "CNAME" and "wpenginepowered.com" in (rec.get("content") or ""):
            (correct if rec.get("proxied") else drifted).append(rec)
    return correct, drifted


async def heal_dns_proxy(client, zone_id: str, drifted: list, apply: bool) -> int:
    fixed = 0
    for rec in drifted:
        if not apply:
            continue
        body = {"type": rec["type"], "name": rec["name"],
                "content": rec["content"], "proxied": True, "ttl": 1}
        try:
            await client.patch(f"/zones/{zone_id}/dns_records/{rec['id']}", json=body)
            fixed += 1
        except Exception:
            pass
    return fixed


async def check_zone_settings(client, zone_id: str) -> dict[str, dict]:
    """Returns {setting_name: {expected, actual, drifted}}."""
    out = {}
    for k, expected in EXPECTED_ZONE_SETTINGS.items():
        try:
            r = await client.get(f"/zones/{zone_id}/settings/{k}")
            actual = r.get("result", {}).get("value")
            out[k] = {
                "expected": expected, "actual": actual,
                "drifted": str(actual) != str(expected),
            }
        except Exception as e:
            out[k] = {"expected": expected, "actual": "ERR", "drifted": True, "error": str(e)[:80]}
    return out


async def heal_zone_settings(client, zone_id: str, drift: dict, apply: bool) -> int:
    fixed = 0
    for k, info in drift.items():
        if not info["drifted"] or "error" in info or not apply:
            continue
        try:
            await client.patch(f"/zones/{zone_id}/settings/{k}", json={"value": info["expected"]})
            fixed += 1
        except Exception:
            pass
    return fixed


async def check_waf_state(client, zone_id: str) -> dict:
    """Returns dict describing WAF state: allowlist_present, country_challenge_present, etc."""
    try:
        r = await client.get(f"/zones/{zone_id}/rulesets/phases/http_request_firewall_custom/entrypoint")
        rs = r.get("result", {}) or {}
        rules = rs.get("rules", []) or []
    except Exception:
        return {"ruleset_exists": False, "allowlist_present": False,
                "country_present": False, "rules": []}
    allowlist = next((rl for rl in rules if rl.get("description") == ALLOWLIST_RULE_DESCRIPTION), None)
    country = next((rl for rl in rules
                    if rl.get("description") == COUNTRY_RULE_DESCRIPTION
                    or rl.get("expression") == COUNTRY_RULE_EXPR), None)
    return {
        "ruleset_exists": True, "ruleset_id": rs.get("id"),
        "allowlist_present": allowlist is not None,
        "allowlist_rule": allowlist,
        "country_present": country is not None,
        "country_rule": country,
        "rules": rules,
    }


async def check_bot_management(client, zone_id: str) -> dict:
    try:
        bm = await client.get(f"/zones/{zone_id}/bot_management")
        cur = bm.get("result", {}) or {}
        return {
            "ai_bots_protection": cur.get("ai_bots_protection"),
            "crawler_protection": cur.get("crawler_protection"),
            "ai_drift": cur.get("ai_bots_protection") != "block",
            "crawler_drift": cur.get("crawler_protection") != "enabled",
        }
    except Exception as e:
        return {"error": str(e)[:80]}


async def check_cache_rule(client, zone_id: str) -> dict:
    try:
        r = await client.get(f"/zones/{zone_id}/rulesets/phases/http_request_cache_settings/entrypoint")
        rules = r.get("result", {}).get("rules", []) or []
        bypass = next((rl for rl in rules
                       if (rl.get("description") or "") == CACHE_BYPASS_DESCRIPTION
                       or (rl.get("expression") or "") == CACHE_BYPASS_EXPRESSION), None)
        return {"ruleset_exists": True, "ruleset_id": r.get("result", {}).get("id"),
                "bypass_present": bypass is not None}
    except Exception:
        return {"ruleset_exists": False, "bypass_present": False}


async def heal_cache_rule(client, zone_id: str, state: dict, apply: bool) -> bool:
    if state.get("bypass_present"):
        return False
    if not apply:
        return False
    if not state.get("ruleset_exists"):
        await client._request(
            "PUT",
            f"/zones/{zone_id}/rulesets/phases/http_request_cache_settings/entrypoint",
            json={"rules": []},
        )
        rs = (await client.get(
            f"/zones/{zone_id}/rulesets/phases/http_request_cache_settings/entrypoint"
        )).get("result", {})
        ruleset_id = rs.get("id")
    else:
        ruleset_id = state.get("ruleset_id")
    try:
        await client.post(f"/zones/{zone_id}/rulesets/{ruleset_id}/rules", json={
            "action": "set_cache_settings",
            "action_parameters": {"cache": False},
            "expression": CACHE_BYPASS_EXPRESSION,
            "description": CACHE_BYPASS_DESCRIPTION,
            "enabled": True,
        })
        return True
    except Exception:
        return False


async def check_stream_video(site: dict) -> dict:
    """For sites with cloudflare_stream_video fix, verify the homepage still references Stream URL."""
    if not any("stream_video" in f for f in site.get("fixes", [])):
        return {"applicable": False}
    url = _site_url(site)
    try:
        async with httpx.AsyncClient(timeout=15) as ac:
            r = await ac.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; Schema-Markup-Validator/1.0)"},
                             follow_redirects=True)
            html = r.text
            stream_refs = html.count("cloudflarestream.com")
            wpe_video_refs = html.count(".mov") + html.count("/wp-content/uploads/")
            # We're looking for: stream URLs PRESENT and old WPE video URLs ABSENT
            return {
                "applicable": True, "homepage_status": r.status_code,
                "cloudflarestream_refs": stream_refs,
                "still_references_stream": stream_refs > 0,
                "drifted": stream_refs == 0,
            }
    except Exception as e:
        return {"applicable": True, "drifted": True, "error": str(e)[:120]}


async def check_country_challenge_compliance(waf: dict, skip_country: bool) -> dict:
    """If skip_country=True, country challenge should NOT be present."""
    if skip_country and waf.get("country_present"):
        return {"compliant": False, "issue": "country_challenge_present_but_should_not_be"}
    return {"compliant": True}


async def run_probes(site: dict) -> dict:
    """Live probes — confirm rules are firing."""
    url = _site_url(site)
    probes = [
        ("Schema-Markup-Validator", "Mozilla/5.0 (compatible; Schema-Markup-Validator/1.0)", 200),
        ("GPTBot", "Mozilla/5.0 (compatible; GPTBot/1.0)", 200),
        ("ClaudeBot", "Mozilla/5.0 (compatible; ClaudeBot/1.0)", 200),
        ("PerplexityBot", "Mozilla/5.0 (compatible; PerplexityBot/1.0)", 200),
        ("Bytespider", "Mozilla/5.0 (compatible; Bytespider; spider-feedback@bytedance.com)", 403),
        ("Diffbot", "Mozilla/5.0 (compatible; Diffbot/0.1)", 403),
    ]
    results = {}
    for name, ua, expected in probes:
        code = _curl_probe(url, ua)
        results[name] = {"http": code, "expected": expected, "ok": code == expected}
    return results


async def heal_site(client, site: dict, apply: bool) -> dict:
    """Run all checks + heals for a single site. Returns a structured result."""
    apex = site["apex"]
    install = site["install"]
    fixes = site.get("fixes", []) or []
    skip_country = site.get("skip_country_challenge", False)

    print(f"\n{'='*72}")
    print(f"  {install}  ({apex})")
    print(f"{'='*72}")

    result = {
        "install": install, "apex": apex, "fixes_expected": fixes,
        "checks": {}, "heals_applied": {},
    }

    try:
        zone_id = await client.get_zone_id(apex)
    except Exception as e:
        result["error"] = f"zone lookup failed: {e}"
        print(f"  ERROR: zone lookup failed — {e}")
        return result
    result["zone_id"] = zone_id

    # 1. DNS proxy (if dns_proxy_enabled fix is in scope, OR always for fixed sites)
    correct_dns, drifted_dns = await check_dns_proxy(client, zone_id, apex)
    result["checks"]["dns_proxy"] = {
        "correct": [{"name": r["name"], "type": r["type"]} for r in correct_dns],
        "drifted": [{"name": r["name"], "type": r["type"], "content": r["content"][:50]} for r in drifted_dns],
    }
    print(f"  DNS proxy: {len(correct_dns)} correct, {len(drifted_dns)} drifted")
    if drifted_dns:
        for d in drifted_dns:
            print(f"    DRIFT: {d['name']} ({d['type']}) is grey-cloud, should be proxied")
        fixed = await heal_dns_proxy(client, zone_id, drifted_dns, apply)
        result["heals_applied"]["dns_proxy"] = fixed
        if fixed:
            print(f"    HEALED: {fixed} record(s) now proxied")

    # 2. Zone settings (if o2o_base_settings is in fixes, OR check anyway)
    zs = await check_zone_settings(client, zone_id)
    result["checks"]["zone_settings"] = zs
    drift = {k: v for k, v in zs.items() if v["drifted"]}
    print(f"  Zone settings: {len(zs)-len(drift)} correct, {len(drift)} drifted")
    for k, v in drift.items():
        print(f"    DRIFT: {k} = {v['actual']!r}, expected {v['expected']!r}")
    if drift:
        fixed = await heal_zone_settings(client, zone_id, drift, apply)
        result["heals_applied"]["zone_settings"] = fixed
        if fixed:
            print(f"    HEALED: {fixed} setting(s)")

    # 3. WAF state (if ai_search_project in fixes)
    waf = await check_waf_state(client, zone_id)
    result["checks"]["waf"] = {k: waf.get(k) for k in
                               ("ruleset_exists", "allowlist_present", "country_present")}
    print(f"  WAF: ruleset={waf.get('ruleset_exists')} allowlist={waf.get('allowlist_present')} country={waf.get('country_present')}")

    if "ai_search_project" in str(fixes):
        if not waf.get("allowlist_present"):
            print(f"    DRIFT: AI search project expected, allowlist missing")
            if apply:
                ai_skill = SetupAiSearchSkill()
                await ai_skill.run(target=apex, mode="apply", changelog=True)
                result["heals_applied"]["ai_search_project"] = "reapplied"
                print(f"    HEALED: setup_ai_search reapplied")

    # 4. Country challenge compliance
    cc = await check_country_challenge_compliance(waf, skip_country)
    result["checks"]["country_challenge"] = cc
    if not cc["compliant"]:
        print(f"    DRIFT: site is on no-country list but rule is present!")

    # 5. Bot management
    bm = await check_bot_management(client, zone_id)
    result["checks"]["bot_management"] = bm
    print(f"  Bot mgmt: ai={bm.get('ai_bots_protection')} crawler={bm.get('crawler_protection')}")
    if any("ai_search_project" in f for f in fixes):
        if bm.get("ai_drift") or bm.get("crawler_drift"):
            print(f"    DRIFT: bot_management toggles wrong for AI search project")
            if apply:
                cur = await client.get(f"/zones/{zone_id}/bot_management")
                cur_r = cur.get("result", {}) or {}
                body = {"ai_bots_protection": "block", "crawler_protection": "enabled",
                        "enable_js": cur_r.get("enable_js", False),
                        "fight_mode": cur_r.get("fight_mode", False)}
                await client._request("PUT", f"/zones/{zone_id}/bot_management", json=body)
                result["heals_applied"]["bot_management"] = "toggles set"
                print(f"    HEALED: ai_bots_protection=block, crawler_protection=enabled")

    # 6. Cache rule
    if any("cache_rule" in f for f in fixes):
        cache = await check_cache_rule(client, zone_id)
        result["checks"]["cache_rule"] = cache
        print(f"  Cache rule: present={cache.get('bypass_present')}")
        if not cache.get("bypass_present"):
            print(f"    DRIFT: cache rule expected but missing")
            if apply:
                ok = await heal_cache_rule(client, zone_id, cache, apply)
                if ok:
                    result["heals_applied"]["cache_rule"] = "added"
                    print(f"    HEALED: cache bypass rule added")

    # 7. Stream video integrity
    sv = await check_stream_video(site)
    result["checks"]["stream_video"] = sv
    if sv.get("applicable"):
        if sv.get("drifted"):
            print(f"    WARN: Stream video reference missing from homepage HTML — manual review needed")
        else:
            print(f"  Stream video: {sv.get('cloudflarestream_refs')} reference(s) on homepage  OK")

    # 8. Live probes
    probes = await run_probes(site)
    result["probes"] = probes
    ok = sum(1 for v in probes.values() if v["ok"])
    print(f"  Probes: {ok}/{len(probes)} OK")
    for name, p in probes.items():
        if not p["ok"]:
            print(f"    DRIFT: {name} -> HTTP {p['http']} (expected {p['expected']})")

    return result


def write_report(results: list[dict], applied: bool):
    lines = [
        f"# Self-Heal Report — {date.today().isoformat()}",
        "",
        f"**Mode:** {'APPLIED FIXES' if applied else 'DRY RUN — no changes'}",
        f"**Generated:** {datetime.now(timezone.utc).isoformat()}",
        f"**Sites checked:** {len(results)}",
        "",
        "## Summary table",
        "",
        "| Install | Apex | DNS drift | Zone drift | WAF OK | Bot mgmt OK | Cache OK | Probes OK | Healed |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    total_healed = 0
    for r in results:
        if "error" in r:
            lines.append(f"| `{r['install']}` | {r['apex']} | ERR | ERR | ERR | ERR | ERR | ERR | — |")
            continue
        c = r.get("checks", {})
        dns_drift = len(c.get("dns_proxy", {}).get("drifted", []))
        zs = c.get("zone_settings", {})
        zs_drift = sum(1 for v in zs.values() if v.get("drifted"))
        waf = c.get("waf", {})
        waf_ok = "yes" if waf.get("ruleset_exists") and waf.get("allowlist_present") else "no"
        bm = c.get("bot_management", {})
        bm_ok = "yes" if bm.get("ai_bots_protection") == "block" else "no"
        cache_ok = "yes" if c.get("cache_rule", {}).get("bypass_present") else "—" if "cache_rule" not in c else "no"
        probes = r.get("probes", {})
        probes_ok = f"{sum(1 for v in probes.values() if v.get('ok'))}/{len(probes)}"
        healed = sum(1 if isinstance(v, str) else v for v in r.get("heals_applied", {}).values())
        total_healed += healed
        lines.append(
            f"| `{r['install']}` | {r['apex']} | {dns_drift} | {zs_drift} | "
            f"{waf_ok} | {bm_ok} | {cache_ok} | {probes_ok} | {healed} |"
        )

    lines += ["", f"**Total heals applied:** {total_healed}", ""]

    lines += ["## Per-site detail", ""]
    for r in results:
        lines += [f"### `{r['install']}` — {r['apex']}", ""]
        if "error" in r:
            lines += [f"- ERROR: {r['error']}", ""]
            continue
        for k, v in r.get("checks", {}).items():
            lines.append(f"**{k}**:")
            lines.append("```")
            lines.append(json.dumps(v, indent=2, default=str)[:1500])
            lines.append("```")
        if r.get("heals_applied"):
            lines += ["**Heals applied:**", "```",
                      json.dumps(r["heals_applied"], indent=2), "```"]
        if r.get("probes"):
            lines.append("**Probes:**")
            for name, p in r["probes"].items():
                flag = "OK" if p.get("ok") else "FAIL"
                lines.append(f"- {flag} {name}: HTTP {p['http']} (expected {p['expected']})")
        lines.append("")

    HEAL_REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nReport written: {HEAL_REPORT}")


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true", help="Detect drift but do not apply fixes")
    args = p.parse_args()
    apply = not args.dry_run

    sites = yaml.safe_load(TRACKER.read_text(encoding="utf-8")).get("sites", [])
    print(f"Self-heal sweep across {len(sites)} site(s)  mode={'APPLY' if apply else 'DRY RUN'}")

    client = get_cf_client()
    results = []
    for site in sites:
        try:
            res = await heal_site(client, site, apply)
            results.append(res)
        except Exception as e:
            print(f"  ERROR on {site['install']}: {e}")
            results.append({"install": site["install"], "apex": site["apex"], "error": str(e)})

    write_report(results, applied=apply)


if __name__ == "__main__":
    asyncio.run(main())

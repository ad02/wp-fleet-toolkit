"""On-demand monitoring for sites fixed under the bandwidth audit project.

Pulls WPE bandwidth/visits via API, runs bot probes via curl, writes a
dated snapshot, and regenerates the human-readable status report.

Read-only on CF/WPE. No state changes. Safe to run on-demand any time.

Usage:
    python scripts/monitor_fixed_sites.py            # capture today's snapshot + report
    python scripts/monitor_fixed_sites.py --probes   # also run bot probes (slower)
    python scripts/monitor_fixed_sites.py --report   # just regenerate the report from existing snapshots
"""
from __future__ import annotations
import argparse, asyncio, base64, json, os, ssl, subprocess, sys
import urllib.request, urllib.error
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

import yaml

MONITOR_DIR = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30" / "monitoring"
TRACKER = MONITOR_DIR / "fixed-sites.yml"
SNAPSHOTS_DIR = MONITOR_DIR / "snapshots"
PROBES_DIR = MONITOR_DIR / "probes"
REPORT = MONITOR_DIR / "report.md"

WPE_USER = os.environ.get("WPE_API_USER", "")
WPE_PW = os.environ.get("WPE_API_PASSWORD", "")
WPE_AUTH = base64.b64encode(f"{WPE_USER}:{WPE_PW}".encode()).decode()
SSL_CTX = ssl.create_default_context()

PROBE_BOTS = [
    ("Browser",     "Mozilla/5.0 (Windows NT 10.0) Chrome/120.0",                                            200),
    ("GPTBot",      "Mozilla/5.0 (compatible; GPTBot/1.0; +https://openai.com/gptbot)",                       200),
    ("ClaudeBot",   "Mozilla/5.0 (compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",                      200),
    ("PerplexityBot", "Mozilla/5.0 (compatible; PerplexityBot/1.0)",                                           200),
    ("Bytespider",  "Mozilla/5.0 (compatible; Bytespider; spider-feedback@bytedance.com)",                    403),
    ("Diffbot",     "Mozilla/5.0 (compatible; Diffbot/0.1)",                                                  403),
    ("Amazonbot",   "Mozilla/5.0 (compatible; Amazonbot/0.1; +https://developer.amazon.com/support/amazonbot)", 403),
]


def _wpe_get(path: str) -> dict | None:
    """GET /v1/{path} on WPE API. Returns parsed JSON or None on error."""
    url = f"https://api.wpengineapi.com/v1{path}"
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {WPE_AUTH}"})
    try:
        with urllib.request.urlopen(req, context=SSL_CTX, timeout=30) as r:
            return json.loads(r.read())
    except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError) as e:
        print(f"  WPE API error on {path}: {e}", file=sys.stderr)
        return None


_INSTALL_INDEX_CACHE: dict[str, dict] | None = None  # name -> {id, account_id, primary_domain}


def _build_install_index() -> dict[str, dict]:
    """One-time paginated /installs scan to build name → metadata map."""
    global _INSTALL_INDEX_CACHE
    if _INSTALL_INDEX_CACHE is not None:
        return _INSTALL_INDEX_CACHE
    out, offset = {}, 0
    while True:
        data = _wpe_get(f"/installs?limit=100&offset={offset}")
        if not data:
            break
        for inst in data.get("results", []):
            name = inst.get("name")
            if name:
                out[name] = {
                    "id": inst.get("id"),
                    "account_id": inst.get("account", {}).get("id"),
                    "primary_domain": inst.get("primary_domain"),
                    "cname": inst.get("cname"),
                }
        if offset + 100 >= data.get("count", 0):
            break
        offset += 100
    _INSTALL_INDEX_CACHE = out
    return out


def _wpe_install_usage(install_id: str) -> dict | None:
    """Per-install usage with daily metrics + 30-day rollup."""
    return _wpe_get(f"/installs/{install_id}/usage")


def _curl_probe(domain: str, ua: str, timeout: int = 12) -> int:
    """Returns HTTP status code, or 0 on error.
    Uses shell=True to work around a curl error 43 quirk on Windows
    when invoked via subprocess with arg-list. UA strings here are hardcoded
    constants (PROBE_BOTS) — no shell injection surface."""
    null = "NUL" if os.name == "nt" else "/dev/null"
    safe_ua = ua.replace('"', '\\"')
    safe_url = domain.replace('"', '\\"')
    cmd = (f'curl -s -o {null} -w "%{{http_code}}" -I '
           f'-A "{safe_ua}" -L --max-time {timeout} "{safe_url}"')
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout + 5, shell=True)
        out = (r.stdout or "").strip()
        return int(out) if out.isdigit() else 0
    except Exception:
        return 0


def _load_tracker() -> list[dict]:
    return yaml.safe_load(TRACKER.read_text(encoding="utf-8")).get("sites", [])


def _site_url(site: dict) -> str:
    apex = site["apex"]
    return f"https://www.{apex}/" if site.get("www", True) else f"https://{apex}/"


def capture_snapshot(run_probes: bool = False) -> Path:
    today = date.today().isoformat()
    sites = _load_tracker()
    print(f"Capturing snapshot for {len(sites)} fixed site(s) — {today}")
    snapshot = {
        "date": today,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "fixed_sites": [],
    }
    for site in sites:
        install = site["install"]
        print(f"  - {install} ({site['apex']})", end="", flush=True)
        entry = {**site, "metrics": None, "probes": None}

        # WPE metrics via /installs/{id}/usage — handles pagination-blocked installs
        idx = _build_install_index()
        meta = idx.get(install) or {}
        install_id = meta.get("id")
        if install_id:
            usage = _wpe_install_usage(install_id)
            if usage and usage.get("metrics_rollup"):
                rollup = usage["metrics_rollup"]
                bw_bytes = int((rollup.get("network_total_bytes") or {}).get("sum", 0) or 0)
                visits = int((rollup.get("billable_visits") or {}).get("sum", 0) or 0)
                total_visits = int((rollup.get("visit_count") or {}).get("sum", 0) or 0)
                storage_file = int(((rollup.get("storage_file_bytes") or {}).get("latest") or {}).get("value", 0) or 0)
                storage_db = int(((rollup.get("storage_database_bytes") or {}).get("latest") or {}).get("value", 0) or 0)
                storage = storage_file + storage_db
                origin_bytes = int((rollup.get("network_origin_bytes") or {}).get("sum", 0) or 0)
                cdn_bytes = int((rollup.get("network_cdn_bytes") or {}).get("sum", 0) or 0)
                mb_per_visit = (bw_bytes / 1e6 / visits) if visits else 0
                entry["metrics"] = {
                    "install_id": install_id,
                    "account_id": meta.get("account_id"),
                    "primary_domain": meta.get("primary_domain"),
                    "bandwidth_bytes_30d": bw_bytes,
                    "bandwidth_gb_30d": round(bw_bytes / 1e9, 2),
                    "origin_bytes_30d": origin_bytes,
                    "origin_gb_30d": round(origin_bytes / 1e9, 2),
                    "cdn_bytes_30d": cdn_bytes,
                    "cdn_gb_30d": round(cdn_bytes / 1e9, 2),
                    "billable_visits_30d": visits,
                    "total_visits_30d": total_visits,
                    "storage_bytes": storage,
                    "storage_gb": round(storage / 1e9, 2),
                    "mb_per_visit": round(mb_per_visit, 1),
                }
                print(f" bw={entry['metrics']['bandwidth_gb_30d']}GB visits={visits:,} mb/v={entry['metrics']['mb_per_visit']}", end="")

        # Bot probes (optional — slower)
        if run_probes:
            url = _site_url(site)
            probes = {}
            for label, ua, expected in PROBE_BOTS:
                code = _curl_probe(url, ua)
                probes[label] = {"http": code, "expected": expected, "ok": code == expected}
            entry["probes"] = probes
            ok_count = sum(1 for v in probes.values() if v["ok"])
            print(f" probes={ok_count}/{len(probes)}", end="")

        snapshot["fixed_sites"].append(entry)
        print()  # newline

    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    out = SNAPSHOTS_DIR / f"{today}.json"
    out.write_text(json.dumps(snapshot, indent=2, default=str))
    print(f"\nSaved snapshot: {out}")
    return out


def generate_report():
    """Compose monitoring/report.md from all snapshots."""
    snapshots = sorted(SNAPSHOTS_DIR.glob("*.json"))
    if not snapshots:
        print("No snapshots found. Run with no args first to capture today.")
        return

    sites = _load_tracker()
    site_keys = [s["install"] for s in sites]

    # Map install -> series of (date, metrics, probes)
    series: dict[str, list[dict]] = {k: [] for k in site_keys}
    for snap_path in snapshots:
        snap = json.loads(snap_path.read_text())
        for entry in snap.get("fixed_sites", []):
            inst = entry["install"]
            if inst in series:
                series[inst].append({
                    "date": snap["date"],
                    "metrics": entry.get("metrics"),
                    "probes": entry.get("probes"),
                })

    lines = [
        f"# Fleet Bandwidth Audit — Monitoring Report",
        "",
        f"**Generated:** {datetime.now(timezone.utc).isoformat()}",
        f"**Snapshots:** {len(snapshots)} (oldest: {snapshots[0].stem} → latest: {snapshots[-1].stem})",
        f"**Sites tracked:** {len(sites)}",
        "",
        "## Summary",
        "",
        "| Install | Apex | Fix date | Pre-fix BW | Latest BW | Δ | Pre-fix MB/v | Latest MB/v | Δ MB/v |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for site in sites:
        inst = site["install"]
        runs = series.get(inst, [])
        latest = next((r for r in reversed(runs) if r.get("metrics")), None)
        pre_bw = site.get("pre_fix_bandwidth_gb_30d", "?")
        pre_mbv = site.get("pre_fix_mb_per_visit", "?")
        if latest and latest["metrics"]:
            cur_bw = latest["metrics"]["bandwidth_gb_30d"]
            cur_mbv = latest["metrics"]["mb_per_visit"]
            try:
                d_bw = round(cur_bw - float(pre_bw), 1)
                d_mbv = round(cur_mbv - float(pre_mbv), 1)
            except (TypeError, ValueError):
                d_bw = d_mbv = "?"
            lines.append(
                f"| `{inst}` | {site['apex']} | {site['fix_date']} | {pre_bw} | {cur_bw} | "
                f"{d_bw} | {pre_mbv} | {cur_mbv} | {d_mbv} |"
            )
        else:
            lines.append(
                f"| `{inst}` | {site['apex']} | {site['fix_date']} | {pre_bw} | _no data_ | "
                f"— | {pre_mbv} | _no data_ | — |"
            )

    lines += ["", "## Per-site daily series", ""]
    for site in sites:
        inst = site["install"]
        lines += [f"### `{inst}` — {site['apex']}", ""]
        runs = series.get(inst, [])
        if not runs:
            lines += ["_No snapshot data._", ""]
            continue
        lines += [
            "| Date | Bandwidth GB | Billable Visits | MB/Visit | Probes OK |",
            "| --- | --- | --- | --- | --- |",
        ]
        for r in runs:
            m = r.get("metrics") or {}
            p = r.get("probes") or {}
            probe_ok = sum(1 for v in p.values() if v.get("ok")) if p else "—"
            probe_total = len(p) if p else "—"
            probe_str = f"{probe_ok}/{probe_total}" if p else "—"
            lines.append(
                f"| {r['date']} | {m.get('bandwidth_gb_30d', '—')} | "
                f"{m.get('billable_visits_30d', '—')} | {m.get('mb_per_visit', '—')} | {probe_str} |"
            )
        # Probe drift detection
        last_probes = next((r["probes"] for r in reversed(runs) if r.get("probes")), None)
        if last_probes:
            failures = [k for k, v in last_probes.items() if not v.get("ok")]
            if failures:
                lines.append("")
                lines.append(f"⚠️ **Probe drift on last run:** {', '.join(failures)} returned unexpected codes.")
        lines.append("")

    lines += [
        "## Notes",
        "",
        "- WPE bandwidth metric updates daily but lags 24-48h. Expect 2-3 days before any fix shows in the chart.",
        "- WPE billing_period bandwidth is the current billing-cycle running total (not a 30d trailing window). Compare points within the same billing cycle.",
        "- Probe `200` for allowlisted UAs (GPTBot/ClaudeBot/PerplexityBot/Browser) and `403` for unknown bots (Bytespider/Diffbot/Amazonbot) is the desired pattern. Diffbot and Amazonbot may slip through CF's curated list — known gap.",
        "- If a fix worked, expect MB/visit to drop sharply while billable_visits stays roughly flat. Bandwidth will follow.",
        "- If MB/visit barely changes, the fix didn't take effect — investigate cache, WP override, or rule propagation.",
    ]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nReport written: {REPORT}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--probes", action="store_true", help="Also run bot probes (slower)")
    p.add_argument("--report", action="store_true", help="Just regenerate report from existing snapshots")
    args = p.parse_args()

    if args.report:
        generate_report()
        return

    capture_snapshot(run_probes=args.probes)
    generate_report()


if __name__ == "__main__":
    main()

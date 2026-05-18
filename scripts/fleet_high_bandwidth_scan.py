"""Fleet-wide WPE bandwidth scan — finds the highest-bandwidth installs
across all 6 WPE accounts via live API, flags likely bot-impacted ones,
and excludes installs we've already fixed.

Read-only. Output: ranked CSV + markdown.
"""
from __future__ import annotations
import asyncio, base64, csv, json, os, ssl, sys
import urllib.request, urllib.error
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

import yaml

ACCOUNTS_PATH = ROOT / "data" / "accounts.json"
TRACKER = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30" / "monitoring" / "fixed-sites.yml"
OUT_DIR = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30"
TODAY = date.today().isoformat()
OUT_CSV = OUT_DIR / f"high-bandwidth-candidates-{TODAY}.csv"
OUT_MD = OUT_DIR / f"high-bandwidth-candidates-{TODAY}.md"

WPE_USER = os.environ["WPE_API_USER"]
WPE_PW = os.environ["WPE_API_PASSWORD"]
WPE_AUTH = base64.b64encode(f"{WPE_USER}:{WPE_PW}".encode()).decode()
SSL_CTX = ssl.create_default_context()


def _wpe_get(path: str) -> dict:
    url = f"https://api.wpengineapi.com/v1{path}"
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {WPE_AUTH}"})
    with urllib.request.urlopen(req, context=SSL_CTX, timeout=60) as r:
        return json.loads(r.read())


def _build_install_index() -> dict[str, dict]:
    """Paginated /installs scan — name → {id, account_id, primary_domain}."""
    out, offset = {}, 0
    while True:
        data = _wpe_get(f"/installs?limit=100&offset={offset}")
        for inst in data.get("results", []):
            name = inst.get("name")
            if name:
                out[name] = {
                    "id": inst.get("id"),
                    "account_id": inst.get("account", {}).get("id"),
                    "primary_domain": inst.get("primary_domain") or "",
                    "environment": inst.get("environment") or "",
                    "status": inst.get("status") or "",
                }
        if offset + 100 >= data.get("count", 0):
            break
        offset += 100
    return out


def _account_usage(account_id: str) -> list[dict]:
    """Paginated /accounts/{id}/usage — returns list of environment_metrics."""
    envs, token = [], ""
    while True:
        path = f"/accounts/{account_id}/usage"
        if token:
            path += f"?next_page_token={token}"
        data = _wpe_get(path)
        envs.extend(data.get("environment_metrics", []))
        token = data.get("next_page_token", "")
        if not token:
            break
    return envs


def _install_usage(install_id: str) -> dict | None:
    """Per-install /installs/{id}/usage — fallback when env not in account-level pagination."""
    try:
        return _wpe_get(f"/installs/{install_id}/usage")
    except urllib.error.HTTPError:
        return None


def _safe_int(v) -> int:
    try:
        return int(v or 0)
    except (ValueError, TypeError):
        return 0


def _classify(mb_per_visit: float, bw_gb: float) -> str:
    """Classification per the bandwidth audit standard."""
    if bw_gb < 5:
        return "LOW_TRAFFIC"
    if mb_per_visit > 200:
        return "EXTREME_BOT"     # >200 MB/visit — almost entirely bots
    if mb_per_visit > 70:
        return "SEVERELY_BOT"    # >70 MB/visit
    if mb_per_visit > 30:
        return "BOT_IMPACTED"    # 30-70 MB/visit
    if mb_per_visit > 15:
        return "HEAVY_MEDIA"     # 15-30 MB/visit
    return "NORMAL"


def main():
    print("Loading account list...")
    accounts = json.loads(ACCOUNTS_PATH.read_text())["wpengine"]
    acc_id_to_name = {v["id"]: k for k, v in accounts.items()}
    print(f"  {len(accounts)} accounts")

    print("\nBuilding install index (1 call paginated)...")
    install_index = _build_install_index()
    print(f"  {len(install_index)} installs across all accounts")

    print("\nLoading already-fixed tracker...")
    fixed = set()
    if TRACKER.exists():
        sites = yaml.safe_load(TRACKER.read_text(encoding="utf-8")).get("sites", []) or []
        fixed = {s["install"] for s in sites}
    print(f"  {len(fixed)} sites already fixed: {', '.join(sorted(fixed))}")

    print("\nPulling per-account usage (paginated)...")
    by_install: dict[str, dict] = {}
    for acc_name, acc in accounts.items():
        print(f"  {acc_name} ({acc['id'][:8]}...)", end="", flush=True)
        envs = _account_usage(acc["id"])
        for env in envs:
            name = env.get("environment_name")
            if not name:
                continue
            rollup = env.get("metrics_rollup") or {}
            bw_bytes = _safe_int((rollup.get("network_total_bytes") or {}).get("sum"))
            visits = _safe_int((rollup.get("billable_visits") or {}).get("sum"))
            total_visits = _safe_int((rollup.get("visit_count") or {}).get("sum"))
            origin_bytes = _safe_int((rollup.get("network_origin_bytes") or {}).get("sum"))
            cdn_bytes = _safe_int((rollup.get("network_cdn_bytes") or {}).get("sum"))
            request_origin = _safe_int((rollup.get("request_origin_count") or {}).get("sum"))
            storage_file = _safe_int(((rollup.get("storage_file_bytes") or {}).get("latest") or {}).get("value"))
            storage_db = _safe_int(((rollup.get("storage_database_bytes") or {}).get("latest") or {}).get("value"))
            by_install[name] = {
                "install": name, "account": acc_name,
                "bandwidth_gb_30d": round(bw_bytes / 1e9, 2),
                "origin_gb_30d": round(origin_bytes / 1e9, 2),
                "cdn_gb_30d": round(cdn_bytes / 1e9, 2),
                "billable_visits_30d": visits,
                "total_visits_30d": total_visits,
                "request_origin_count_30d": request_origin,
                "mb_per_visit": round(bw_bytes / 1e6 / visits, 1) if visits else 0,
                "storage_gb": round((storage_file + storage_db) / 1e9, 2),
            }
        print(f" -> {len(envs)} envs (total mapped: {len(by_install)})")

    print("\nEnriching with primary domain...")
    for name, row in by_install.items():
        meta = install_index.get(name) or {}
        row["primary_domain"] = meta.get("primary_domain") or ""
        row["install_id"] = meta.get("id") or ""
        row["environment"] = meta.get("environment") or ""
        row["status"] = meta.get("status") or ""
        row["already_fixed"] = name in fixed
        row["classification"] = _classify(row["mb_per_visit"], row["bandwidth_gb_30d"])

    print("\nClassification summary (all envs):")
    by_class = {}
    for r in by_install.values():
        by_class[r["classification"]] = by_class.get(r["classification"], 0) + 1
    for c in ("EXTREME_BOT", "SEVERELY_BOT", "BOT_IMPACTED", "HEAVY_MEDIA", "NORMAL", "LOW_TRAFFIC"):
        print(f"  {c:20s} {by_class.get(c, 0)}")

    # Filter to candidates: production environments not yet fixed, > 5 GB bandwidth
    candidates = [r for r in by_install.values()
                  if r["environment"] == "production"
                  and r["status"] == "active"
                  and not r["already_fixed"]
                  and r["bandwidth_gb_30d"] >= 5]

    # Sort by bandwidth (raw GB) — what they're actually paying for
    candidates_by_bw = sorted(candidates, key=lambda r: -r["bandwidth_gb_30d"])
    candidates_by_mbv = sorted(candidates, key=lambda r: -r["mb_per_visit"])

    # Combined score: rank-sum of (bw rank + bot-ratio rank)
    bw_rank = {r["install"]: i for i, r in enumerate(candidates_by_bw)}
    mbv_rank = {r["install"]: i for i, r in enumerate(candidates_by_mbv)}
    for r in candidates:
        r["bw_rank"] = bw_rank[r["install"]]
        r["mbv_rank"] = mbv_rank[r["install"]]
        r["combined_score"] = r["bw_rank"] + r["mbv_rank"]
    candidates_by_combined = sorted(candidates, key=lambda r: r["combined_score"])

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["combined_score", "install", "account", "primary_domain",
                  "bandwidth_gb_30d", "billable_visits_30d", "mb_per_visit",
                  "classification", "origin_gb_30d", "cdn_gb_30d",
                  "request_origin_count_30d", "storage_gb",
                  "bw_rank", "mbv_rank"]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        w.writerows(candidates_by_combined)

    # Markdown summary
    md = [
        f"# Fleet High-Bandwidth Scan — {TODAY}",
        "",
        f"**Total candidates:** {len(candidates)} (production, active, not yet fixed, ≥5 GB/30d)",
        f"**Total bandwidth across candidates:** {sum(r['bandwidth_gb_30d'] for r in candidates):,.0f} GB/30d",
        "",
        "## Top 25 by combined priority (bandwidth × bot-ratio)",
        "",
        "Combined score = rank-sum of (bandwidth rank + MB/visit rank). Lower = higher priority.",
        "",
        "| # | Install | Account | Domain | BW GB | Billable | MB/v | Class |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, r in enumerate(candidates_by_combined[:25], 1):
        md.append(
            f"| {i} | `{r['install']}` | {r['account']} | {r['primary_domain'][:40]} | "
            f"{r['bandwidth_gb_30d']:,.1f} | {r['billable_visits_30d']:,} | "
            f"{r['mb_per_visit']:,.1f} | {r['classification']} |"
        )

    md += ["", "## Top 15 by raw bandwidth", "",
           "| # | Install | Account | BW GB | MB/v | Class |",
           "| --- | --- | --- | --- | --- | --- |"]
    for i, r in enumerate(candidates_by_bw[:15], 1):
        md.append(f"| {i} | `{r['install']}` | {r['account']} | {r['bandwidth_gb_30d']:,.1f} | "
                  f"{r['mb_per_visit']:,.1f} | {r['classification']} |")

    md += ["", "## Top 15 by MB/visit (bot suspicion)", "",
           "| # | Install | Account | BW GB | Visits | MB/v | Class |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for i, r in enumerate(candidates_by_mbv[:15], 1):
        md.append(f"| {i} | `{r['install']}` | {r['account']} | {r['bandwidth_gb_30d']:,.1f} | "
                  f"{r['billable_visits_30d']:,} | {r['mb_per_visit']:,.1f} | {r['classification']} |")

    # Account-level rollup — connects to the WPE consolidation goal
    md += ["", "## Account-level rollup (informs consolidation decision)", "",
           "Total bandwidth + count of bot-impacted sites per account. Lower bandwidth + fewer ",
           "bot-impacted sites = easier to absorb if that account is the consolidation target, OR ",
           "smaller cleanup burden if that account becomes a survivor.",
           "",
           "| Account | All-prod BW GB | Candidates ≥5GB | EXTREME | SEVERELY | BOT_IMP | HEAVY |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    acc_rollup: dict[str, dict] = {}
    for r in by_install.values():
        if r["environment"] != "production" or r["status"] != "active":
            continue
        a = r["account"]
        ar = acc_rollup.setdefault(a, {"bw": 0.0, "cands": 0, "EXTREME_BOT": 0,
                                       "SEVERELY_BOT": 0, "BOT_IMPACTED": 0, "HEAVY_MEDIA": 0})
        ar["bw"] += r["bandwidth_gb_30d"]
        if r["bandwidth_gb_30d"] >= 5 and not r["already_fixed"]:
            ar["cands"] += 1
        if r["classification"] in ar:
            ar[r["classification"]] += 1
    for a in sorted(acc_rollup):
        ar = acc_rollup[a]
        md.append(f"| `{a}` | {ar['bw']:,.1f} | {ar['cands']} | {ar['EXTREME_BOT']} | "
                  f"{ar['SEVERELY_BOT']} | {ar['BOT_IMPACTED']} | {ar['HEAVY_MEDIA']} |")

    md += ["", "## Already-fixed sites (excluded)", "",
           "These are tracked in `monitoring/fixed-sites.yml` and excluded from the candidate list:", ""]
    for f in sorted(fixed):
        md.append(f"- `{f}`")

    md += ["", "## Notes", "",
           "- **EXTREME_BOT** (>200 MB/visit): site is almost entirely bot traffic. Massive savings potential.",
           "- **SEVERELY_BOT** (>70 MB/visit): bot-driven, urgent.",
           "- **BOT_IMPACTED** (30-70): bot-impacted, fix recommended.",
           "- **HEAVY_MEDIA** (15-30): real-traffic media bloat OR moderate bot impact.",
           "- Combined score balances absolute $ saved (bandwidth) with high-leverage fixes (MB/visit).",
           "- The standard fix for most: AI search project + min_tls 1.2 + cache rule + Stream the hero video if any.",
           "",
           f"**CSV:** `{OUT_CSV.relative_to(ROOT)}`",
           ]
    OUT_MD.write_text("\n".join(md), encoding="utf-8")

    print(f"\nFlagged {len(candidates)} candidates")
    print(f"Top 5 by combined priority:")
    for i, r in enumerate(candidates_by_combined[:5], 1):
        print(f"  {i}. {r['install']:25s} {r['account']:13s} bw={r['bandwidth_gb_30d']:>6.1f}GB mb/v={r['mb_per_visit']:>7,.1f}  {r['classification']}")
    print(f"\nOutputs:")
    print(f"  {OUT_CSV}")
    print(f"  {OUT_MD}")


if __name__ == "__main__":
    main()

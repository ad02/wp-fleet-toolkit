"""Per-site bandwidth diagnostic — runs all probes, produces a root cause
breakdown ordered by estimated GB/month savings.

Usage:
    python scripts/diagnose_site_bandwidth.py --domain www.example.com [--install installprd] [--account account-1]

Read-only. No CF/WPE writes. Outputs:
    data/reports/fleet-bandwidth-audit-2026-04-30/per-site/<install>/00-diagnostic.md
    data/reports/fleet-bandwidth-audit-2026-04-30/per-site/<install>/before-probe.txt
    data/reports/fleet-bandwidth-audit-2026-04-30/per-site/<install>/diagnostic.json
"""
from __future__ import annotations
import argparse, asyncio, csv, glob, json, re, sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

import httpx

WPE_CSV_DIR = ROOT / "data" / "reports" / "wpe-decommission-2026-04-27" / "WPE CSV"
PER_SITE_BASE = ROOT / "data" / "reports" / "fleet-bandwidth-audit-2026-04-30" / "per-site"

BOT_PROBES = [
    ("GPTBot",          "Mozilla/5.0 (compatible; GPTBot/1.0; +https://openai.com/gptbot)",          "training (OpenAI)"),
    ("ClaudeBot",       "Mozilla/5.0 (compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",          "training (Anthropic)"),
    ("anthropic-ai",    "Mozilla/5.0 (compatible; anthropic-ai/1.0)",                                  "training (Anthropic, legacy)"),
    ("Google-Extended", "Mozilla/5.0 (compatible; Google-Extended/1.0)",                               "training (Google AI)"),
    ("CCBot",           "Mozilla/5.0 (compatible; CCBot/2.0; +https://commoncrawl.org/faq/)",          "training (Common Crawl)"),
    ("Bytespider",      "Mozilla/5.0 (compatible; Bytespider; spider-feedback@bytedance.com)",         "training (ByteDance)"),
    ("PerplexityBot",   "Mozilla/5.0 (compatible; PerplexityBot/1.0)",                                 "search-time (Perplexity)"),
    ("ChatGPT-User",    "Mozilla/5.0 (compatible; ChatGPT-User/1.0; +https://openai.com/bot)",         "search-time (ChatGPT live)"),
    ("Browser",         "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0",                      "real human (baseline)"),
]


def _safe_int(v) -> int:
    try:
        return int(v or 0)
    except (ValueError, TypeError):
        return 0


def _load_usage_lookup():
    paths = glob.glob(str(WPE_CSV_DIR / "premium-usage-by-environment-*.csv"))
    if not paths:
        return {}
    with open(paths[0], "r", encoding="utf-8-sig") as f:
        return {(r["Account"], r["Environment"]): r for r in csv.DictReader(f)}


async def probe_url(client: httpx.AsyncClient, url: str, ua: str, method="GET", timeout=10):
    try:
        if method == "HEAD":
            r = await client.head(url, headers={"User-Agent": ua}, follow_redirects=True, timeout=timeout)
        else:
            r = await client.get(url, headers={"User-Agent": ua}, follow_redirects=True, timeout=timeout)
        return r.status_code, len(r.content), dict(r.headers)
    except Exception as e:
        return 0, 0, {"error": str(e)}


async def head(client, url, ua="Mozilla/5.0 Chrome/120"):
    return await probe_url(client, url, ua, method="HEAD")


def domain_url(domain: str) -> str:
    if domain.startswith("http"):
        return domain.rstrip("/")
    return f"https://{domain.rstrip('/')}"


async def diagnose(domain: str, install: str | None, account: str | None) -> dict:
    base_url = domain_url(domain)
    apex = re.sub(r"^https?://", "", base_url).split("/")[0].lstrip("www.")
    print(f"\n{'=' * 70}")
    print(f"DIAGNOSING {domain}")
    print(f"  install: {install or '(unspecified)'}")
    print(f"  account: {account or '(unspecified)'}")
    print(f"{'=' * 70}\n")

    out: dict = {
        "domain": domain,
        "apex": apex,
        "install": install,
        "account": account,
        "generated_at": date.today().isoformat(),
        "metrics": {},
        "tier1_media": {},
        "tier2_bots": {},
        "tier3_rest": {},
        "tier4_sitemap": {},
        "tier5_meta": {},
        "root_cause": [],
    }

    # WPE usage data
    usage_lookup = _load_usage_lookup()
    u = usage_lookup.get((account, install)) if (account and install) else None
    if u:
        bw_bytes = _safe_int(u.get("Bandwidth Bytes"))
        out["metrics"] = {
            "bandwidth_gb_30d": round(bw_bytes / 1e9, 2),
            "billable_visits_30d": _safe_int(u.get("Billable Visits")),
            "total_visits_30d": _safe_int(u.get("Total Visits")),
            "storage_gb": round(_safe_int(u.get("Storage Bytes")) / 1e9, 2),
            "mb_per_visit": round(bw_bytes / 1e6 / max(_safe_int(u.get("Billable Visits")), 1), 1),
        }
        print(f"WPE: bandwidth={out['metrics']['bandwidth_gb_30d']} GB, "
              f"billable={out['metrics']['billable_visits_30d']:,}, "
              f"MB/visit={out['metrics']['mb_per_visit']}")
    else:
        print(f"WPE: usage CSV not found for ({account}, {install}) — diagnostic continues without metrics")

    async with httpx.AsyncClient() as client:
        # ====== TIER 1: Media ======
        print("\n--- TIER 1: media ---")
        # Get homepage
        try:
            r = await client.get(base_url, headers={"User-Agent": "Mozilla/5.0 Chrome/120"}, follow_redirects=True, timeout=15)
            html = r.text
            home_size = len(r.content)
            home_status = r.status_code
            print(f"  Homepage: HTTP {home_status}, {home_size:,} bytes")
        except Exception as e:
            html = ""
            home_size = 0
            home_status = 0
            print(f"  Homepage fetch failed: {e}")

        out["tier1_media"]["homepage_status"] = home_status
        out["tier1_media"]["homepage_bytes"] = home_size

        # Find video tags
        video_tags = re.findall(r'<video[^>]*>', html, re.IGNORECASE)
        video_srcs = re.findall(r'src="([^"]+\.(?:mp4|webm|mov|m4v|avi))"', html, re.IGNORECASE)
        out["tier1_media"]["video_tags_count"] = len(video_tags)
        out["tier1_media"]["videos"] = []
        total_video_bytes = 0
        for src in set(video_srcs):
            full = src if src.startswith("http") else (base_url + src)
            try:
                code, _, headers = await head(client, full)
                size = int(headers.get("content-length") or 0)
                fmt = src.rsplit(".", 1)[-1].lower()
                out["tier1_media"]["videos"].append({
                    "url": full, "format": fmt, "bytes": size, "status": code,
                })
                total_video_bytes += size
                print(f"  Video: {full[-60:]:60s}  fmt={fmt}  size={size/1e6:.1f} MB")
            except Exception as e:
                print(f"  Video probe failed for {full}: {e}")
        out["tier1_media"]["total_video_bytes"] = total_video_bytes

        # Background-image / large media (just count for now)
        img_count = len(re.findall(r'\.(jpg|jpeg|png|webp|gif|avif)', html, re.IGNORECASE))
        out["tier1_media"]["image_refs_count"] = img_count
        print(f"  Image refs in HTML: {img_count}")

        # Check what's in the homepage video tag
        is_autoplay = any("autoplay" in tag.lower() for tag in video_tags)
        out["tier1_media"]["has_autoplay_video"] = is_autoplay
        out["tier1_media"]["video_format_inefficient"] = any(
            v["format"] == "mov" for v in out["tier1_media"]["videos"]
        )

        # ====== TIER 2: Bots ======
        print("\n--- TIER 2: bots ---")
        out["tier2_bots"]["probes"] = []
        for name, ua, role in BOT_PROBES:
            code, _, _ = await head(client, base_url, ua=ua)
            out["tier2_bots"]["probes"].append({"bot": name, "role": role, "http": code})
            print(f"  {name:20s} ({role:35s}) -> HTTP {code}")

        # Quick read of CF zone status (if zone is in our CF, also pull bot management)
        out["tier2_bots"]["cf_zone_in_our_account"] = "(check separately via CF API)"

        # ====== TIER 3: REST/AJAX exposure ======
        print("\n--- TIER 3: REST/AJAX ---")
        rest_endpoints = [
            ("/wp-json/wp/v2/posts", None),
            ("/wp-json/wp/v2/posts?per_page=100", None),
            ("/wp-json/wp/v2/pages?per_page=100", None),
            ("/wp-json/wp/v2/users", None),
            ("/xmlrpc.php", None),
        ]
        out["tier3_rest"]["endpoints"] = []
        for path, _ in rest_endpoints:
            url = base_url + path
            try:
                r = await client.get(url, headers={"User-Agent": "Mozilla/5.0 Chrome/120"}, follow_redirects=True, timeout=10)
                out["tier3_rest"]["endpoints"].append({
                    "path": path, "http": r.status_code, "bytes": len(r.content),
                })
                print(f"  {path:50s}  HTTP {r.status_code:3d}  {len(r.content):>10,} bytes")
            except Exception as e:
                out["tier3_rest"]["endpoints"].append({"path": path, "error": str(e)})
                print(f"  {path:50s}  ERROR: {e}")

        # ====== TIER 4: Sitemap surface ======
        print("\n--- TIER 4: sitemap ---")
        out["tier4_sitemap"]["sub_sitemaps"] = []
        try:
            r = await client.get(base_url + "/sitemap_index.xml",
                                 headers={"User-Agent": "Mozilla/5.0 Chrome/120"},
                                 follow_redirects=True, timeout=10)
            if r.status_code == 200:
                sub_sitemaps = re.findall(r"<loc>([^<]+)</loc>", r.text)
                total_urls = 0
                for sm_url in sub_sitemaps[:20]:
                    sm_resp = await client.get(sm_url, timeout=10)
                    if sm_resp.status_code == 200:
                        urls = sm_resp.text.count("<loc>")
                        # The sitemap_index counts as 1 reference per sub-sitemap; subtract them
                        out["tier4_sitemap"]["sub_sitemaps"].append({
                            "url": sm_url, "url_count": urls,
                        })
                        total_urls += urls
                        print(f"  {sm_url[-60:]:60s}  {urls} URLs")
                out["tier4_sitemap"]["total_urls"] = total_urls
            else:
                # Try plain sitemap.xml
                r = await client.get(base_url + "/sitemap.xml",
                                     headers={"User-Agent": "Mozilla/5.0 Chrome/120"},
                                     timeout=10)
                if r.status_code == 200:
                    urls = r.text.count("<loc>")
                    out["tier4_sitemap"]["total_urls"] = urls
                    print(f"  /sitemap.xml: {urls} URLs")
        except Exception as e:
            print(f"  Sitemap probe failed: {e}")

        # ====== TIER 5: robots.txt ======
        print("\n--- TIER 5: robots.txt ---")
        try:
            r = await client.get(base_url + "/robots.txt",
                                 headers={"User-Agent": "Mozilla/5.0 Chrome/120"},
                                 follow_redirects=True, timeout=10)
            text = r.text or ""
            ai_bots_in_robots = any(name in text for name in
                                    ["GPTBot", "ClaudeBot", "Google-Extended", "CCBot", "Bytespider"])
            out["tier5_meta"]["robots_txt_status"] = r.status_code
            out["tier5_meta"]["robots_has_ai_disallow"] = ai_bots_in_robots
            out["tier5_meta"]["robots_size"] = len(text)
            print(f"  robots.txt: HTTP {r.status_code}, {len(text)} bytes, AI rules: {ai_bots_in_robots}")
        except Exception as e:
            print(f"  robots.txt probe failed: {e}")

    # ====== ROOT CAUSE ANALYSIS ======
    print("\n--- ROOT CAUSE ANALYSIS ---")
    bw_gb = out["metrics"].get("bandwidth_gb_30d", 0)
    visits = out["metrics"].get("billable_visits_30d", 0)
    mb_per_visit = out["metrics"].get("mb_per_visit", 0)

    # Detect WAF-blocked state (probes can't see real content)
    homepage_blocked = home_status in (403, 401, 0)
    all_probes_403 = all(
        p["http"] == 403 for p in out["tier2_bots"]["probes"]
    ) if out["tier2_bots"]["probes"] else False
    out["probe_state"] = {
        "homepage_blocked": homepage_blocked,
        "all_bot_probes_blocked": all_probes_403,
        "likely_country_challenge": homepage_blocked and all_probes_403,
    }

    causes = []

    # If WAF is blocking us, fall back to metric-only analysis
    if out["probe_state"]["likely_country_challenge"]:
        print(f"  ⚠️  Site has country challenge or aggressive WAF — homepage + all probes returned 403 from this IP.")
        print(f"  Falling back to WPE metric analysis only.")
        if mb_per_visit > 70:
            causes.append({
                "cause": f"SEVERE bandwidth/visit ratio ({mb_per_visit} MB/visit) — almost certainly bot-driven",
                "est_gb_month": round(bw_gb * 0.7, 1),
                "fix_priority": 1,
                "fix_options": [
                    "Re-run diagnostic from a US IP (or SSH-tunneled from WPE) for full probe coverage",
                    "Investigate via WP admin: review homepage video, hero images, and active plugins",
                    "Check CF Bot Management state for this zone — may already be enabled or may need configuration",
                ],
            })
        elif mb_per_visit > 30:
            causes.append({
                "cause": f"Elevated bandwidth/visit ratio ({mb_per_visit} MB/visit) — likely media or bot impact",
                "est_gb_month": round(bw_gb * 0.4, 1),
                "fix_priority": 2,
                "fix_options": [
                    "Re-run from US IP for full probe coverage",
                    "Manually review homepage in WP admin for autoplay videos / large media",
                    "Verify CF Bot Management toggles are on for this zone",
                ],
            })
        else:
            causes.append({
                "cause": f"Borderline bandwidth/visit ratio ({mb_per_visit} MB/visit) — moderate signal",
                "est_gb_month": round(bw_gb * 0.2, 1),
                "fix_priority": 3,
                "fix_options": [
                    "Re-run from US IP for full diagnostic",
                    "Low priority — site may already be optimized; defer until other sites are fixed",
                ],
            })
        causes.sort(key=lambda c: -c["est_gb_month"])
        out["root_cause"] = causes
        for c in causes:
            print(f"    [{c['fix_priority']}] {c['cause']:60s}  ~{c['est_gb_month']} GB/mo")
        return out

    # Estimate bytes from video per visit and from bots

    # Cause 1: Video bandwidth
    # Detect already-offloaded videos: CDN URLs (cloudflarestream, bunnycdn, vimeo, etc)
    # or compressed (< 5 MB). When already offloaded, video is NOT a remaining cause.
    cdn_markers = ("cloudflarestream.com", "bunnycdn.com", "b-cdn.net",
                   "vimeo.com", "videodelivery.net", "stream.mux.com")
    videos_already_offloaded = all(
        any(m in v["url"].lower() for m in cdn_markers) or v["bytes"] < 5_000_000
        for v in out["tier1_media"]["videos"]
    ) if out["tier1_media"]["videos"] else True

    if total_video_bytes > 0 and visits > 0 and is_autoplay and not videos_already_offloaded:
        per_visit_video_gb = total_video_bytes / 1e9
        # Conservative: 80% of human visits land on homepage (autoplays) + bots also hit
        est_video_gb = per_visit_video_gb * (visits * 0.8 + 5000)  # rough bot estimate
        est_video_gb = min(est_video_gb, bw_gb * 0.95)  # cap at 95% of total
        causes.append({
            "cause": f"Autoplay homepage video ({total_video_bytes/1e6:.1f} MB total, {len(out['tier1_media']['videos'])} files)",
            "est_gb_month": round(est_video_gb, 1),
            "fix_priority": 1 if est_video_gb > bw_gb * 0.4 else 2,
            "fix_options": [
                "Move to Cloudflare Stream + delete from WPE",
                "Compress with ffmpeg -crf 28 (typically 3-5x smaller)",
                "Replace with click-to-play poster (zero video bytes per visit)",
            ],
        })
    elif videos_already_offloaded and out["tier1_media"]["videos"]:
        # Note that video is already optimized (informational, not a cause)
        cdn_used = next((m for v in out["tier1_media"]["videos"]
                          for m in cdn_markers if m in v["url"].lower()), None) or "compressed"
        out["tier1_media"]["videos_already_offloaded_via"] = cdn_used
        print(f"  ✓ Video already on CDN ({cdn_used}) — no further action needed")

    # Cause 2: Bot exposure
    # Detect deliberate allowlist via AI search project: if MOST training bots get 200
    # (5+ allowlisted) AND there's a CF custom rule, this is the intentional pattern,
    # not a misconfiguration. The named bots are allowlisted by design;
    # Cloudflare's Block AI Scrapers catches everything else.
    training_open = sum(1 for p in out["tier2_bots"]["probes"]
                        if p["bot"] in ("GPTBot", "ClaudeBot", "anthropic-ai",
                                        "Google-Extended", "Bytespider", "CCBot")
                        and p["http"] == 200)
    bytespider_blocked = any(p["http"] == 403 for p in out["tier2_bots"]["probes"]
                             if p["bot"] in ("Bytespider", "CCBot"))
    # If "named bots open + unknown bots blocked" pattern -> AI search project applied
    ai_search_project_active = training_open >= 3 and bytespider_blocked
    if ai_search_project_active:
        out["tier2_bots"]["ai_search_project_applied"] = True
        print(f"  ✓ AI search project pattern detected ({training_open} named bots allowlisted, "
              f"unknown bots blocked) — intentional, no action needed")
    elif training_open >= 2 and not bytespider_blocked:
        # Both named AND unknown bots are open -> truly unprotected
        est_bot_gb = bw_gb * 0.30  # higher estimate when nothing is blocked
        causes.append({
            "cause": f"AI bots completely unblocked ({training_open}+ training UAs and Bytespider all return 200)",
            "est_gb_month": round(est_bot_gb, 1),
            "fix_priority": 1,
            "fix_options": [
                "Apply cloudflare.setup_ai_search skill (allowlist + Block AI Scrapers toggle)",
                "If zone not in our CF: WPE GES portal OR client CF access",
            ],
        })

    # Cause 3: WP-JSON bulk endpoints exposed
    big_rest = max((e.get("bytes", 0) for e in out["tier3_rest"]["endpoints"] if "bytes" in e), default=0)
    if big_rest > 500_000:
        est_rest_gb = (big_rest / 1e9) * 200  # estimate 200 hits/month per endpoint
        causes.append({
            "cause": f"WP-JSON exposed (largest endpoint: {big_rest/1e6:.1f} MB single response)",
            "est_gb_month": round(est_rest_gb, 1),
            "fix_priority": 3,
            "fix_options": [
                "Route-level whitelist for /wp-json/wp/v2/{posts,pages,users,...}",
                "Test on staging first — some plugins (WooCommerce Store API, etc) need REST",
            ],
        })

    # Cause 4: Large image surface
    if img_count > 50:
        causes.append({
            "cause": f"Many image references ({img_count}) — possible image bloat",
            "est_gb_month": round(bw_gb * 0.05, 1),
            "fix_priority": 4,
            "fix_options": [
                "Audit largest images on homepage",
                "Convert JPG → WebP/AVIF (Imagify, ShortPixel, etc.)",
                "Verify lazy loading is working",
            ],
        })

    # Cause 5: Missing robots.txt AI disallows (defense in depth only)
    if not out["tier5_meta"].get("robots_has_ai_disallow", False):
        causes.append({
            "cause": "robots.txt has no AI bot disallows (defense in depth)",
            "est_gb_month": round(bw_gb * 0.02, 1),
            "fix_priority": 5,
            "fix_options": [
                "Append AI bot disallow block via Yoast/Rank Math File Editor or mu-plugin",
            ],
        })

    causes.sort(key=lambda c: -c["est_gb_month"])
    out["root_cause"] = causes
    print(f"\n  Identified {len(causes)} cause(s) ranked by estimated savings:")
    for c in causes:
        print(f"    [{c['fix_priority']}] {c['cause']:60s}  ~{c['est_gb_month']} GB/mo")

    return out


def write_diagnostic_md(out: dict, dest: Path):
    install = out.get("install") or "unknown"
    domain = out["domain"]
    md = [
        f"# Diagnostic — {domain}",
        "",
        f"Install: `{install}`  |  Account: `{out.get('account') or '?'}`  |  Generated: {out['generated_at']}",
        "",
        "## Metrics",
        "",
    ]
    if out["metrics"]:
        m = out["metrics"]
        md += [
            f"- 30-day bandwidth: **{m['bandwidth_gb_30d']} GB**",
            f"- Billable visits: {m['billable_visits_30d']:,}",
            f"- Total visits: {m['total_visits_30d']:,}",
            f"- Storage: {m['storage_gb']} GB",
            f"- MB per visit: **{m['mb_per_visit']}**",
            "",
        ]

    md += ["## Root cause breakdown (ordered by estimated savings)", ""]
    if out["root_cause"]:
        md += ["| # | Cause | Est savings | Priority |",
               "| --- | --- | --- | --- |"]
        for i, c in enumerate(out["root_cause"], 1):
            md.append(f"| {i} | {c['cause']} | ~{c['est_gb_month']} GB/mo | {c['fix_priority']} |")
        md.append("")
        md += ["## Recommended fixes (in priority order)", ""]
        for i, c in enumerate(out["root_cause"], 1):
            md.append(f"### {i}. {c['cause']}")
            md.append(f"Estimated savings: ~{c['est_gb_month']} GB/month")
            md.append("")
            for opt in c["fix_options"]:
                md.append(f"- {opt}")
            md.append("")
    else:
        md += ["_No major causes identified — site already optimized or below detection thresholds._", ""]

    md += [
        "## Tier-by-tier raw findings",
        "",
        "### Tier 1 — Media",
        f"- Homepage HTTP {out['tier1_media'].get('homepage_status')} ({out['tier1_media'].get('homepage_bytes', 0):,} bytes)",
        f"- Video tags: {out['tier1_media'].get('video_tags_count', 0)}",
        f"- Has autoplay video: {out['tier1_media'].get('has_autoplay_video')}",
        f"- Inefficient format (.mov): {out['tier1_media'].get('video_format_inefficient')}",
        f"- Total video bytes: {out['tier1_media'].get('total_video_bytes', 0)/1e6:.1f} MB",
    ]
    for v in out["tier1_media"].get("videos", []):
        md.append(f"  - `{v['url']}` ({v['format']}, {v['bytes']/1e6:.1f} MB, HTTP {v['status']})")
    md += [f"- Image refs in HTML: {out['tier1_media'].get('image_refs_count', 0)}", ""]

    md += ["### Tier 2 — Bots", ""]
    md += ["| Bot | Role | HTTP |", "| --- | --- | --- |"]
    for p in out["tier2_bots"].get("probes", []):
        md.append(f"| `{p['bot']}` | {p['role']} | {p['http']} |")
    md.append("")

    md += ["### Tier 3 — REST/AJAX", ""]
    md += ["| Path | HTTP | Bytes |", "| --- | --- | --- |"]
    for e in out["tier3_rest"].get("endpoints", []):
        if "error" in e:
            md.append(f"| `{e['path']}` | ERROR | {e['error']} |")
        else:
            md.append(f"| `{e['path']}` | {e['http']} | {e.get('bytes', 0):,} |")
    md.append("")

    md += ["### Tier 4 — Sitemap surface",
           f"- Total URLs in sitemap(s): {out['tier4_sitemap'].get('total_urls', '?')}"]
    for sm in out["tier4_sitemap"].get("sub_sitemaps", []):
        md.append(f"  - `{sm['url']}` — {sm['url_count']} URLs")
    md.append("")

    md += ["### Tier 5 — robots.txt",
           f"- Status: {out['tier5_meta'].get('robots_txt_status', '?')}",
           f"- Size: {out['tier5_meta'].get('robots_size', '?')} bytes",
           f"- Has AI bot disallows: {out['tier5_meta'].get('robots_has_ai_disallow')}",
           ""]

    dest.write_text("\n".join(md), encoding="utf-8")


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--domain", required=True, help="e.g. www.example.com")
    p.add_argument("--install", help="WPE install name (for usage CSV lookup)")
    p.add_argument("--account", help="WPE account name (e.g. account-1)")
    args = p.parse_args()

    install = args.install or args.domain.replace("www.", "").split(".")[0]
    folder = PER_SITE_BASE / install
    folder.mkdir(parents=True, exist_ok=True)

    out = await diagnose(args.domain, args.install, args.account)

    (folder / "diagnostic.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    write_diagnostic_md(out, folder / "00-diagnostic.md")
    print(f"\nSaved:")
    print(f"  {folder / '00-diagnostic.md'}")
    print(f"  {folder / 'diagnostic.json'}")


if __name__ == "__main__":
    asyncio.run(main())

# Bandwidth Audit (AI Bot Mitigation)

Identifies WPE installs whose bandwidth is being consumed by AI scraper bots,
cross-references with Cloudflare bot-mitigation settings, and produces a
prioritized fix list.

## When to use

- Investigating a high-bandwidth site
- Quarterly fleet review
- Before any WPE plan change (consolidation, downgrade, upgrade)
- When monthly bandwidth grows but billable visits don't

## Detection signal

`MB_per_visit = bandwidth_GB × 1024 / billable_visits`

| Ratio | Interpretation |
| --- | --- |
| < 15 MB/visit | Normal human traffic |
| 15-30 MB/visit | Heavy media or some bot traffic |
| 30-70 MB/visit | Bot-impacted — investigate |
| > 70 MB/visit | Severely bot-impacted — fix urgently |

## Per-site diagnostic — root cause first, fix later

**Different sites have different bandwidth root causes.** Don't apply a one-size-fits-all 4-step playbook. Run the per-site diagnostic to find what's actually eating bandwidth on THAT site, then apply only the fixes that move the needle.

### Run

```bash
python scripts/diagnose_site_bandwidth.py \
  --domain www.example.com \
  --install installprd \
  --account account-N
```

### What it checks (5 tiers)

1. **Tier 1 — Static media:** homepage video presence + size + format (.mov is wasteful), image reference count, autoplay flags
2. **Tier 2 — Bots:** probes 9 user-agents (GPTBot/ClaudeBot/Bytespider/CCBot/PerplexityBot/ChatGPT-User/etc.) and a real browser baseline; detects the "AI search project pattern" (named bots allowlisted + Bytespider blocked = intentional, not a misconfig)
3. **Tier 3 — REST/AJAX:** sizes of `/wp-json/wp/v2/{posts,pages,users}?per_page=100` (the bot-scraper magnets) and xmlrpc.php
4. **Tier 4 — Sitemap surface:** count of indexed URLs across all sub-sitemaps
5. **Tier 5 — robots.txt:** presence of AI bot disallow directives

### Smart detection — NOT every flag is a fix

The diagnostic suppresses false positives:

- **Video already on CDN** (cloudflarestream.com / bunnycdn / vimeo / etc.) → not flagged as a cause
- **Compressed video** (< 5 MB) → not flagged
- **AI search project applied** (named bots get 200, Bytespider gets 403) → not flagged as misconfig — that's the deliberate the toolkit pattern
- **WAF country challenge active** (homepage 403 to all probes) → falls back to WPE-metric-only analysis with a note to re-run from US IP

### Output

```
data/reports/fleet-bandwidth-audit-2026-04-30/per-site/<install>/
├── 00-diagnostic.md     # human-readable root cause breakdown + ordered fix list
├── diagnostic.json      # machine-readable raw probe data
└── before-probe.txt     # legacy probe artifacts (if any)
```

The `00-diagnostic.md` ranks causes by estimated GB/month savings, so you can pick the top 1-2 to fix and skip the rest.

## Inputs

- WPE per-install usage CSV (`data/reports/.../premium-usage-by-environment-*.csv`) — bandwidth, billable visits per install
- Cloudflare API access — to read per-zone bot-management settings (separate verification step)

## Outputs

- Per-site `00-diagnostic.md` (above) — primary
- `data/reports/fleet-bandwidth-audit-YYYY-MM-DD/candidates.csv` — fleet-wide ranked list of fix targets (legacy)
- `data/reports/fleet-bandwidth-audit-YYYY-MM-DD/cf-status.json` — current CF bot config per zone
- `data/reports/fleet-bandwidth-audit-YYYY-MM-DD/playbook.md` — the client-a 4-step reference

## Fix playbook (per offender, 4 steps in order of impact)

1. **Cloudflare "Block AI Scrapers and Crawlers"** — Security → Bots → Configure → toggle on. 5 minutes. Free. Saves 300-400 GB/month typical.
2. **Replace self-hosted autoplay videos** — click-to-play poster, or move to Bunny/Stream/Vimeo, or compress with `ffmpeg -crf 28 -preset slow`. Saves 100-200 GB/month.
3. **Lock down WP-JSON REST API** — add `rest_authentication_errors` filter (test on staging). Saves 30-50 GB/month.
4. **Update robots.txt** — append AI bot disallow block. Saves 50-100 GB/month (defense in depth, helps with bots that respect robots.txt).

## Verification (per fix)

```bash
curl -I -A "Mozilla/5.0 GPTBot/1.0" https://example.com/
# Should return 403 Forbidden (was 200 OK before fix)

curl -I -A "Mozilla/5.0 ClaudeBot/1.0" https://example.com/
# Should return 403 Forbidden

curl -I https://example.com/wp-json/wp/v2/posts
# Should return 401 Unauthorized after step 3 (was 200 OK)
```

Re-pull WPE bandwidth metric after 7 days; expect 50-80% reduction on bot-impacted sites.

## Reference investigation

`data/reports/fleet-bandwidth-audit-2026-04-30/client-a-reference.md` — full
investigation that established the playbook, with 12-month bandwidth history,
HTTP probe results, and ffmpeg / functions.php snippets.

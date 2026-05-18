# Your Daily Workflow with Fleet Ops Agents

> Everything is on-demand. You ask, agents execute. No cron, no scheduler.

---

## 8:00 AM — Morning Check

You open Claude Code in wp-fleet-toolkit/. You decide what to check.

```
┌──────────────────────────────────────────────────────────┐
│                    YOUR MORNING                           │
│                                                           │
│  You: "check account-3 health"                          │
│                                                           │
│  ┌─ DEVOPS AGENT ──────────────────────────────────┐     │
│  │  Scanning 40 sites on account-3...              │     │
│  │  ████████████████████████████████ 40/40            │     │
│  │                                                    │     │
│  │  38/40 healthy                                     │     │
│  │  2 issues:                                         │     │
│  │  - drjones.com: CPU 89% (bot traffic 73%)          │     │
│  │    → Auto-healing: blocked top 10 IPs,             │     │
│  │      purged cache. CPU now 34%. RESOLVED.           │     │
│  │  - smithderm.com: CF7 forms returning 403           │     │
│  │    → WAF rule blocking POST to /wp-json             │     │
│  │    → ACTION NEEDED                                  │     │
│  └──────────────────────────────────────────────────┘     │
│                                                           │
│  You: "fix the CF7 issue on smithderm.com"                │
│                                                           │
│  ┌─ SITE DOCTOR AGENT ─────────────────────────────┐     │
│  │  1. Read PHP error log → CF7 mail.php fatal      │     │
│  │  2. Check plugin version → outdated (5.7 vs 5.9) │     │
│  │  3. Check WAF → new rule blocking POST to /wp-   │     │
│  │     json (added yesterday by CF managed rules)    │     │
│  │  4. Add WAF exception for CF7 endpoints           │     │
│  │  5. Verify: form_test → PASS                      │     │
│  │  6. Update plugin via MainWP                       │     │
│  │  7. Verify again: form_test → PASS                 │     │
│  │  → "Fixed. WAF exception added + CF7 updated."    │     │
│  └──────────────────────────────────────────────────┘     │
│                                                           │
│  Total time: 5 minutes (vs 45 min manually)               │
└──────────────────────────────────────────────────────────┘
```

---

## 9:00 AM — Migration Work

You're migrating 30 sites from RankMath to SEOPress this week.

```
┌──────────────────────────────────────────────────────────┐
│  You: "capture baseline for drmiller.com"                 │
│        --project rankmath-seopress-migration              │
│                                                           │
│  ┌─ QA MIGRATION AGENT ────────────────────────────┐     │
│  │  Crawling 142 pages...                            │     │
│  │  Capturing: titles, meta, schema, canonicals,     │     │
│  │  screenshots, sitemaps, forms, PageSpeed           │     │
│  │  ████████████████████████████████ 100%              │     │
│  │  Baseline saved: data/migrations/drmiller.com/     │     │
│  │  2026-03-30-baseline.json                          │     │
│  │  → "Ready. You can proceed with migration."        │     │
│  └──────────────────────────────────────────────────┘     │
│                                                           │
│  ... You do the RankMath → SEOPress switch ...            │
│                                                           │
│  You: "validate migration for drmiller.com"               │
│                                                           │
│  ┌─ QA MIGRATION AGENT ────────────────────────────┐     │
│  │  Re-crawling 142 pages...                         │     │
│  │  Comparing against baseline...                     │     │
│  │                                                    │     │
│  │  RESULTS:                                          │     │
│  │  ✗ 8 critical: schema markup missing (JSON-LD     │     │
│  │    not transferred by SEOPress importer)           │     │
│  │  ✗ 3 high: meta descriptions truncated            │     │
│  │  ✗ 12 medium: OG image tags missing               │     │
│  │  ✓ Titles: all match                               │     │
│  │  ✓ Canonicals: all match                           │     │
│  │  ✓ Redirects: none needed (same URLs)              │     │
│  │  ✓ Sitemap: valid, all pages present               │     │
│  │  ✓ Forms: all working                              │     │
│  │  ✓ Visual: no layout changes                       │     │
│  │                                                    │     │
│  │  Report: outputs/drmiller-migration-scan1.html     │     │
│  └──────────────────────────────────────────────────┘     │
│                                                           │
│  ... You fix the schema + meta + OG issues ...            │
│                                                           │
│  You: "rescan drmiller.com"                               │
│                                                           │
│  ┌─ QA MIGRATION AGENT ────────────────────────────┐     │
│  │  Re-running failed checks only...                  │     │
│  │                                                    │     │
│  │  Scan 1: 23 issues (8 critical)                    │     │
│  │  Scan 2: 0 issues (0 critical) ✓                  │     │
│  │                                                    │     │
│  │  → "Clean. Migration validated."                   │     │
│  │  Sign-off report saved.                            │     │
│  └──────────────────────────────────────────────────┘     │
│                                                           │
│  Total: 1 site migrated + validated in ~30 min            │
│  Repeat for remaining 29 sites this week                  │
└──────────────────────────────────────────────────────────┘
```

---

## 11:00 AM — Building New Tools

You need a new capability that doesn't exist yet.

```
┌──────────────────────────────────────────────────────────┐
│  You: "build me a skill that checks if Google is          │
│        indexing our sites correctly — compare sitemap      │
│        URLs vs Google Search Console indexed pages"        │
│                                                           │
│  ┌─ SKILL BUILDER AGENT ──────────────────────────┐      │
│  │                                                  │      │
│  │  RESEARCH: Found patterns in:                    │      │
│  │  - builds-reference/AI search visibility/        │      │
│  │  - skills/seo/sitemap_check.py                   │      │
│  │                                                  │      │
│  │  DESIGN:                                         │      │
│  │  Name: seo.index_coverage                        │      │
│  │  Inputs: target (domain), gsc_property           │      │
│  │  Outputs: indexed_count, not_indexed list,       │      │
│  │           orphan pages, coverage %                │      │
│  │  API: Google Search Console API                   │      │
│  │                                                  │      │
│  │  Look right? [awaiting approval]                  │      │
│  └──────────────────────────────────────────────────┘      │
│                                                           │
│  You: "yes"                                               │
│                                                           │
│  ┌─ SKILL BUILDER ─────────────────────────────────┐     │
│  │  IMPLEMENT: skills/seo/index_coverage.py          │     │
│  │  TEST: tests/test_skills/test_index_coverage.py   │     │
│  │  RUN: pytest ......                                │     │
│  │  5/5 PASSED ✓                                      │     │
│  │  REGISTER: seo.index_coverage now in registry      │     │
│  │  SKILL.md updated                                  │     │
│  │                                                    │     │
│  │  → Usage: fleet run seo.index_coverage               │     │
│  │           --target drjones.com                      │     │
│  └──────────────────────────────────────────────────┘     │
│                                                           │
│  New capability built + tested in ~10 min                 │
└──────────────────────────────────────────────────────────┘
```

---

## 2:00 PM — Fleet Operations

```
┌──────────────────────────────────────────────────────────┐
│  You: "check all the WP installs for plugin drift"              │
│                                                           │
│  ┌─ DEVOPS AGENT ──────────────────────────────────┐     │
│  │  Scanning multiple accounts...                           │     │
│  │  account-1: ████████████████████ 42/42           │     │
│  │  account-2: ████████████████████ 45/45           │     │
│  │  account-3: ████████████████████ 40/40           │     │
│  │  account-4: ████████████████████ 38/38           │     │
│  │  account-5: ████████████████████ 41/41           │     │
│  │  account-6: ████████████████████ 42/42           │     │
│  │                                                    │     │
│  │  RESULTS:                                          │     │
│  │  231/248 compliant                                 │     │
│  │  17 sites with drift:                              │     │
│  │  - 9 sites: WP Rocket missing (should have it)    │     │
│  │  - 5 sites: Wordfence installed (not standard)    │     │
│  │  - 3 sites: SEOPress outdated (5.6 vs 5.9)       │     │
│  │                                                    │     │
│  │  Full report: outputs/plugin-drift-2026-03-30.html │     │
│  └──────────────────────────────────────────────────┘     │
│                                                           │
│  You: "fix the SEOPress outdated ones via MainWP"         │
│                                                           │
│  ┌─ DEVOPS AGENT ──────────────────────────────────┐     │
│  │  Updating SEOPress on 3 sites...                   │     │
│  │  ✓ site1.com: 5.6 → 5.9                           │     │
│  │  ✓ site2.com: 5.6 → 5.9                           │     │
│  │  ✓ site3.com: 5.6 → 5.9                           │     │
│  │  Running QA check on all 3...                      │     │
│  │  ✓ All forms working, no console errors             │     │
│  │  → "Done. 3 sites updated and verified."           │     │
│  └──────────────────────────────────────────────────┘     │
└──────────────────────────────────────────────────────────┘
```

---

## 4:00 PM — Reporting

```
┌──────────────────────────────────────────────────────────┐
│  You: "generate monthly report for account-1"           │
│                                                           │
│  ┌─ REPORTER AGENT ────────────────────────────────┐     │
│  │  Pulling data:                                     │     │
│  │  - Site health metrics (30 days)                   │     │
│  │  - Uptime records                                  │     │
│  │  - PageSpeed trends                                │     │
│  │  - Security incidents                              │     │
│  │  - QA scan history                                 │     │
│  │  - SEO changes                                     │     │
│  │  - Plugin updates applied                          │     │
│  │                                                    │     │
│  │  Report generated:                                 │     │
│  │  outputs/account-1-march-2026-report.html        │     │
│  │                                                    │     │
│  │  Executive summary:                                │     │
│  │  "42 sites, 99.7% uptime, 3 incidents              │     │
│  │   resolved, avg PageSpeed improved 72→78,           │     │
│  │   0 security issues."                               │     │
│  └──────────────────────────────────────────────────┘     │
└──────────────────────────────────────────────────────────┘
```

---

## Daily Summary

```
┌─────────────────────────────────────────────────────────────┐
│                    YOUR DAY WITH the toolkit OPS                      │
│                                                               │
│  TIME        WITHOUT AGENTS          WITH AGENTS              │
│  ─────────   ──────────────────      ─────────────────────    │
│                                                               │
│  8:00 AM     check 6 WPE dashboards  "check account-3      │
│              + CF dashboard (45 min)   health" → 5 min        │
│                                                               │
│  9:00 AM     manually check SEO      "validate migration"    │
│              meta on 142 pages        agent does it (30 min)  │
│              (3+ hours)                                       │
│                                                               │
│  11:00 AM    write a Python script    "build me a skill"      │
│              from scratch (2 hrs)     agent builds it (10 min)│
│                                                               │
│  2:00 PM     SSH into sites one by    "check all 248 for      │
│              one checking plugins     plugin drift" (5 min)   │
│              (2+ hours)                                       │
│                                                               │
│  4:00 PM     manually compile         "generate monthly       │
│              report in Google Docs     report" (2 min)        │
│              (1.5 hours)                                      │
│                                                               │
│  TOTAL       8+ hours reactive        ~1 hour directing       │
│              firefighting             agents                  │
└─────────────────────────────────────────────────────────────┘
```

---

## The Pattern

Every interaction follows the same flow:

```
  YOU                          the toolkit OPS
   │                              │
   │  "do something"              │
   │ ───────────────────────────> │
   │                              │  Dispatcher routes to
   │                              │  right agent
   │                              │
   │                              │  Agent plans steps
   │                              │  Agent runs skills
   │                              │  Agent observes results
   │                              │  Agent decides next step
   │                              │  (repeat until done)
   │                              │
   │  results + report            │
   │ <─────────────────────────── │
   │                              │
   │  "now do this"               │
   │ ───────────────────────────> │
   │         ...                  │
```

You talk. Agents work. That's it.

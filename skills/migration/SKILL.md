---
name: migration
description: Skills for the PHP/MySQL to Astro + Cloudflare Workers conversion pipeline. Post-deploy verify, self-healing gap fixes, and Core Web Vitals checks.
---

# Migration Skills

Skills for the PHP/MySQL → Astro + Cloudflare Workers conversion pipeline. Every skill here was extracted from a real post-deploy verification or fix-forward cycle on a live conversion (first extraction: Oaks test conversion, 2026-04-17). Each skill targets one class of issue that has been observed to silently pass code review and `astro build`, only to surface after the Worker is deployed.

These skills are designed to be **re-run on every conversion**. Together they form the verify+heal portion of Phase 3/4/5 of the v2 pipeline (see `builds-reference/convert to CF/Pipeline-v2-Gotchas-Bible.md`, Appendix A).

## Skills

| Skill | Description | Inputs | Self-Heal |
|-------|-------------|--------|-----------|
| `migration.verify_conversion` | Post-deploy crawler. Checks every route for 200 status, JS page errors, broken images (classified by URL prefix), SEO tags, admin guard, auth API liveness, sitemap, mobile rendering. Optional: local-repo static checks (A1 top-level jQuery plugin audit, A8 wrangler.toml drift) with `astro_root` + `worker_name`. Optional: authenticated admin nav crawl with `admin_email` + `admin_password` (catches A7 admin 404s). Classifies findings by severity and flags self-healable ones. | `target` (URL of deployed Worker), optional: `max_pages`, `timeout`, `include_admin_probe`, `astro_root`, `worker_name`, `admin_email`, `admin_password` | No (read-only) |
| `migration.heal_conversion_gaps` | Auto-fixes common PHP→Astro porting gaps: missing asset folders (copies from caller-supplied PHP source root), double-JSON-escaped D1 columns (runs safe REPLACE), unmigrated empty `src=""` / `href=""` bindings (resolves `<?= $var ?>` from source PHP and auto-patches when the binding is unambiguous). Dry-run by default. | `astro_root` (path to Astro project), `php_source_root` (path to original PHP site), optional: `d1_db_name`, `mode=dry_run\|apply` | **Yes** |
| `migration.verify_performance` | Core Web Vitals check via Google PageSpeed Insights v5. Measures LCP, CLS, INP, FCP, TTFB on key routes. Returns pass/warn/fail against pipeline v2 targets (LCP<2.5s, CLS<0.1, INP<200ms). Uses CrUX field data when available, falls back to Lighthouse lab. | `target` (URL of deployed site), optional: `routes` (list), `strategy=mobile\|desktop`, `api_key` (PSI; tolerates anonymous at low volume) | No (read-only) |

## Philosophy

Every gotcha that this skill set catches was first found by a human during a real verification pass. The goal is that the next conversion's pipeline catches it automatically before it becomes a client-visible bug. When you hit a new class of issue during a conversion:
1. Add the detection to `verify_conversion.py`.
2. If the fix is deterministic, add the auto-fix to `heal_conversion_gaps.py` behind a dry-run gate.
3. Document the gotcha in the Bible's Appendix A.
4. Log the session in `docs/build-log.md`.

## Configuration
- `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` env vars — for D1 execute calls used by heal.
- No external MCP dependencies. Browser-level interaction tests (menu, scroll) are delegated to the `browser` skill; this module only does HTTP-level checks so it runs without Puppeteer on CI agents.

## Usage
```bash
# Verify a freshly-deployed conversion (read-only)
fleet run migration.verify_conversion --target https://client-p.roland-ff9.workers.dev

# Dry-run healing gaps — shows what would change, no writes
fleet run migration.heal_conversion_gaps \
    --astro_root "builds-reference/convert to CF/oaks-astro" \
    --php_source_root "builds-reference/convert to CF/oaks_site" \
    --d1_db_name oaks-test-db

# Apply healing gaps
fleet run migration.heal_conversion_gaps \
    --astro_root "builds-reference/convert to CF/oaks-astro" \
    --php_source_root "builds-reference/convert to CF/oaks_site" \
    --d1_db_name oaks-test-db \
    --mode apply
```

## Integration with the pipeline

- **Phase 3 gate** (Convert to Astro): after `npm run build` succeeds and BEFORE first deploy, run `heal_conversion_gaps --mode dry_run`. Any non-empty "asset gaps" or "empty src attrs" output blocks the deploy.
- **Phase 4 gate** (Code QA): run `heal_conversion_gaps --mode apply` against the Astro repo, commit any auto-fixes, re-run `npm run build`.
- **Phase 5 gate** (Function QA): after first deploy, run `verify_conversion`. Zero high-severity findings required to proceed.
- **Phase 6 gate** (Visual QA): `verify_conversion` with `include_admin_probe=True` catches auth 503s from CPU limits before UX handoff.

## Shipped detectors (as of 2026-04-17)

| Gotcha | Check | Severity | Notes |
|---|---|---|---|
| A1 | Top-level jQuery plugin-call audit | HIGH | Per-character brace-tracking (not regex) to skip ready/load blocks. Plugin→provider map covers bootstrap, flickity, jarallax, slick, GSAP, WOW, etc. |
| A2 | Asset-prefix frequency map | LOW (informational) | Paired with `heal_conversion_gaps` which does the HEAD-probe confirm + fix. |
| A3 | Backslash-escaped paths in rendered HTML | HIGH | Static — looks for `\/` in `<img src>`. Healer does the D1 REPLACE. |
| A4 | Empty `src=""` / `href=""` | HIGH | Route-level HTML scan. |
| A5 | Auth sign-in 503 (Worker CPU limit) | HIGH | 3× cold-isolate probe to catch intermittent warm-isolate passes. |
| A7 | Admin guard `/admin/` → `/admin/login` | HIGH | Missing redirect = unprotected admin. |
| A8 | wrangler.toml binding drift | MEDIUM | CF API call. Allowlists `IMAGES`, `ASSETS` (Astro CF adapter), `secret_text`, `plain_text` (never declared in TOML). |
| A11 | D1 column-name drift (SQL in code vs live schema) | HIGH | Requires `d1_db_name` input. Parses SQL strings in `src/**/*.{ts,astro}`, diffs referenced columns against `PRAGMA table_info`. Caught a real `time_created` → `created_at` bug that was missed during Batch 4 cleanup. |
| B1 | Route status (200) | HIGH | Per-route. |
| B4 | SEO tags (title / meta / canonical / JSON-LD) | MEDIUM / LOW | Public pages only; `/admin/*` + `/api/*` excluded. |
| B5 | Sitemap reachable + non-empty | HIGH | Auto-rewrites production hostname to target Worker. |

## Open work (future sessions)
- Admin nav link → 404 crawl (requires authenticated session cookie; works after A5 fix ships).
- PHP-source-to-Astro diff for unmigrated bindings — evolve from grep to AST-aware.
- Password-hash CPU budget dry-run in `wrangler dev --remote` pre-deploy.
- Top-level plugin-call audit should also parse inline `<script>` blocks in `.astro` files, not just `public/js/*.js`.
- Self-heal for A4 (restore missing `<?= $var ?>` substitutions by reading the matching `.php` source) — currently reports candidates, doesn't auto-patch.

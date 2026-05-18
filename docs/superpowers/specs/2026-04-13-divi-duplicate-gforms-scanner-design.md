# Divi Duplicate Gravity Forms Scanner — Design

**Date:** 2026-04-13
**Status:** Design approved, pending implementation plan
**Author:** the toolkit DevOps

## Problem

Divi sites frequently ship two copies of the same Gravity Form on a single page — one wrapped in a desktop-only section, one in a mobile-only section — using CSS `display:none` to swap visibility per viewport. Because both forms are emitted in the DOM with the same `gform_N` ID, Google reCAPTCHA binds its widget to whichever form renders first. When CSS hides that form and reveals its twin, the visible form has no working reCAPTCHA, and submissions fail silently.

We need to identify every affected page across the active portfolio so they can be remediated.

## Goals

- Detect all pages across the active site portfolio where the same Gravity Form ID appears more than once in the HTML.
- Limit the scan to Divi-powered sites (where this bug pattern lives).
- Produce an actionable CSV that tells a human (or follow-up script) exactly which site, URL, and form ID to fix.
- Complete a full portfolio scan in under 15 minutes.

## Non-Goals

- **No auto-fix.** This script only detects. Remediation is a separate workstream.
- **No live reCAPTCHA test.** We infer breakage from duplicate IDs; we do not submit forms.
- **No WPE SSH / WP-CLI calls.** HTML-based Divi detection is sufficient.
- **No coverage of non-active accounts** (cancelled, offboarded) or accounts flagged "other service" in Monday.

## Architecture

A single Python script at `scripts/scan_divi_duplicate_gforms.py`, run on demand from the user's local machine. Three stages in sequence; within each per-site stage, work is parallelized with `asyncio` + `aiohttp`.

```
Monday API ──► active domains (excl. "other service")
                      │
                      ▼
         per-site scan (async, 10 concurrent sites)
          │   │   │
          │   │   └─► fetch homepage → Divi check → skip if not Divi
          │   └─────► fetch sitemap.xml → filter URLs → cap at 10
          └─────────► fetch each URL (3 concurrent) → parse → detect dupes
                      │
                      ▼
              data/reports/divi-duplicate-gforms-YYYY-MM-DD.csv
```

The script follows the pattern established by `scripts/monday_vs_mainwp.py` (Monday integration) and `scripts/o2o_batch.py` (async batch scanning).

## Components

### 1. Site discovery (`discover_sites`)

- Calls Monday.com API to list all items from the active-accounts board.
- Filters out items with status `other service`.
- Returns a list of `{monday_id, account_name, domain}` dicts.
- Domain normalization: strip `http(s)://`, strip trailing `/`, lowercase.

### 2. Divi detector (`is_divi_site`)

- Input: homepage HTML string.
- Returns `True` if any of these markers appear:
  - `et_pb_section` (Divi section class)
  - `/wp-content/themes/Divi/` (theme path)
  - `/wp-content/themes/divi-child/` (child theme path)
- Case-insensitive regex match on the raw HTML.

### 3. URL selector (`select_urls_to_scan`)

- Always includes homepage (`/`).
- Fetches `sitemap.xml` (falls back to `sitemap_index.xml` if 404).
- From sitemap URLs, keeps those matching case-insensitive regex: `/contact|/consultation|/book|/appointment|/schedule/`.
- Deduplicates and caps the final list at 10 URLs per site (homepage always included).

### 4. Duplicate form detector (`find_duplicate_gforms`)

- Input: page HTML.
- Parses with BeautifulSoup.
- Finds all `<form>` elements whose `id` matches regex `^gform_(\d+)$`.
- Groups by captured form ID. Any ID with count ≥ 2 is flagged.
- For each flagged form, also walks up the DOM to the nearest `.et_pb_section`, `.et_pb_row`, or `.et_pb_column` ancestor and records its class list. This helps the fixer identify which Divi module to delete.
- Returns a list of `{form_id, occurrences, desktop_container, mobile_container}` findings per page.

**Container classification heuristic:** of the two (or more) parent Divi modules found, the one whose class list contains `et-hide-on-desktop`, `et_pb_mobile_menu`, or a class suggesting mobile-only visibility is classified as `mobile_container`; the other is `desktop_container`. If classification is ambiguous, record both raw class lists and mark `notes="ambiguous_visibility"`.

### 5. Report writer (`write_csv`)

- Writes every scanned site to the CSV, regardless of outcome, so coverage is visible.
- Schema:

| Column | Type | Example |
|---|---|---|
| `domain` | str | `example.com` |
| `url` | str | `https://example.com/contact/` |
| `form_id` | str | `gform_3` (empty if not affected) |
| `occurrences` | int | `2` (empty if not affected) |
| `desktop_container` | str | `.et_pb_section.et_pb_section_3` |
| `mobile_container` | str | `.et_pb_section.et_pb_section_4.et-hide-on-desktop` |
| `scan_status` | enum | `affected` \| `clean` \| `not_divi` \| `no_sitemap` \| `fetch_failed` |
| `notes` | str | `"HTTP 403"`, `"ambiguous_visibility"`, etc. |

- Affected sites produce one row per affected page. Clean / non-Divi / failed sites produce a single summary row.

## Execution & Safety

- **Concurrency:** `asyncio.Semaphore(10)` for site-level parallelism, `asyncio.Semaphore(3)` for per-site page fetches.
- **Timeouts:** 15 s per HTTP request.
- **Retries:** 3 attempts with exponential backoff (1 s, 2 s, 4 s) on connection errors and 5xx.
- **User-Agent:** `Fleet-Ops-Scanner/1.0 (+devops@example.com)` so it's identifiable in access logs.
- **Per-domain jitter:** 100 ms randomized delay between successive requests to the same domain.
- **Idempotent:** each run writes a fresh timestamped CSV; no state is persisted between runs.
- **Dry-run flag:** `--sites example1.com,example2.com` restricts the scan to a caller-supplied list, bypassing Monday discovery. Used for testing.
- **Verbose flag:** `--verbose` logs per-URL outcomes to stderr.

## Dependencies

- Python 3.11+
- `aiohttp` (already used elsewhere in `scripts/`)
- `beautifulsoup4`
- `lxml` (BeautifulSoup parser backend)
- Monday API token — reads from `MONDAY_API_TOKEN` env var, same pattern as `scripts/monday_vs_mainwp.py`

## Error Handling

| Condition | Behavior |
|---|---|
| Monday API fails | Exit non-zero with error. No partial run. |
| Homepage fetch fails | Row: `scan_status=fetch_failed`, `notes=<error>`. Skip further scanning for that site. |
| Homepage is not Divi | Row: `scan_status=not_divi`. Skip further scanning. |
| Sitemap 404 / parse error | Still scan homepage. Row: `scan_status=no_sitemap` if homepage is clean. |
| Individual URL fetch fails | Log to stderr. That URL contributes no row, but the site is still represented via its other URLs. |
| HTML unparseable | Treat as `fetch_failed` for that URL. |

## Testing

- Unit tests for `find_duplicate_gforms` using fixture HTML files:
  - Single form (clean)
  - Two different form IDs (clean)
  - Two copies of `gform_3` in separate Divi sections (affected)
  - Ambiguous visibility classes (affected + note)
- Unit test for `is_divi_site` covering all three marker patterns.
- Unit test for `select_urls_to_scan` covering sitemap 404 fallback and URL filter regex.
- Manual integration test: run with `--sites` flag against one known-affected site and one known-clean site before the full portfolio run.

## Rollout

1. Implement script and unit tests.
2. Dry-run against 2–3 known sites to validate detection logic.
3. Full portfolio run.
4. Review CSV, spot-check 5 random "affected" pages in a browser.
5. Hand CSV to remediation workstream.

## Open Questions

None at design time. If `ambiguous_visibility` hits are frequent in the first run, we may refine the container classification heuristic in a follow-up.

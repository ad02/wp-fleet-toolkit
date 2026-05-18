# Day-Start Skill — Design Spec

**Date:** 2026-05-11
**Owner:** Roland
**Status:** Design approved, ready for implementation plan
**Target first run:** Morning of 2026-05-12

## Purpose

A `/day-start` slash command for Claude Code that produces a single TL;DR + per-section detail report each morning, covering everything that changed across the toolkit infra, ops, and comms since the previous run. Replaces the manual ritual of checking Cloudflare, WP Engine, the self-heal scripts, the build log, helpdesk, Slack, and Gmail one by one.

## Non-goals

- Not a continuously-running dashboard or monitoring service. Pulls on demand.
- Not a replacement for real alerting (PagerDuty etc.). It tells you what already happened — it doesn't page on incidents in progress.
- Does not modify any external state. Read-only across all sources.
- Does not include Monday.com (user excluded it during brainstorming).

## Architecture

**Form factor:** slash command in Claude Code (`.claude/commands/day-start.md`). Hybrid execution: a Python skill handles structured/API sources in parallel, Claude itself calls MCP tools for Gmail and Slack (because they're already authenticated via the Claude.ai integrations in the active session).

```
.claude/commands/day-start.md         ← slash command (orchestrator prompt)
skills/day_start/
  SKILL.md                             ← description for fleet run discovery
  __init__.py
  collect.py                           ← entry: fleet run day_start.collect --json
  state.py                             ← last-run timestamp read/write
  renderer.py                          ← renders TL;DR + sections from payload
  sources/
    __init__.py
    base.py                            ← Source protocol + common helpers
    cloudflare.py                      ← reuses skills/cloudflare/* + CF Notifications API
    wpengine.py                        ← reuses skills/wpengine/*
    monitoring.py                      ← scans data/reports/* for overnight artifacts
    pipeline.py                        ← git log + docs/build-log.md tail
    helpdesk.py                        ← Playwright scrape of helpdesk.example.com
data/standards/day-start.yml           ← user-editable config
data/state/day-start-last-run.json     ← state file (skill manages)
data/reports/day-start/YYYY-MM-DD.md   ← saved copy of full rendered report
data/reports/day-start/_logs/          ← Playwright + per-source debug logs
tests/day_start/
  test_state.py
  test_renderer.py
  test_sources_cloudflare.py
  test_sources_wpengine.py
  test_sources_monitoring.py
  test_sources_pipeline.py
  test_sources_helpdesk.py
  test_collect_integration.py
  fixtures/
    helpdesk_login.har               ← recorded Playwright session for replay tests
    cf_notifications_sample.json
    wpe_sample.json
```

### Execution flow

When the user types `/day-start`:

1. Slash command instructs Claude to run `fleet run day_start.collect --json` (one subprocess).
   - The skill loads `data/state/day-start-last-run.json` for the `since` timestamp (falls back to `now - 24h` if missing/corrupt).
   - The skill fans out to 5 sources (Cloudflare, WP Engine, monitoring, pipeline, helpdesk) concurrently via `asyncio.gather` with a 30s per-source timeout.
   - Each source returns a payload conforming to the data contract (below). On failure, returns `status=error` with the exception summary.
   - After all sources complete, the skill writes the new `last_run` timestamp to the state file and emits the merged JSON payload to stdout.
2. Slash command instructs Claude to call MCP tools, in parallel:
   - `mcp__claude_ai_Slack__slack_search_public`, `slack_read_channel` for the configured channel list, plus mentions and DMs since `since`.
   - Gmail MCP calls (authenticate first if needed) to search unread threads since `since` matching configured filters.
3. Claude merges the Python skill's JSON payload with the MCP results.
4. Claude renders the report using the format in **Output rendering** below, writes the markdown to `data/reports/day-start/YYYY-MM-DD.md`, and prints the TL;DR + sections in chat.

### Per-source data contract

Every source returns:

```json
{
  "source": "cloudflare",
  "status": "ok | warning | critical | error",
  "headline": "2 WAF spikes, 0 new alerts",
  "items": [
    {
      "severity": "info | warning | critical",
      "title": "WAF spike on client-g",
      "detail": "Free-form prose, max ~200 chars",
      "link": "https://dash.cloudflare.com/..."
    }
  ],
  "since": "2026-05-10T17:00:00Z",
  "fetched_at": "2026-05-11T07:30:00Z",
  "error": null
}
```

`status` is the source-level rollup. `severity` is per-item. The TL;DR renderer rolls up counts of `critical` and `warning` items across all sources for the header.

### What each source pulls

| Source | Data |
|---|---|
| `cloudflare` | CF Notifications API events since `since`; WAF blocked-request spikes (>2× 7-day median per zone, account-scoped to the 268 visible zones); rule-change diffs harvested from existing `data/reports/cf-rule-changes-*.jsonl` files |
| `wpengine` | All multiple accounts: install count, installs in error state, backup status, recent error-rate spikes via WPE API |
| `monitoring` | New artifacts in `data/reports/fleet-bandwidth-audit-*/`, self-heal script output, any new `*.log` files in `data/reports/` since `since` |
| `pipeline` | `git log --since=<since>` on `d:/wp-fleet-toolkit`, entries in `docs/build-log.md` newer than `since`, list of `projects/*` directories whose mtime is newer than `since` |
| `helpdesk` | Playwright scrape of `helpdesk.example.com` admin UI: open ticket count by status, tickets created since `since`, tickets assigned to the configured `helpdesk.assignee_username` |
| `slack` (MCP, via Claude) | Mentions, DMs, plus configured channels since `since` |
| `gmail` (MCP, via Claude) | Unread threads since `since` matching configured sender/label filters |

## Configuration

File: `data/standards/day-start.yml` (user-editable, gitignored if it contains anything sensitive — but defaults below have nothing sensitive).

```yaml
cloudflare:
  waf_spike_threshold: 2.0          # multiplier of 7-day median
  include_rule_diffs: true
wpengine:
  accounts: all                     # or list specific names
  error_spike_threshold: 2.0
monitoring:
  report_dirs:
    - data/reports
  age_floor_days: 7                 # ignore artifacts older than this even if since is older
pipeline:
  repo_path: d:/wp-fleet-toolkit
  build_log_path: docs/build-log.md
helpdesk:
  url: https://helpdesk.example.com
  assignee_username: roland          # used to filter "assigned to you" count
  # credentials read from env vars HELPDESK_USER and HELPDESK_PASS (NOT this file)
  timeout_seconds: 30
slack:
  channels:
    - "#alerts"
    - "#ops"
  include_dms: true
  include_mentions: true
gmail:
  # An unread thread is included if it matches ANY of these filters (OR semantics).
  important_senders:
    - "noreply@notify.cloudflare.com"
    - "@wpengine.com"
    - "@helpdesk.example.com"
  important_labels:
    - "important"
output:
  save_to_reports: true
  reports_dir: data/reports/day-start
```

## State management

`data/state/day-start-last-run.json`:

```json
{
  "last_run": "2026-05-11T07:30:00Z",
  "previous_run": "2026-05-10T07:15:00Z",
  "first_run": "2026-05-11T07:30:00Z"
}
```

- On read: if missing or unparseable, `since = now - 24h`. Report header notes "state file missing, used 24h fallback".
- On write: atomic write (write to `.tmp`, rename) to avoid corruption mid-run.
- `previous_run` is kept so the user can manually re-run for the prior window if needed.

## Output rendering

```
Day-start — Tue May 12, 2026 (since Mon May 11 5:42pm)

1 critical · 3 warnings · rest green

  Cloudflare:  2 WAF spikes (client-n, client-g), 0 alerts
  WPE:         all multiple accounts green, 1 install needs attention (account-2 / xyz)
  Monitoring:  1 site self-healed overnight (client-f — DNS proxy reset)
  Pipeline:    3 commits yesterday, 2 in-flight projects updated
  Helpdesk:    4 open · 1 new since yesterday · 0 assigned to you
  Slack:       2 mentions, 1 DM, 0 in #alerts
  Gmail:       3 unread (1 from Cloudflare, 2 from WPE)

Critical:
  - [helpdesk] Ticket #4821 "site down — drsmith.com" — opened 23:14, unassigned

Action queue (top 5):
  1. Triage helpdesk #4821 (critical)
  2. Investigate WAF spike on client-g (warning)
  3. Reply to @ardy in #ops (mention)
  ...

(full detail below)
```

Then per-source detail sections, each headed `## <source>` so the user can ask follow-ups by section (e.g. "drill into the cloudflare section").

**Renderer rules:**
- TL;DR is always present even if every source is `ok`.
- "Action queue" is built by sorting all `critical` items first, then all `warning` items, top 5 by recency.
- Per-source detail section shows every `item` from that source.
- Source with `status=error` renders with a visible "(error: ...)" tag in the header — never silently dropped.

## Failure modes & guardrails

| Failure | Behavior |
|---|---|
| Source API timeout (>30s) | Source returns `status=error`, message "timeout after 30s". Report still ships. |
| Source raises exception | Caught, `status=error`, exception summary in `error` field. Stack trace logged to `_logs/`. |
| State file missing/corrupt | Fallback to `now - 24h`. Report header notes the fallback. New state written at end of run. |
| Helpdesk Playwright login fails | Status=critical with explicit "credential rotation likely needed". Logs saved to `_logs/`. |
| MCP Slack/Gmail auth expired | Slash command instructs Claude to render that source's section as "reconnect via Claude settings" — does not silently drop. |
| First-ever run (no state file) | Use 24h window. Note "first run" in report header. Write state at end. |
| `fleet run day_start.collect` itself crashes | Slash command falls back to running Claude-orchestrated source-by-source (degraded mode), informs user. |

## Credentials

- Helpdesk: `HELPDESK_USER`, `HELPDESK_PASS` env vars (already in `.env`, which is gitignored).
- Cloudflare, WP Engine, etc.: existing tokens, already in place.
- Slack/Gmail: handled by Claude.ai's MCP integrations; no token storage on disk in this project.
- The YAML config file contains no secrets — only public endpoints and filter rules.

## Testing strategy

- **Unit tests per source** with mocked API responses (CF Notifications, WPE, parsed git log output, `build-log.md` content, etc.).
- **State module** tests: round-trip read/write, missing file, corrupt file, atomic write under simulated mid-write failure.
- **Renderer snapshot test:** fixed payload → asserts TL;DR format stays stable across changes (catches accidental format drift).
- **Helpdesk scraper:** record HAR fixture via Playwright once, replay in tests — no network in CI.
- **Integration test:** full `fleet run day_start.collect` with all sources mocked at the boundary → asserts merged JSON shape, state file written, all sources represented.
- **Manual smoke test (2026-05-12 morning):** actually run `/day-start` for real, validate output, fix anything weird before declaring done.

## Out of scope (deferred)

- Scheduled / cron execution (user chose slash command only for now).
- Monday.com integration (user excluded).
- Posting the report to Slack / emailing it.
- Action queue → "do for me" automation (skill is read-only).
- Drill-in-mode that re-queries a single source in higher detail (Claude can already do that conversationally after `/day-start`).

## Dependencies

- Existing `skills/cloudflare/`, `skills/wpengine/`, `core/registry.py`, `cli/main.py` — already in repo.
- New: `playwright` (already in repo per `package.json` / `package-lock.json` presence in root — verify during plan).
- New: `pyyaml` if not already a transitive dep.

## Risks

- **Helpdesk scrape brittleness.** Admin UI changes will break it silently until the report shows `helpdesk: status=error`. Mitigation: HAR-replay tests catch obvious regressions in structure but not full UI redesigns. The status=error surfacing in the report is the real safety net.
- **MCP availability.** Gmail / Slack MCP integrations have to be authenticated in the Claude.ai workspace at run time. First-time setup tomorrow may require an OAuth re-dance — flagged in the design but not avoidable.
- **Cloudflare API rate limits.** Querying 268 zones for WAF spikes hits CF quickly. Mitigation: per-zone results should already be cached in `data/reports/cf-rule-changes-*.jsonl` and we sample, not poll everything; keep the WAF check to the account-level analytics endpoint where possible.
- **Source explosion.** Tempting to keep adding sources. Each new source has a maintenance cost. Adding a source should require a YAML config entry and a `sources/<name>.py` module — no other plumbing — but the user should resist adding sources unless the value is clear.

## Open questions resolved during brainstorming

- Form factor: slash command in Claude Code (not CLI, not scheduled).
- Sources: CF, WPE, monitoring/self-heal, pipeline/build-log, helpdesk, Gmail, Slack. **Not** Monday.com.
- Helpdesk integration: Playwright scrape of admin UI (no API).
- Time window: since-last-run with state file; fallback to 24h on first run / corrupt state.
- Output: TL;DR + per-section detail in chat, plus saved markdown copy.
- Approach: hybrid — Python skill for infra sources, MCP tools (called by Claude in the slash command) for Gmail/Slack.
- Config: sensible defaults in `data/standards/day-start.yml`; user tweaks after first run.

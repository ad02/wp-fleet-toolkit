# Route 53 → Cloudflare Fleet Scanner — Design Spec

**Date:** 2026-04-14
**Status:** Draft — awaiting user review
**Project folder:** `projects/route53-to-cloudflare/`

---

## 1. Purpose

Generate a fleet-wide domain registrar and DNS-host inventory for every active the toolkit account, so colleagues can plan and execute a Route 53 → Cloudflare migration. The report explicitly flags every domain currently hosted on Route 53 (the migration targets) and surfaces the actual registrar (needed for transfer auth codes).

The output is both a **machine-readable CSV** (for scripting follow-up work) and a **human-readable Markdown summary** (for handoff to colleagues).

## 2. Scope

**In scope**
- All domains in the `Accounts 2.0` Monday board (id `3719121445`) whose `Account Status` (`status_13`) is one of:
  - `Active` (index 2)
  - `Implementation` (index 1)
  - `Live - In Redesign` (index 3)
  - `Change Freeze` (index 4)
  - `PPC only Live` (index 5)
- DNS host detection via public `NS` lookup
- Registrar detection via WHOIS lookup
- Explicit `on_route53` flag per domain

**Out of scope**
- AWS Route 53 API calls (no AWS credentials available; we rely on public DNS/WHOIS)
- Executing any migration actions (this is reporting only)
- Subdomain scanning — root domain only
- Email/MX analysis — nameserver-level only
- Historical tracking — single point-in-time snapshot

## 3. Architecture

Single Python script, three-stage pipeline, concurrent where safe:

```
Monday API ──▶ DNS (dig NS) ──▶ WHOIS ──▶ CSV + Markdown summary
  (fetch)       (detect host)    (registrar)
```

Stages run sequentially. Within a stage, per-domain work runs concurrently.

## 4. Components

### 4.1 Monday fetcher (`lib/monday.py`)

- Uses Monday GraphQL API directly via `requests` with `MONDAY_API_TOKEN` env var (script must run standalone outside Claude Code, so no MCP). Follows the pattern established in `scripts/build_monday_cache.py`.
- Board: `3719121445` (Accounts 2.0).
- Column IDs requested: `name`, `text73` (root domain), `status_13` (account status).
- Filter applied client-side after fetch: status label ∈ the 5 approved "active" labels above.
- Writes raw fetch to `data/monday_domains.json` for cache reuse.
- Skips items where `text73` is empty or doesn't parse as a domain (record in `failed.csv`).

### 4.2 DNS host detector (`lib/dns_check.py`)

- Library: `dnspython` (`resolver.resolve(domain, "NS")`).
- Timeout: 5 seconds per query; 1 retry on timeout.
- Classification — match each nameserver against patterns:
  | Pattern in NS hostname | Classified as |
  |---|---|
  | `awsdns-` | **Route 53** |
  | `.cloudflare.com` | **Cloudflare** |
  | `.wpengine.com` | **WP Engine** |
  | `.domaincontrol.com` | **GoDaddy** |
  | `.registrar-servers.com` | **Namecheap** |
  | `.googledomains.com`, `.google.com` | **Google Domains / Squarespace** |
  | `.worldnic.com` | **Network Solutions** |
  | `.dnsmadeeasy.com` | **DNS Made Easy** |
  | `.name-services.com` | **Enom** |
  | (no match) | **Other** (raw NS list written to `notes`) |
- Concurrency: `ThreadPoolExecutor(max_workers=20)`.
- On failure (NXDOMAIN, timeout, etc.): record `dns_host = ERROR`, write reason to `notes`, continue.

### 4.3 WHOIS registrar detector (`lib/whois_check.py`)

- Library: `python-whois`.
- Extract the `registrar` field from the WHOIS response (e.g. `Amazon Registrar, Inc.`, `GoDaddy.com, LLC`).
- Concurrency: `ThreadPoolExecutor(max_workers=10)` — conservative to avoid WHOIS rate limits.
- Per-query timeout: 15 seconds.
- On failure (rate limit, parse error, missing field): record `registrar = ERROR`, write reason to `notes`, continue — do not crash the run.

### 4.4 Report writer (`lib/report.py`)

**`outputs/fleet_registrar_inventory.csv`** — main data file:
| Column | Source |
|---|---|
| `account_name` | Monday item `name` |
| `domain` | Monday `text73` |
| `status` | Monday `status_13` label |
| `dns_host` | DNS classifier output |
| `nameservers` | Semicolon-joined NS records |
| `registrar` | WHOIS `registrar` field |
| `on_route53` | `yes`/`no` (true when `dns_host == "Route 53"`) |
| `notes` | Errors, raw NS for "Other" hosts, WHOIS notes |

**`outputs/summary.md`** — human-readable handoff for colleagues:
- Run metadata (date, total domains scanned, success rate)
- Table: DNS host breakdown (host → count → %)
- Table: Registrar breakdown (registrar → count → %)
- **Route 53 migration list** — all domains where `on_route53 == yes`, with account name, registrar, and current nameservers
- Anomalies section — domains where DNS or WHOIS failed

**`outputs/failed.csv`** — domains where Monday data was malformed, DNS failed, or WHOIS failed. Includes reason for manual follow-up.

## 5. File Layout

```
projects/route53-to-cloudflare/
  README.md                    # handoff doc (what this is, how to run, how to read output)
  scan.py                      # entry point / CLI
  lib/
    __init__.py
    monday.py                  # Monday fetch
    dns_check.py               # NS lookup + host classification
    whois_check.py             # registrar lookup
    report.py                  # CSV + Markdown writer
  data/
    monday_domains.json        # cached Monday fetch
  outputs/
    fleet_registrar_inventory.csv
    summary.md
    failed.csv
  requirements.txt             # dnspython, python-whois, requests, python-dotenv
  .env.example                 # MONDAY_API_TOKEN=...
```

## 6. CLI

```
python scan.py                 # full run (Monday → DNS → WHOIS → reports)
python scan.py --dns-only      # skip WHOIS (fast pre-check, ~1-2 min)
python scan.py --from-cache    # reuse data/monday_domains.json, skip Monday fetch
python scan.py --domain <x>    # test single domain end-to-end
python scan.py --help          # usage
```

## 7. Error Handling

- Any single-domain failure (DNS or WHOIS) is logged and the scan continues.
- Monday API failure is fatal — the scan can't proceed without the domain list.
- Output files are written atomically (write to `.tmp`, rename) so a crashed run doesn't corrupt prior outputs.

## 8. Runtime Estimate

~600 domains × (0.2s DNS + 1–2s WHOIS, parallelized) ≈ **3–10 minutes** full run. `--dns-only` is ~1–2 minutes.

## 9. Dependencies

- Python 3.10+
- `dnspython`
- `python-whois`
- `requests`
- `python-dotenv`

## 10. Success Criteria

1. Script runs end-to-end on 600+ active accounts without crashing.
2. `fleet_registrar_inventory.csv` has one row per active domain with all fields populated (or explicit `ERROR` in the failed field).
3. `summary.md` clearly answers: *"Which domains are on Route 53 right now?"* and *"What registrars does the toolkit use across the fleet?"*
4. Failure rate (DNS + WHOIS combined) is under 5% — any higher and we investigate before shipping to colleagues.
5. A colleague who has never seen this project can open `README.md`, follow the instructions, and reproduce the report.

## 11. Future Work (not this spec)

- AWS Route 53 API integration once credentials are available — would confirm "registered at R53" vs "merely using R53 DNS"
- Migration execution pipeline (change nameservers at registrar → verify CF sees Active)
- Scheduled re-runs (weekly) to track migration progress

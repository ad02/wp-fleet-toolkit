# wp-fleet-toolkit

> A Python toolkit for operating a fleet of WordPress sites across WP Engine and Cloudflare.
> Skills + agents + a CLI, with a fleet-wide monitoring dashboard and a library of
> infrastructure audits, migrations, and self-healing scripts.

This is a **sanitized portfolio extract** of a private operations workspace used to manage
~200 WordPress sites across multiple WP Engine accounts behind Cloudflare. Real client
names, account IDs, and internal endpoints have been replaced with generic placeholders
(`example.com`, `client-a`, `account-1`, etc.) — but the engineering, architecture, and
patterns are real.

## What's in here

```
core/        Shared infrastructure: config loading, logger, registry, LLM client, error types
agents/      Multi-step orchestrators built on top of skills (DevOps, QA, Reporter, Site Doctor, Investigator, SEO Auditor)
skills/      Atomic, reusable modules — Cloudflare, WP Engine, Monday, MainWP, WordPress, SEO, migration, reporting
cli/         Typer-based CLI entry point (`fleet run <skill> --target ...`)
projects/    Multi-file project workspaces with their own skills/data/outputs
  fleet_monitoring/   ⭐ Fleet-wide monitoring pipeline (collect → analyze → render → dashboard.html)
scripts/     One-off operational scripts (bandwidth audits, WPE consolidation planning, self-heal, etc.)
tests/       Pytest suite for every skill, agent, and project module
docs/        Architecture specs, plans, build log (chronological)
data/        Standards configs (Cloudflare O2O baseline, required plugin list) + stub site/account JSON
```

## Highlights for reviewers

If you only have a few minutes, look at these:

| Path | Why it's interesting |
|---|---|
| [`projects/fleet_monitoring/`](projects/fleet_monitoring/) | Whole-fleet monitoring pipeline. Daily snapshot collection from WPE + CF APIs, per-site rolling baselines, 9-rule alert registry with new/ongoing/resolved/muted lifecycle, CF config-drift detection, timeseries rollup, local tabbed HTML dashboard. |
| [`skills/cloudflare/`](skills/cloudflare/) | Async API client + ~15 skills (audit_config, check_waf, push_validator_allowlist, push_country_challenge, setup_o2o_waf, zone_inventory, wpe_crossref, bot_analysis…). |
| [`skills/wpengine/`](skills/wpengine/) | WP Engine integration: install info, site health, backups, CPU monitor, plugin audit. |
| [`skills/seo/`](skills/seo/) | A multi-analyzer SEO scanner (canonicals, meta, images, links, response, migration). 7 analyzers, deep test coverage. |
| [`skills/reporting/`](skills/reporting/) | Jinja2 + WeasyPrint pipeline for HTML and PDF reports (executive, monthly, audit, infra, performance). |
| [`agents/factory.py`](agents/factory.py) | Multi-agent system prompts: DevOps, QA Auditor, QA Migration, Site Doctor, Investigator, Reporter, SEO Auditor, Skill Builder. |
| [`docs/superpowers/specs/`](docs/superpowers/specs/) | Design documents written before code. Each spec is the contract; the matching plan is the execution. |
| [`docs/build-log.md`](docs/build-log.md) | Chronological log of every phase and feature, newest first. Reads like a development journal. |
| [`BLUEPRINT.md`](BLUEPRINT.md) | The original architecture document used to seed the project. |

## Architecture in 30 seconds

- **Skills** are atomic, async, well-tested modules that each do one thing
  (purge a CF cache, fetch a WPE install, scan an SEO checklist).
- **Agents** orchestrate skills to accomplish multi-step goals, using Claude as the
  reasoning engine.
- **Projects** are sub-folders (`projects/fleet_monitoring/`) that own their own skills,
  data, and outputs while still drawing on the shared `core/` infrastructure.
- **The CLI** (`fleet run <skill> ...`) is the user surface.
- All HTTP is async (`httpx`); API clients are singletons sharing rate limiters.
- Tests live next to the area they cover, with shared fixtures in `tests/fixtures/`.

```
fleet run cloudflare.audit_config --target example.com
fleet run wpengine.site_health --target example-install
fleet run reporting.monthly_report --target account-1
python projects/fleet_monitoring/run.py        # full daily pipeline
```

## Tech

Python 3.11+, async I/O, `httpx`, `typer`, `pydantic`, `pytest`, `Jinja2`, `WeasyPrint`, `paramiko` (for WPE SSH), `playwright` (for scrape-as-a-fallback patterns).

## Running locally

```bash
git clone https://github.com/ad02/wp-fleet-toolkit
cd wp-fleet-toolkit
pip install -e .
cp .env.example .env   # fill in your own API tokens
fleet --help
```

To run the fleet monitoring pipeline against your own infrastructure, set the
relevant tokens in `.env` and edit `data/accounts.json` + `data/sites.json` to
match your installs.

## Not included in this extract

- The original ~150 MB of generated reports, screenshots, and PDFs (client data)
- The real `data/accounts.json` / `data/sites.json` rosters
- Per-client investigation folders (`data/clients/`)
- The full 600-entry Monday.com cache bootstrap
- `.env` (never committed)

## License

MIT — see [LICENSE](LICENSE).

## Contact

Roland Dalaguit — built solo while operating a WordPress fleet at scale. Open to questions.

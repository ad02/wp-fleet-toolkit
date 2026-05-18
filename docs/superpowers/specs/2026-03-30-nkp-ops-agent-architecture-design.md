# Fleet Ops Agent System — Full Architecture Design

> **Date:** 2026-03-30
> **Status:** Approved (pending spec review)
> **Purpose:** Design doc for the complete AI agent system that serves as a one-person dev team for ACME Co operations.

---

## 1. Vision

An AI-powered operations team that manages 200+ WordPress sites across multiple WP Engine accounts. The system replaces 5-8 human roles with specialized agents that monitor, build, test, fix, audit, and report — all orchestrated through a hybrid CLI + Claude Code interface.

**The user is the CTO. The agents are the team.**

---

## 2. Architecture: Hybrid Layer Cake

```
+-------------------------------------------------------+
|                      USER (CTO)                        |
+----------------+----------------+----------------------+
| Claude Code    |   CLI (nkp)    |
| (interactive)  |   (quick runs) |
+----------------+----------------+
| MCP Bridge (future)             |
| (skills as MCP tools)           |
+---------------------------------+----------------------+
|            Agent Orchestration Layer                    |
|  Dispatcher -> DevOps | QA Auditor | QA Migration      |
|                 Skill Builder | SEO | Site Doctor       |
|                 Reporter | Investigator | Coder         |
+---------------------------------+----------------------+
|            Skills Layer (Python async modules)          |
|  cloudflare.* | wpengine.* | qa.* | seo.*             |
|  wordpress.* | reporting.* | research.*                |
+-------------------------------------------------------+
|            Core (config, LLM, registry, logging)       |
+-------------------------------------------------------+
|            Data (sites.json, accounts, standards,      |
|                  baselines, migration snapshots)        |
+-------------------------------------------------------+
|            builds-reference/ (read-only past builds)   |
+-------------------------------------------------------+
```

### 2.1 Two Access Modes

| Mode | When | How |
|------|------|-----|
| **Claude Code + MCP** | Interactive work, building, debugging | Skills exposed as MCP tools, superpowers for planning/QA/TDD |
| **CLI** | Quick one-offs, scripting | `fleet run skill.name --target X` or `nkp ask "do something"` |

No scheduler. No cron. The user drives everything on-demand — asks when needed, agents execute immediately.

### 2.2 Key Principle

Skills are written ONCE as Python async modules returning `SkillResult`. They are callable from all three modes. Agents orchestrate skills using Claude API for reasoning. No duplicate logic across interfaces.

---

## 3. Directory Structure

```
wp-fleet-toolkit/
├── core/
│   ├── __init__.py
│   ├── config.py              # Env loading, site/account config
│   ├── llm.py                 # Claude API client wrapper
│   ├── registry.py            # Skill discovery + namespacing (global + project)
│   ├── logger.py              # Structured logging with agent traces
│   ├── errors.py              # Custom exceptions
│   └── output.py              # Rich-based CLI output
│
├── skills/
│   ├── base.py                # BaseSkill + SkillResult interface
│   ├── cloudflare/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── client.py          # CF API client (shared)
│   │   ├── audit_config.py    # Full zone audit
│   │   ├── o2o_verify.py      # O2O verification
│   │   ├── check_waf.py       # WAF rules audit
│   │   ├── purge_cache.py     # Cache purge
│   │   ├── bot_analysis.py    # Bot traffic patterns
│   │   ├── dns_check.py       # DNS record verification
│   │   └── security_headers.py # Security headers check
│   ├── wpengine/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── client.py          # WPE API client (shared)
│   │   ├── site_health.py     # CPU, memory, response times
│   │   ├── cpu_monitor.py     # CPU usage + alerting
│   │   ├── backup.py          # Create/list backups
│   │   ├── cache_manage.py    # Cache purge, status
│   │   ├── plugin_audit.py    # Installed vs standard list
│   │   ├── install_info.py    # Install details
│   │   └── environment.py     # Staging vs prod comparison
│   ├── qa/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── visual_regression.py   # Screenshot comparison, layout shifts
│   │   ├── broken_links.py        # Crawl and detect 4xx/5xx
│   │   ├── form_test.py           # CF7 structure, submission, validation
│   │   ├── redirect_audit.py      # Redirect chains, domain match, status codes
│   │   ├── responsive_check.py    # Mobile/tablet/desktop viewport testing
│   │   ├── console_errors.py      # JS console error capture (headless browser)
│   │   ├── layout_check.py        # Overlapping elements, text overflow, broken images
│   │   ├── accessibility.py       # ARIA, labels, touch targets, contrast
│   │   ├── navigation_test.py     # Menu functionality, link visibility, hamburger
│   │   ├── seo_migration_qa.py    # Pre/post migration comparison
│   │   └── page_completeness.py   # Missing sections, empty containers, placeholders
│   ├── seo/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── meta_audit.py         # Title, description, OG tags
│   │   ├── schema_check.py       # Structured data validation
│   │   ├── checklist.py          # Page-type-specific SEO checklists
│   │   ├── sitemap_check.py      # Sitemap validation
│   │   ├── redirect_audit.py     # Redirect chain detection
│   │   └── pagespeed.py          # PageSpeed Insights API
│   ├── wordpress/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── mainwp_client.py      # MainWP REST API client
│   │   ├── site_crawl.py         # Basic site crawl
│   │   ├── php_check.py          # PHP error log analysis
│   │   ├── security_scan.py      # Known malware patterns
│   │   └── form_test.py          # CF7/form submission testing
│   ├── reporting/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── monthly_report.py
│   │   ├── performance_report.py
│   │   ├── client_doc.py
│   │   └── executive_summary.py
│   └── research/
│       ├── __init__.py
│       ├── SKILL.md
│       ├── web_lookup.py
│       ├── doc_search.py
│       └── changelog_check.py
│
├── agents/
│   ├── __init__.py
│   ├── base.py                # AgentLoop: plan > act > observe > decide
│   ├── dispatcher.py          # NL routing to right agent
│   ├── devops.py              # Priority 1: infrastructure + self-healing
│   ├── qa_auditor.py          # Priority 2: full-site validation
│   ├── qa_migration.py        # Priority 3: migration integrity checks
│   ├── skill_builder.py       # Priority 4: generate skills + tests
│   ├── seo_auditor.py         # SEO analysis + recommendations
│   ├── site_doctor.py         # Diagnose + fix site issues
│   ├── reporter.py            # Report generation workflows
│   ├── investigator.py        # Research + troubleshooting
│   └── coder.py               # Build plugins/tools headlessly
│
├── cli/
│   ├── __init__.py
│   ├── main.py                # Entry point (Typer app)
│   └── commands/
│       ├── __init__.py
│       ├── run.py             # Run a skill directly
│       ├── ask.py             # Natural language > dispatcher
│       ├── agent.py           # Agent management commands
│       ├── project.py         # Project management (new, list, archive, promote)
│       ├── status.py          # System status, recent runs
│       └── config.py          # Config management
│
├── # No automation/scheduler — all on-demand
│
├── projects/
│   ├── _template/
│   │   ├── PROJECT.md
│   │   ├── skills/
│   │   ├── agents/
│   │   ├── data/
│   │   └── outputs/
│   ├── cloudflare-o2o-rollout/
│   ├── bot-traffic-mitigation/
│   └── rankmath-seopress-migration/
│
├── data/
│   ├── sites.json                # 248+ site inventory
│   ├── accounts.json             # 6 WPE accounts
│   ├── baselines/                # QA visual/metric baselines per domain
│   ├── migrations/               # Migration snapshots per domain
│   ├── checklists/               # Page-type SEO checklists
│   │   ├── service-page.yml
│   │   ├── location-page.yml
│   │   ├── homepage.yml
│   │   ├── blog-post.yml
│   │   └── doctor-bio.yml
│   └── standards/
│       ├── required-plugins.yml
│       ├── cf-config.yml
│       ├── seo-defaults.yml
│       └── migration-thresholds.yml
│
├── templates/
│   ├── monthly-report.md
│   ├── performance-comparison.md
│   ├── audit-report.md
│   └── qa-report.html
│
├── logs/
├── tests/
│   ├── test_skills/
│   ├── test_agents/
│   └── fixtures/
│
├── builds-reference/              # Read-only past builds (70+ projects)
├── docs/
│   └── superpowers/specs/         # Design docs
│
├── BLUEPRINT.md       # Original blueprint
├── pyproject.toml
├── requirements.txt
└── .env
```

---

## 4. Core Components

### 4.1 Skill Interface

Every skill extends `BaseSkill` and returns `SkillResult`. Skills never raise exceptions to agents — they return `SkillStatus.FAILURE` with error details.

```python
class SkillStatus(Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    WARNING = "warning"
    SKIPPED = "skipped"

@dataclass
class SkillResult:
    status: SkillStatus
    data: Any = None
    message: str = ""
    errors: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)

class BaseSkill(ABC):
    name: str
    description: str
    version: str = "1.0.0"
    required_inputs: list[str] = []
    optional_inputs: list[str] = []

    @abstractmethod
    async def run(self, **kwargs) -> SkillResult:
        pass
```

### 4.2 Agent Loop

All agents inherit from `AgentLoop`. The loop:

1. **PLAN** — receives task + available skills, Claude API produces a plan
2. **ACT** — execute first skill in plan
3. **OBSERVE** — feed skill result back to Claude API
4. **DECIDE** — next action, or done
5. Repeat until done or max iterations (10)

Agents have:
- `available_skills` — scoped list of skills this agent can use
- `system_prompt` — agent personality and domain knowledge
- `self_healing_chains` — predefined decision trees for known patterns (DevOps agent)
- `project_context` — optional, injected when `--project` is passed

### 4.3 Dispatcher

Routes natural language tasks to the right agent based on keyword matching + Claude API classification.

Routing hints:
- Infrastructure, monitoring, CPU, WAF, cache → **DevOps**
- QA, check, broken links, forms, visual, layout, responsive → **QA Auditor**
- Migration, baseline, validate, pre/post, compare → **QA Migration**
- Build skill, create skill, new skill → **Skill Builder**
- SEO, meta, schema, sitemap, pagespeed → **SEO Auditor**
- Broken, error, down, investigate, why → **Site Doctor**
- Report, summary, monthly, comparison → **Reporter**
- Research, changelog, best practice → **Investigator**
- Build plugin, create tool, code → **Coder**

### 4.4 Skill Registry

Discovers skills from:
1. `skills/` — global skills (always loaded)
2. `projects/*/skills/` — active project skills (namespaced as `project:name.skill`)
3. `projects/_archive/` — excluded

Namespacing: `cloudflare.audit_config` (global), `project:cf-o2o.o2o_batch_deploy` (project-scoped).

---

## 5. Agent Definitions

### 5.1 DevOps Agent (Priority 1)

**Role:** Monitor, maintain, and self-heal infrastructure across all 200+ sites.

**Skills:** `cloudflare.*`, `wpengine.*`, `wordpress.php_check`, `wordpress.security_scan`

**Self-healing chains:**

| Trigger | Chain |
|---------|-------|
| CPU spike >80% | bot_analysis → (bots? block IPs + purge) or (cache purge) → wait 60s → re-check → notify |
| Site down (5xx) | site_health → php_check → (PHP fatal? identify plugin) or (staging diff?) → notify |
| WAF blocking forms | check_waf → find blocking rule → compare known-good config → apply exception → form_test → notify |
| Plugin drift | plugin_audit vs required-plugins.yml → generate diff → notify |

**Modes:**
- Interactive: `nkp ask "check account-3 health"`
- Investigative: `nkp ask "why is drjones.com slow"`

### 5.2 QA Auditor Agent (Priority 2)

**Role:** Full-site quality validation after deployments, on-demand, or scheduled.

**Skills:** `qa.*`

**Orchestration (4 phases):**

1. **Crawl + Discover** (sequential) — build page list, categorize pages (homepage, service, location, blog, doctor bio)
2. **Non-browser checks** (parallel) — broken_links, redirect_audit, page_completeness
3. **Browser checks** (parallel per page) — visual_regression, layout_check, responsive_check, console_errors, form_test, navigation_test, accessibility
4. **Report** — aggregate findings, classify severity, generate HTML report with screenshots, notify Slack if critical

**Severity levels:**
- **Critical:** 5xx errors, forms broken, homepage blank, JS crashes
- **High:** Broken internal links, missing H1, layout overlap on mobile
- **Medium:** Redirect chains, missing alt text, console warnings
- **Low:** Minor accessibility gaps, slow image loading

**Scan modes:**
- **Full audit:** All checks on one site (deep)
- **Fleet scan:** Critical checks only across all sites in an account (wide)

**Baseline system:**
- First run = baseline (screenshots + metrics saved to `data/baselines/{domain}/`)
- Subsequent runs compare against baseline
- Manual baseline: `fleet run qa.visual_regression --target drjones.com --set-baseline`

### 5.3 QA Migration Agent (Priority 3)

**Role:** Validate site integrity before, during, and after migrations.

**Skills:** `qa.seo_migration_qa`, `qa.redirect_audit`, `qa.broken_links`, `qa.page_completeness`, `qa.visual_regression`, `qa.form_test`, `seo.meta_audit`, `seo.schema_check`, `seo.sitemap_check`, `seo.pagespeed`

**Three-phase workflow:**

**Phase 1: Pre-migration baseline**
- Crawl site, capture per-page data (title, meta, canonicals, H1-H3, schema, links, alt text, OG tags, screenshots)
- Capture site-level data (sitemap URLs, redirect rules, PageSpeed scores, form locations)
- Save to `data/migrations/{domain}/{timestamp}-baseline.json`

**Phase 2: Post-migration validation**
- Re-crawl, compare page inventory (missing pages?)
- Diff every page against baseline with change classification:
  - Major content changes → critical
  - Capitalization/spacing/punctuation → low
  - Schema removed → critical
  - Canonical changed → critical
- Check redirects (all old URLs resolve, no chains >2 hops, domain match, correct 301s)
- Validate sitemap integrity
- Generate diff report with severity

**Phase 3: Iterative rescan**
- Re-run only failed checks
- Track improvement: "Scan 1: 47 issues (12 critical) → Scan 3: 2 issues (0 critical)"
- Final sign-off report comparing baseline → current

**Migration types supported:**
- RankMath → SEOPress (SEO plugin swap)
- DNS moves (Route53 → Cloudflare)
- Hosting moves (WPE account shuffles)
- Redesigns/theme changes
- PHP/WP version upgrades

**Change detection thresholds:** configurable in `data/standards/migration-thresholds.yml`

### 5.4 Skill Builder Agent (Priority 4)

**Role:** Generate fully working skills from natural language. Reads codebase for patterns, writes code + tests, iterates until passing.

**Workflow:**

1. **RESEARCH** — scan `skills/` for similar patterns, scan `builds-reference/` for existing implementations, identify API client to use
2. **DESIGN** — determine namespace, inputs, outputs, dependencies. Present spec for user approval.
3. **IMPLEMENT** — generate skill class extending BaseSkill, following all conventions (async, type hints, SkillResult, existing clients, timeouts, logging)
4. **TEST** — generate pytest file (valid inputs, bad inputs, API failure, edge cases, mocked external APIs)
5. **RUN + ITERATE** — run pytest, if fail → read errors → fix → re-run (max 3 loops)
6. **REGISTER** — verify skill loads in registry, update SKILL.md
7. **REPORT** — skill name, location, test file, test results, usage example

**Approval gate:** After DESIGN step, shows spec and waits for user approval before writing code.

**Output per skill built:**
```
skills/{domain}/{skill_name}.py        # The skill
tests/test_skills/test_{skill_name}.py # Tests
skills/{domain}/SKILL.md               # Updated docs
```

### 5.5 Remaining Agents (Lower Priority)

**SEO Auditor** — Skills: `seo.*`, `wordpress.site_crawl`, `research.web_lookup`. Runs page-type checklists, cross-references PageSpeed, generates prioritized fixes.

**Site Doctor** — Skills: All. Takes a problem description, investigates systematically, attempts fixes, reports findings.

**Reporter** — Skills: `reporting.*`, pulls data from other skill domains. Monthly reports, before/after comparisons, executive summaries. Output: md, pdf, html.

**Investigator** — Skills: `research.*`, all diagnostic skills. Looks up changelogs, researches best practices, compares configs, documents findings.

**Coder** — Builds plugins, tools, and scripts headlessly using Claude API + file operations. Similar to Skill Builder but for arbitrary code, not just skills.

---

## 6. Agent Team Mapping

| Traditional Role | the toolkit Agent | Replaces |
|-----------------|-----------|----------|
| DevOps Engineer | DevOps Agent | Monitoring, incidents, infrastructure |
| QA Engineer | QA Auditor Agent | Site testing, regression, bug detection |
| QA Lead (Migrations) | QA Migration Agent | Pre/post validation, sign-off |
| Backend Developer | Skill Builder Agent | New tools, tested and registered |
| SEO Specialist | SEO Auditor Agent | Audits, recommendations, checklists |
| Support Engineer | Site Doctor Agent | Troubleshooting, diagnosis, fixes |
| Project Manager | Reporter Agent | Status reports, client docs |
| Research Analyst | Investigator Agent | Changelogs, best practices |
| Senior Developer | Coder Agent | Plugins, automation, complex features |
| CTO / Architect | **You + Claude Code** | Direction, decisions, approval gates |

---

## 7. Build Order

### Phase 1: Foundation
1. `core/config.py` — env loading, site/account config
2. `core/llm.py` — Claude API wrapper
3. `core/logger.py` — structured logging
4. `core/errors.py` — custom exceptions
5. `core/output.py` — Rich CLI output
6. `skills/base.py` — skill interface
7. `core/registry.py` — skill discovery (global + project namespacing)
8. `cli/main.py` — CLI with run, skills, status, project commands
9. `data/sites.json` + `data/accounts.json` — starter data
10. `projects/_template/` — project template

**Milestone:** `nkp skills`, `nkp project list`, `nkp project new test` all work.

### Phase 2: Cloudflare Skills
1-9. CF API client + 7 skills + SKILL.md

**Milestone:** `fleet run cloudflare.audit_config --target drjones.com` works.

### Phase 3: WP Engine Skills
1-9. WPE API client + 7 skills + SKILL.md

**Milestone:** `fleet run wpengine.site_health --target account-3` works.

### Phase 4: Agent System
1. `core/agent.py` — base agent loop with project context
2. `agents/base.py` — agent base class
3. `agents/dispatcher.py` — NL routing with --project support
4. `agents/devops.py` — DevOps agent with self-healing chains
5. `agents/site_doctor.py` — diagnose + fix
6. `agents/skill_builder.py` — generate skills + tests
7. `cli/commands/ask.py` — wire up `nkp ask`

**Milestone:** `nkp ask "check drjones.com health"` orchestrates skills autonomously.

### Phase 5: SEO Skills
1-7. SEO skills + auditor agent + SKILL.md

**Milestone:** `nkp ask "full SEO audit of drjones.com/rhinoplasty"` works.

### Phase 6: QA Skills & Agents
1-14. 12 QA skills + QA Auditor agent + QA Migration agent + SKILL.md

**Milestone:** `nkp ask "full QA check on drjones.com"` runs all checks and generates report.
**Milestone:** `nkp ask "validate migration for drjones.com" --project rankmath-seopress-migration` runs 3-phase validation.

### Phase 7: Reporting
1-4. Reporting skills + reporter agent

**Milestone:** `nkp ask "generate monthly report for account-1"` works.

---

## 8. Tech Stack

```
# Core
python >= 3.11
httpx >= 0.27.0         # Async HTTP client
typer >= 0.12.0         # CLI framework
rich >= 13.0            # CLI output formatting
pydantic >= 2.0         # Data validation
python-dotenv >= 1.0    # Env loading
pyyaml >= 6.0           # Config files
tenacity >= 8.0         # Retry logic

# QA skills
playwright >= 1.40      # Headless browser (visual, responsive, console, forms)
Pillow >= 10.0          # Screenshot processing
pixelmatch >= 0.3       # Visual diff comparison

# Optional
beautifulsoup4          # HTML parsing
lxml                    # XML parsing (sitemaps)

# Testing
pytest
pytest-asyncio
respx                   # HTTP mocking for httpx
```

---

## 9. Conventions

- Python 3.11+ with type hints
- Async by default (httpx, asyncio)
- dataclasses or pydantic for structured data
- Rich for CLI output, Typer for CLI framework
- Structured logging (JSON in files, human-readable in console)
- Global skills: `domain.action_noun`
- Project skills: `project:project-name.skill_name`
- Files: snake_case, Classes: PascalCase, Projects: kebab-case
- Skills return SkillResult, never raise to agents
- All API calls have timeouts and retries
- Every skill built by Skill Builder includes tests

---

## 10. Example Usage

```bash
# Direct skill runs
fleet run cloudflare.audit_config --target drjones.com
fleet run wpengine.site_health --target account-3
fleet run qa.broken_links --target drjones.com
fleet run qa.visual_regression --target drjones.com --set-baseline

# Agent tasks
nkp ask "check all account-3 sites for high CPU"
nkp ask "full QA audit of drjones.com"
nkp ask "validate migration for drjones.com" --project rankmath-seopress-migration
nkp ask "build me a skill that checks SSL expiry dates"
nkp ask "drjones.com contact form broken, investigate"
nkp ask "generate monthly report for account-1"

# Project management
nkp project new wp-rocket-optimization
nkp project list
nkp project archive dns-route53-to-cloudflare
nkp project promote cf-o2o o2o_batch_deploy --to cloudflare

# Fleet operations
nkp ask "quick QA sweep of account-3"
nkp ask "check all sites for plugin drift"
```

---

## 11. Dependencies

External APIs:
- **Anthropic Claude API** — agent reasoning (claude-sonnet-4-20250514 default)
- **Cloudflare API** — zone management, WAF, DNS, analytics
- **WP Engine API** — site health, backups, cache, installs
- **MainWP REST API** — WordPress site management
- **Google PageSpeed Insights API** — performance metrics
- **Slack Webhook** — notifications

Existing MCP connections (already in user's environment):
- Monday.com MCP
- Slack MCP

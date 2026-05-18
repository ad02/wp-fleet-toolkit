# Fleet Ops Agent System — Project Blueprint v2

> **Purpose:** This document is the single source of truth for building the Fleet Ops Agent System. Feed this to Claude Code when starting or continuing work on the project. It contains architecture, conventions, build order, and full specifications for every component.

---

## 1. Project Overview

**What this is:** A CLI-based AI-powered operations toolkit for managing 200+ WordPress sites across multiple WP Engine accounts, with Cloudflare (O2O configuration), SEOPress, Divi, and MainWP.

**Who uses it:** the operator, Technical SEO Head and DevOps specialist at ACME Co (medical practice clients: plastic surgery, dermatology, med spas).

**How it works:**
- **Skills** are atomic, reusable modules that do one thing well (check a site, pull analytics, generate a report)
- **Agents** orchestrate skills to accomplish multi-step goals, using Claude API for reasoning
- **Projects** organize work into sub-folders with their own skills, data, and outputs while sharing core infrastructure
- **Self-healing** means agents detect problems and attempt fixes autonomously
- **The CLI** is the user interface: run commands, assign tasks to agents, check status

**Architecture model:** Flexible hybrid. Shared core/agents/CLI with per-project skill namespaces. Project skills are globally discoverable but logically organized under their project. Projects can optionally define specialized agent configs.

**Tech stack:** Mixed Python/Node (whatever fits per module), Claude API for reasoning, direct API integrations with Cloudflare, WP Engine, MainWP.

---

## 2. Directory Structure

```
wp-fleet-toolkit/
├── README.md                    # Quick start, usage examples
├── BLUEPRINT.md         # This file (architecture reference)
├── .env                         # API keys (gitignored)
├── .env.example                 # Template for required env vars
├── pyproject.toml               # Python project config
├── package.json                 # Node dependencies (if needed)
├── requirements.txt             # Python dependencies
│
├── core/                        # Shared infrastructure (used by everything)
│   ├── __init__.py
│   ├── agent.py                 # Base agent loop (plan > act > observe > decide)
│   ├── llm.py                   # Claude API client wrapper
│   ├── registry.py              # Skill discovery & registration (global + project)
│   ├── config.py                # Config loading, API keys, site mappings
│   ├── logger.py                # Structured logging with agent traces
│   ├── errors.py                # Custom exceptions
│   └── output.py                # Formatted CLI output (tables, progress, colors)
│
├── skills/                      # Global/shared skills (proven, reusable across projects)
│   ├── base.py                  # Skill base class / interface
│   ├── cloudflare/
│   │   ├── __init__.py
│   │   ├── SKILL.md             # Skill documentation
│   │   ├── client.py            # CF API client (shared across CF skills)
│   │   ├── audit_config.py      # Audit zone config
│   │   ├── check_waf.py         # WAF rules audit
│   │   ├── o2o_verify.py        # Verify O2O setup
│   │   ├── purge_cache.py       # Purge cache for zone/URL
│   │   ├── bot_analysis.py      # Analyze bot traffic patterns
│   │   ├── dns_check.py         # DNS record verification
│   │   └── security_headers.py  # Check/verify security headers
│   ├── wpengine/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── client.py            # WPE API client
│   │   ├── site_health.py       # CPU, memory, response times
│   │   ├── backup.py            # Create/list backups
│   │   ├── cpu_monitor.py       # CPU usage monitoring + alerting
│   │   ├── cache_manage.py      # Cache purge, status
│   │   ├── plugin_audit.py      # Installed plugins vs standard list
│   │   ├── install_info.py      # Install details
│   │   └── environment.py       # Staging vs prod comparison
│   ├── seo/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── meta_audit.py        # Title, description, OG tags
│   │   ├── schema_check.py      # Structured data validation
│   │   ├── checklist.py         # Page-type-specific SEO checklists
│   │   ├── sitemap_check.py     # Sitemap validation
│   │   ├── redirect_audit.py    # Redirect chain detection
│   │   └── pagespeed.py         # PageSpeed Insights API
│   ├── reporting/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── monthly_report.py
│   │   ├── performance_report.py
│   │   ├── client_doc.py
│   │   └── executive_summary.py
│   ├── wordpress/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── mainwp_client.py     # MainWP REST API client
│   │   ├── site_crawl.py        # Basic site crawl
│   │   ├── php_check.py         # PHP error log analysis
│   │   ├── security_scan.py     # Check for known malware patterns
│   │   └── form_test.py         # CF7/form submission testing
│   ├── research/
│   │   ├── __init__.py
│   │   ├── SKILL.md
│   │   ├── web_lookup.py        # Web search via Claude API
│   │   ├── doc_search.py        # Search internal docs/notes
│   │   └── changelog_check.py   # Check plugin/platform changelogs
│   └── qa/
│       ├── __init__.py
│       ├── SKILL.md
│       ├── visual_regression.py  # Screenshot comparison, layout shifts, overlaps
│       ├── broken_links.py       # Crawl and detect 4xx/5xx links
│       ├── form_test.py          # CF7/form structure, submission, validation
│       ├── redirect_audit.py     # Redirect chains, domain match, status codes
│       ├── responsive_check.py   # Mobile/tablet/desktop viewport testing
│       ├── console_errors.py     # JS console error capture via headless browser
│       ├── layout_check.py       # Overlapping elements, text overflow, broken images
│       ├── accessibility.py      # ARIA labels, form labels, touch targets, contrast
│       ├── navigation_test.py    # Menu functionality, link visibility, hamburger menus
│       ├── seo_migration_qa.py   # Pre/post migration comparison (meta, schema, canonicals)
│       └── page_completeness.py  # Missing sections, empty containers, placeholder text
│
├── agents/                      # Shared agents (available to all projects)
│   ├── __init__.py
│   ├── base.py                  # Base agent class
│   ├── dispatcher.py            # Routes tasks > right agent
│   ├── devops.py                # Infrastructure monitoring & self-healing
│   ├── seo_auditor.py           # Full SEO audit orchestration
│   ├── reporter.py              # Report generation workflows
│   ├── investigator.py          # Research & troubleshooting
│   └── site_doctor.py           # Diagnose and fix site issues
│
├── projects/                    # Sub-projects (active work, each with own skills/data)
│   ├── _template/               # Copy this to start a new project
│   │   ├── PROJECT.md
│   │   ├── skills/
│   │   │   └── .gitkeep
│   │   ├── agents/              # Optional project-specific agent configs
│   │   │   └── .gitkeep
│   │   ├── data/
│   │   │   └── .gitkeep
│   │   └── outputs/
│   │       └── .gitkeep
│   │
│   ├── cloudflare-o2o-rollout/
│   │   ├── PROJECT.md
│   │   ├── skills/
│   │   │   ├── o2o_batch_deploy.py
│   │   │   ├── o2o_performance.py
│   │   │   └── challenge_mode.py
│   │   ├── data/
│   │   │   ├── rollout_tracker.json
│   │   │   └── perf_baselines.json
│   │   └── outputs/
│   │
│   ├── bot-traffic-mitigation/
│   │   ├── PROJECT.md
│   │   ├── skills/
│   │   │   ├── cpu_spike_detector.py
│   │   │   ├── bot_ip_blocker.py
│   │   │   └── traffic_classifier.py
│   │   └── data/
│   │       └── known_bot_patterns.json
│   │
│   ├── rankmath-seopress-migration/
│   │   ├── PROJECT.md
│   │   ├── skills/
│   │   │   ├── meta_transfer.py
│   │   │   ├── redirect_mapper.py
│   │   │   └── migration_validator.py
│   │   └── data/
│   │       └── migration_status.json
│   │
│   └── _archive/                # Completed projects (excluded from skill discovery)
│       ├── sandiegoskin-migration/
│       └── dns-route53-to-cloudflare/
│
├── builds-reference/            # Past builds (read-only context for Claude Code)
│   ├── README.md                # Index of what each build contains
│   ├── wordpress-mcp-server/
│   ├── ghl-mcp-server/
│   ├── pulse-internal-tools/
│   ├── n8n-workflows/
│   └── cloudflare-scripts/
│
├── cli/
│   ├── __init__.py
│   ├── main.py                  # Entry point (Typer app)
│   └── commands/
│       ├── __init__.py
│       ├── run.py               # Run a skill directly
│       ├── ask.py               # Natural language > dispatcher
│       ├── agent.py             # Agent management commands
│       ├── project.py           # Project management (new, list, archive, promote)
│       ├── status.py            # System status, recent runs
│       └── config.py            # Config management
│
├── # No automation/scheduler — all on-demand via CLI or Claude Code
│
├── data/                        # Global data (shared across all projects)
│   ├── sites.json
│   ├── accounts.json
│   ├── checklists/
│   │   ├── service-page.yml
│   │   ├── location-page.yml
│   │   ├── homepage.yml
│   │   ├── blog-post.yml
│   │   └── doctor-bio.yml
│   └── standards/
│       ├── required-plugins.yml
│       ├── cf-config.yml
│       └── seo-defaults.yml
│
├── templates/
│   ├── monthly-report.md
│   ├── performance-comparison.md
│   └── audit-report.md
│
├── logs/
│   └── .gitkeep
│
└── tests/
    ├── test_skills/
    ├── test_agents/
    └── fixtures/
```

---

## 3. Project System

### 3.1 How Projects Work

Projects are sub-folders under `projects/` that organize related work. Each project:
- Has its own `PROJECT.md` with context, goals, and status
- Can define project-specific skills in `skills/`
- Can override or extend agent behavior via `agents/` configs
- Stores project-specific data in `data/` and outputs in `outputs/`
- Shares the global `core/`, `agents/`, and `cli/`

### 3.2 Skill Namespacing

Skills are namespaced to avoid conflicts:

| Location | Namespace | Example |
|----------|-----------|---------|
| `skills/cloudflare/audit_config.py` | `cloudflare.audit_config` | Global CF audit |
| `projects/cf-o2o/skills/o2o_batch_deploy.py` | `project:cf-o2o.o2o_batch_deploy` | Project-specific |
| `projects/bot-mitigation/skills/cpu_spike_detector.py` | `project:bot-mitigation.cpu_spike_detector` | Project-specific |

The `project:` prefix makes it clear where a skill lives. Agents can use both global and project skills.

### 3.3 Skill Discovery Order

The registry discovers skills in this order:
1. `skills/` - global skills (always loaded)
2. `projects/*/skills/` - all active project skills (loaded with namespace)
3. `projects/_archive/` - **excluded** from discovery (code remains for reference)

### 3.4 Skill Promotion

When a project skill proves useful beyond its project, promote it to global:

```bash
nkp project promote cf-o2o o2o_batch_deploy --to cloudflare
# Moves: projects/cf-o2o/skills/o2o_batch_deploy.py > skills/cloudflare/o2o_batch_deploy.py
```

### 3.5 PROJECT.md Template

Every project has a `PROJECT.md`:

```markdown
# Project: [Name]

## Status
<!-- active | paused | completed | archived -->
active

## Overview
What this project is about, why it exists, what problem it solves.

## Goals
- [ ] Goal 1
- [ ] Goal 2
- [ ] Goal 3

## Scope
Which sites/accounts/domains this project covers.

## Skills
List of project-specific skills and what they do:
- `skill_name.py` - description
- `skill_name.py` - description

## Agent Config
Any project-specific agent behavior (optional):
- DevOps agent should prioritize X when working on this project
- SEO agent should use checklist Y

## Data Files
- `data/file.json` - what it contains

## Dependencies
External APIs, tools, or global skills this project depends on.

## Timeline
- YYYY-MM-DD: Started
- YYYY-MM-DD: Milestone reached

## Notes
Any context, gotchas, or lessons learned.
```

### 3.6 Project CLI Commands

```bash
nkp project new my-new-project           # Create from template
nkp project list                          # List active projects
nkp project info cf-o2o                   # Show project details
nkp project archive sandiegoskin-migration # Move to _archive
nkp project unarchive sandiegoskin-migration
nkp skills --project cf-o2o              # List project skills
fleet run project:cf-o2o.o2o_batch_deploy --target account-3
nkp ask "deploy O2O to remaining sites" --project cf-o2o
```

### 3.7 Project Context in Agent Runs

When `--project` is passed to `nkp ask`, the dispatcher:
1. Reads the project's `PROJECT.md` and injects it into the agent's system prompt
2. Prioritizes that project's skills (listed first in available skills)
3. Scopes data lookups to the project's `data/` folder first, then global `data/`
4. Saves outputs to the project's `outputs/` folder

Without `--project`, agents use global skills and data only.

---

## 4. Core Components

### 4.1 Skill Interface (skills/base.py)

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from enum import Enum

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
    name: str = ""
    description: str = ""
    version: str = "1.0.0"
    required_inputs: list[str] = []
    optional_inputs: list[str] = []
    output_schema: dict = {}

    @abstractmethod
    async def run(self, **kwargs) -> SkillResult:
        pass

    async def validate_inputs(self, **kwargs) -> bool:
        missing = [k for k in self.required_inputs if k not in kwargs]
        if missing:
            raise ValueError(f"Missing required inputs: {missing}")
        return True

    def describe(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "required_inputs": self.required_inputs,
            "optional_inputs": self.optional_inputs,
            "output_schema": self.output_schema,
        }
```

### 4.2 Agent Loop (core/agent.py)

```python
import json
from core.llm import call_claude
from core.registry import get_skill
from pathlib import Path

class AgentLoop:
    """
    Base agent loop.
    Flow: Receive task > PLAN > ACT > OBSERVE > DECIDE > repeat until done
    """

    def __init__(self, name: str, available_skills: list[str], system_prompt: str = ""):
        self.name = name
        self.available_skills = available_skills
        self.system_prompt = system_prompt
        self.history = []
        self.execution_log = []

    async def run(self, task: str, context: dict = None, project: str = None) -> dict:
        skill_descriptions = []
        for skill_name in self.available_skills:
            skill = get_skill(skill_name)
            skill_descriptions.append(skill.describe())

        project_context = ""
        if project:
            project_context = load_project_context(project)

        planning_prompt = f"""You are the {self.name} agent.

Available skills:
{json.dumps(skill_descriptions, indent=2)}

{"Project context:" + chr(10) + project_context if project_context else ""}

Task: {task}
{"Additional context: " + json.dumps(context) if context else ""}

Respond with JSON:
{{
    "plan": ["step 1", "step 2", ...],
    "first_action": {{
        "skill": "skill.name",
        "inputs": {{"key": "value"}},
        "reasoning": "why this skill first"
    }}
}}

If the task is unclear:
{{
    "clarification_needed": "what you need to know"
}}"""

        plan_response = await call_claude(
            system=self.system_prompt,
            messages=[{"role": "user", "content": planning_prompt}],
            response_format="json"
        )
        plan = json.loads(plan_response)

        if "clarification_needed" in plan:
            return {"status": "needs_input", "question": plan["clarification_needed"]}

        max_iterations = 10
        for i in range(max_iterations):
            action = plan.get("first_action") if i == 0 else plan.get("next_action")
            if not action or action.get("done"):
                break

            skill = get_skill(action["skill"])
            result = await skill.run(**action["inputs"])
            self.execution_log.append({
                "step": i + 1,
                "skill": action["skill"],
                "inputs": action["inputs"],
                "result_status": result.status.value,
                "result_message": result.message,
            })

            observe_prompt = f"""Skill `{action['skill']}` completed.
Result: status={result.status.value}, data={json.dumps(result.data) if result.data else 'None'}, message={result.message}, errors={result.errors}, suggestions={result.suggestions}
Steps completed: {i + 1}

Respond with JSON - either next action or done:
{{"next_action": {{"skill": "name", "inputs": {{}}, "reasoning": "why"}}, "observations": "..."}}
OR
{{"next_action": {{"done": true}}, "summary": "...", "findings": [...], "recommendations": [...]}}"""

            self.history.append({"role": "user", "content": observe_prompt})
            response = await call_claude(
                system=self.system_prompt,
                messages=self.history,
                response_format="json"
            )
            self.history.append({"role": "assistant", "content": response})
            plan = json.loads(response)

        return {
            "status": "complete",
            "summary": plan.get("summary", ""),
            "findings": plan.get("findings", []),
            "recommendations": plan.get("recommendations", []),
            "execution_log": self.execution_log,
        }

def load_project_context(project_name: str) -> str:
    project_md = Path(f"projects/{project_name}/PROJECT.md")
    if project_md.exists():
        return project_md.read_text()
    return ""
```

### 4.3 Claude API Client (core/llm.py)

```python
import httpx
import os

CLAUDE_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
DEFAULT_MODEL = "claude-sonnet-4-20250514"

async def call_claude(
    system: str = "",
    messages: list[dict] = None,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 4096,
    response_format: str = "text",
    tools: list[dict] = None,
) -> str:
    headers = {
        "x-api-key": CLAUDE_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": messages or [],
    }
    if system:
        if response_format == "json":
            system += "\n\nRespond ONLY with valid JSON. No markdown, no backticks, no preamble."
        body["system"] = system
    if tools:
        body["tools"] = tools

    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://api.anthropic.com/v1/messages",
            headers=headers, json=body, timeout=120,
        )
        response.raise_for_status()
        data = response.json()

    text_parts = [block["text"] for block in data["content"] if block["type"] == "text"]
    result = "\n".join(text_parts)
    if response_format == "json":
        result = result.strip().removeprefix("```json").removesuffix("```").strip()
    return result
```

### 4.4 Skill Registry (core/registry.py)

```python
import importlib
from pathlib import Path
from skills.base import BaseSkill

_registry: dict[str, BaseSkill] = {}

def register_skill(skill: BaseSkill, namespace: str = None):
    name = f"{namespace}.{skill.name}" if namespace else skill.name
    skill.name = name
    _registry[name] = skill

def get_skill(name: str) -> BaseSkill:
    if name not in _registry:
        raise KeyError(f"Skill '{name}' not found. Available: {list(_registry.keys())}")
    return _registry[name]

def list_skills(domain: str = None, project: str = None) -> list[dict]:
    skills = []
    for name, skill in _registry.items():
        if domain and not name.startswith(domain) and not name.startswith(f"project:{domain}"):
            continue
        if project and not name.startswith(f"project:{project}"):
            continue
        skills.append(skill.describe())
    return skills

def discover_skills(skills_dir: str = "skills", projects_dir: str = "projects"):
    # 1. Global skills
    _discover_from_dir(Path(skills_dir))
    # 2. Project skills (skip _archive, _template)
    projects_path = Path(projects_dir)
    if projects_path.exists():
        for project_dir in sorted(projects_path.iterdir()):
            if not project_dir.is_dir() or project_dir.name.startswith("_"):
                continue
            project_skills_dir = project_dir / "skills"
            if project_skills_dir.exists():
                _discover_from_dir(
                    project_skills_dir,
                    namespace=f"project:{project_dir.name}",
                    module_prefix=f"projects.{project_dir.name}.skills"
                )

def _discover_from_dir(skills_path: Path, namespace: str = None, module_prefix: str = None):
    if module_prefix is None:
        module_prefix = "skills"
    # Flat files
    for file in skills_path.glob("*.py"):
        if file.name.startswith("_") or file.name in ("base.py", "client.py"):
            continue
        _load_skill_module(f"{module_prefix}.{file.stem}", namespace)
    # Domain subdirectories
    for domain_dir in skills_path.iterdir():
        if not domain_dir.is_dir() or domain_dir.name.startswith("_"):
            continue
        for file in domain_dir.glob("*.py"):
            if file.name.startswith("_") or file.name == "client.py":
                continue
            _load_skill_module(f"{module_prefix}.{domain_dir.name}.{file.stem}", namespace)

def _load_skill_module(module_path: str, namespace: str = None):
    try:
        module = importlib.import_module(module_path)
        for attr_name in dir(module):
            attr = getattr(module, attr_name)
            if (isinstance(attr, type) and issubclass(attr, BaseSkill)
                and attr is not BaseSkill and attr.name):
                register_skill(attr(), namespace)
    except Exception as e:
        print(f"Warning: Could not load skill {module_path}: {e}")
```

### 4.5 CLI Entry Point (cli/main.py)

```python
import typer
import asyncio
from pathlib import Path
from rich.console import Console
from rich.table import Table
from core.registry import discover_skills, list_skills, get_skill
from agents.dispatcher import dispatch

app = typer.Typer(name="fleet", help="Fleet Ops Agent System")
project_app = typer.Typer(help="Project management")
app.add_typer(project_app, name="project")
console = Console()

@app.command()
def run(
    skill_name: str = typer.Argument(help="Skill to run"),
    target: str = typer.Option(None, "--target", "-t"),
    output: str = typer.Option("console", "--output", "-o"),
):
    discover_skills()
    skill = get_skill(skill_name)
    result = asyncio.run(skill.run(target=target))
    _display_result(result, output)

@app.command()
def ask(
    task: str = typer.Argument(help="Describe what you need"),
    project: str = typer.Option(None, "--project", "-p"),
):
    discover_skills()
    result = asyncio.run(dispatch(task, project=project))
    _display_result(result, "console")

@app.command()
def skills(
    domain: str = typer.Option(None, "--domain", "-d"),
    project: str = typer.Option(None, "--project", "-p"),
):
    discover_skills()
    table = Table(title="Available Skills")
    table.add_column("Name", style="bold")
    table.add_column("Description")
    for s in list_skills(domain=domain, project=project):
        table.add_row(s["name"], s["description"])
    console.print(table)

@app.command()
def status():
    discover_skills()
    all_skills = list_skills()
    projects = _get_active_projects()
    console.print(f"[bold]Fleet Ops Agent System[/bold]")
    console.print(f"  Skills loaded: {len(all_skills)}")
    console.print(f"  Active projects: {len(projects)}")
    for p in projects:
        console.print(f"    - {p}")

@project_app.command("new")
def project_new(name: str):
    import shutil
    src, dst = Path("projects/_template"), Path(f"projects/{name}")
    if dst.exists():
        console.print(f"[red]Project '{name}' already exists[/red]")
        raise typer.Exit(1)
    shutil.copytree(src, dst)
    console.print(f"[green]Created project: {name}[/green]")

@project_app.command("list")
def project_list():
    for p in _get_active_projects():
        console.print(f"  [bold]{p}[/bold]")

@project_app.command("info")
def project_info(name: str):
    md = Path(f"projects/{name}/PROJECT.md")
    if md.exists():
        console.print(md.read_text())

@project_app.command("archive")
def project_archive(name: str):
    import shutil
    src, dst = Path(f"projects/{name}"), Path(f"projects/_archive/{name}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    console.print(f"[yellow]Archived: {name}[/yellow]")

@project_app.command("promote")
def project_promote(project: str, skill: str, to_domain: str = typer.Option(..., "--to")):
    import shutil
    src = Path(f"projects/{project}/skills/{skill}.py")
    dst = Path(f"skills/{to_domain}/{skill}.py")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(src), str(dst))
    console.print(f"[green]Promoted: project:{project}.{skill} > {to_domain}.{skill}[/green]")

def _get_active_projects() -> list[str]:
    d = Path("projects")
    return [p.name for p in sorted(d.iterdir()) if p.is_dir() and not p.name.startswith("_")] if d.exists() else []

def _display_result(result, fmt):
    if fmt == "json":
        import json
        console.print_json(json.dumps(result.__dict__ if hasattr(result, '__dict__') else result))
    else:
        console.print(result)

if __name__ == "__main__":
    app()
```

---

## 5. Configuration

### 5.1 Environment Variables (.env)

```bash
ANTHROPIC_API_KEY=sk-ant-...
CF_API_TOKEN=...
CF_ACCOUNT_ID=...
WPE_API_USER=...
WPE_API_PASSWORD=...
MAINWP_URL=https://your-mainwp-dashboard.com
MAINWP_API_KEY=...
GOOGLE_API_KEY=...
SLACK_WEBHOOK_URL=...
LOG_LEVEL=INFO
LOG_DIR=./logs
```

### 5.2 Site Inventory (data/sites.json)

```json
{
  "sites": [
    {
      "domain": "drjones.com",
      "wpe_account": "account-1",
      "wpe_install": "drjones",
      "cf_zone_id": "abc123...",
      "client_name": "Dr. Jones",
      "specialty": "plastic_surgery",
      "theme": "divi",
      "seo_plugin": "seopress",
      "active": true
    }
  ]
}
```

### 5.3 Account Mappings (data/accounts.json)

```json
{
  "wpengine": {
    "account-1": { "id": "...", "label": "ACME 1", "site_count": 42 },
    "account-2": { "id": "...", "label": "ACME 2", "site_count": 45 },
    "account-3": { "id": "...", "label": "ACME 3", "site_count": 40 },
    "account-4": { "id": "...", "label": "ACME 4", "site_count": 38 },
    "account-5": { "id": "...", "label": "ACME 5", "site_count": 41 },
    "account-6": { "id": "...", "label": "ACME 6", "site_count": 42 }
  }
}
```

---

## 6. Build Order

### Phase 1: Foundation
1. `core/config.py` - env loading, site/account config
2. `core/llm.py` - Claude API wrapper
3. `core/logger.py` - structured logging
4. `core/errors.py` - custom exceptions
5. `core/output.py` - Rich-based CLI output
6. `skills/base.py` - skill interface
7. `core/registry.py` - skill discovery (global + project namespacing)
8. `cli/main.py` - CLI with run, skills, status, project commands
9. `data/sites.json` + `data/accounts.json` - starter data
10. `projects/_template/` - project template

**Milestone:** `nkp skills`, `nkp project list`, `nkp project new test` all work.

### Phase 2: Cloudflare Skills
1. `skills/cloudflare/client.py` - CF API client
2. `skills/cloudflare/audit_config.py` - Full zone audit
3. `skills/cloudflare/o2o_verify.py` - O2O verification
4. `skills/cloudflare/check_waf.py` - WAF rules audit
5. `skills/cloudflare/purge_cache.py` - Cache purge
6. `skills/cloudflare/bot_analysis.py` - Bot traffic patterns
7. `skills/cloudflare/security_headers.py` - Headers check
8. `skills/cloudflare/dns_check.py` - DNS validation
9. `skills/cloudflare/SKILL.md`

**Milestone:** `fleet run cloudflare.audit_config --target drjones.com` works.

### Phase 3: WP Engine Skills
1. `skills/wpengine/client.py` - WPE API client
2. `skills/wpengine/site_health.py` - Health overview
3. `skills/wpengine/cpu_monitor.py` - CPU + alerting
4. `skills/wpengine/backup.py` - Backups
5. `skills/wpengine/cache_manage.py` - Cache management
6. `skills/wpengine/plugin_audit.py` - Plugin comparison
7. `skills/wpengine/install_info.py` - Install details
8. `skills/wpengine/environment.py` - Staging vs prod
9. `skills/wpengine/SKILL.md`

**Milestone:** `fleet run wpengine.site_health --target account-3` works.

### Phase 4: Agent System
1. `core/agent.py` - Base agent loop with project context
2. `agents/base.py` - Agent base class
3. `agents/dispatcher.py` - NL > agent routing with --project
4. `agents/devops.py` - DevOps agent
5. `agents/site_doctor.py` - Diagnose + fix
6. `cli/commands/ask.py` - Wire up `nkp ask`

**Milestone:** `nkp ask "check drjones.com health"` orchestrates skills.

### Phase 5: SEO Skills
1-7. SEO skills + auditor agent + SKILL.md

**Milestone:** `nkp ask "full SEO audit of drjones.com/rhinoplasty"` works.

### Phase 6: QA Skills & Agents
1. `skills/qa/broken_links.py` - Crawl site, detect 4xx/5xx
2. `skills/qa/redirect_audit.py` - Chains, domain match, status codes
3. `skills/qa/form_test.py` - CF7 structure, submission, validation testing
4. `skills/qa/console_errors.py` - Headless browser JS error capture
5. `skills/qa/visual_regression.py` - Screenshot diff, layout shift detection
6. `skills/qa/layout_check.py` - Overlaps, overflow, broken images
7. `skills/qa/responsive_check.py` - Mobile/tablet/desktop viewport
8. `skills/qa/accessibility.py` - ARIA, labels, touch targets, contrast
9. `skills/qa/navigation_test.py` - Menus, links, hamburger
10. `skills/qa/seo_migration_qa.py` - Pre/post migration comparison
11. `skills/qa/page_completeness.py` - Missing sections, placeholders
12. `agents/qa_auditor.py` - Full-site QA orchestration agent
13. `agents/qa_migration.py` - Migration-specific QA agent
14. `skills/qa/SKILL.md`

**Milestone:** `nkp ask "full QA check on drjones.com"` runs visual, links, forms, responsive, console errors and generates report.
**Milestone:** `nkp ask "validate migration for drjones.com" --project rankmath-seopress-migration` captures baseline, compares post-migration, generates diff report.

### Phase 7: Reporting & Automation
1-5. Reporting skills + reporter agent + scheduler + jobs

**Milestone:** Scheduled health checks and on-demand reports.

---

## 7. Agent Definitions

### DevOps Agent
Skills: `cloudflare.*`, `wpengine.*`, `wordpress.php_check`, `wordpress.security_scan`
Self-healing: High CPU > bot check > block IPs > purge cache > verify > Slack notify

### SEO Auditor Agent
Skills: `seo.*`, `wordpress.site_crawl`, `research.web_lookup`
Runs page-type checklists, cross-references PageSpeed, generates prioritized fixes.

### Site Doctor Agent
Skills: All available. Takes a problem description, investigates systematically, attempts fixes, reports.

### Reporter Agent
Skills: `reporting.*`, `seo.pagespeed`, `wpengine.site_health`, `cloudflare.audit_config`
Monthly reports, before/after comparisons, executive summaries. Output: md, pdf, docx.

### Investigator Agent
Skills: `research.*`, all diagnostic skills.
Looks up changelogs, researches best practices, compares configs, documents findings.

### QA Auditor Agent
Skills: `qa.*`, `wordpress.site_crawl`, `seo.meta_audit`
Full-site QA orchestration. Runs visual regression, broken links, form tests, responsive checks, console errors, layout validation, and accessibility in parallel where possible. Generates prioritized issue report with screenshots. Supports pre/post deployment comparison mode.
Self-healing: Broken form detected > check CF7 config > verify WAF rules > test submission > report fix or escalate.

### QA Migration Agent
Skills: `qa.seo_migration_qa`, `qa.redirect_audit`, `qa.broken_links`, `qa.page_completeness`, `seo.*`
Specialized for RankMath > SEOPress migrations and site migrations. Captures pre-migration baseline, validates post-migration integrity (meta tags, schema, canonicals, redirects, internal links). Runs iterative rescans after fixes to track improvement. Generates HTML comparison report.

### Dispatcher
Routes NL tasks to the right agent. Reads project context if --project passed.
Routing hints: "QA", "check", "broken links", "forms", "visual", "layout", "responsive", "migration validate" → QA agents. Migration-specific keywords → QA Migration Agent. General QA → QA Auditor Agent.

---

## 8. Coding Conventions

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

---

## 9. Self-Healing Pattern

Detect > Diagnose > Fix > Verify > Report

```python
async def handle_cpu_spike(site, cpu_percent):
    bot_result = await get_skill("cloudflare.bot_analysis").run(target=site, timeframe="1h")
    if bot_result.data.get("bot_percentage", 0) > 60:
        await get_skill("cloudflare.check_waf").run(target=site, action="block_top_bot_ips", count=10)
        await get_skill("cloudflare.purge_cache").run(target=site)
    else:
        await get_skill("wpengine.cache_manage").run(target=site, action="purge")
    await asyncio.sleep(60)
    health = await get_skill("wpengine.site_health").run(target=site)
    if health.data["cpu_percent"] < 70:
        notify_slack(f"Resolved: {site} CPU {cpu_percent}% > {health.data['cpu_percent']}%")
    else:
        notify_slack(f"ALERT: {site} CPU still high. Manual review needed.")
```

---

## 10. builds-reference/ Usage

Read-only context for Claude Code. Contains past builds (MCP servers, n8n workflows, CF scripts, Pulse tools). Claude Code references these for API patterns, coding style, and reusable logic.

---

## 11. Example Usage

```bash
# Skills
fleet run cloudflare.audit_config --target drjones.com
fleet run wpengine.site_health --target account-3
fleet run project:cf-o2o.o2o_batch_deploy --target account-4
nkp skills --domain cloudflare
nkp skills --project cf-o2o

# Agents
nkp ask "check all account-3 sites for high CPU"
nkp ask "deploy O2O to remaining sites" --project cf-o2o
nkp ask "drjones.com contact form broken, investigate"

# QA
fleet run qa.broken_links --target drjones.com
fleet run qa.visual_regression --target drjones.com --baseline latest
fleet run qa.form_test --target drjones.com
nkp ask "full QA audit of drjones.com"
nkp ask "check all account-2 sites for broken links"
nkp ask "validate migration for drjones.com" --project rankmath-seopress-migration
nkp ask "compare drjones.com before and after deploy"

# Projects
nkp project new wp-rocket-optimization
nkp project list
nkp project archive dns-route53-to-cloudflare
nkp project promote cf-o2o o2o_batch_deploy --to cloudflare
```

---

## 12. Dependencies

```
httpx>=0.27.0
typer>=0.12.0
rich>=13.0
pydantic>=2.0
python-dotenv>=1.0
pyyaml>=6.0
tenacity>=8.0
# Optional
beautifulsoup4
lxml
# QA skills
playwright>=1.40
Pillow>=10.0          # Screenshot comparison
pixelmatch>=0.3       # Visual diff
```

---

## 13. Claude Code Instructions

1. Always read relevant SKILL.md before modifying a skill
2. Read PROJECT.md when working within a project
3. Follow SkillResult pattern - every skill returns SkillResult
4. Keep skills atomic - one skill, one thing
5. Use namespacing - project skills are `project:name.skill`
6. Test with `fleet run` after building each skill
7. Update SKILL.md when adding skills
8. Use existing API clients (skills/domain/client.py)
9. Log everything
10. Self-healing actions must be reversible or notify first
11. Update dispatcher when adding agents
12. Check builds-reference/ before building integrations from scratch
13. Project skills can be promoted to global when proven

### the toolkit Context

ACME Co. 200+ WordPress sites for doctors (plastic surgery, dermatology, med spas).

Stack: WordPress on WP Engine (account-1-6), Divi theme, SEOPress, Cloudflare O2O, MainWP, GoHighLevel CRM, Contact Form 7.

Common issues: bot CPU spikes (89-99%), CF7 403/404 after WAF changes, Perfmatters/reCAPTCHA conflicts, DNS migration issues, PHP errors, security breaches, SEO regressions, PageSpeed optimization.

### Workflow

1. Open Claude Code in wp-fleet-toolkit/ root
2. It reads BLUEPRINT.md for context
3. Work on a project: "Read projects/cf-o2o/PROJECT.md and build the batch deploy skill"
4. Work on global: "Build the Cloudflare API client"
5. Reference past work: "Check builds-reference/cloudflare-scripts/"
6. Promote: "Move project:cf-o2o.o2o_batch_deploy to global cloudflare"

# Phase 1: Foundation + Agent Core — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the core infrastructure, skill interface, agent loop, dispatcher, pipeline system, and CLI — so that `nkp skills`, `fleet run`, `nkp ask`, and `nkp pipeline` all work. Domain-specific skills (cloudflare, wpengine, qa, seo) come in later plans — this plan uses simple example skills to prove the system works end-to-end.

**Architecture:** Python async modules with a shared core (config, LLM, registry, logging). Skills are atomic async functions returning SkillResult. Agents orchestrate skills via Claude API reasoning in a plan-act-observe-decide loop. Pipelines chain agents sequentially. CLI built with Typer + Rich.

**Tech Stack:** Python 3.11+, httpx, typer, rich, pydantic, python-dotenv, pyyaml, tenacity, pytest, pytest-asyncio, respx

---

## File Structure

```
wp-fleet-toolkit/
├── pyproject.toml              # Project config, dependencies, entry point
├── .env.example                # Template for required env vars
├── core/
│   ├── __init__.py
│   ├── config.py               # Env loading, site/account config lookup
│   ├── llm.py                  # Claude API client wrapper
│   ├── registry.py             # Skill discovery + namespacing
│   ├── logger.py               # Structured logging with agent traces
│   ├── errors.py               # Custom exceptions
│   └── output.py               # Rich-based CLI output helpers
├── skills/
│   ├── __init__.py
│   ├── base.py                 # BaseSkill, SkillResult, SkillStatus
│   └── example/
│       ├── __init__.py
│       ├── ping.py             # Example skill: HTTP ping a site
│       └── echo.py             # Example skill: echo inputs back
├── agents/
│   ├── __init__.py
│   ├── base.py                 # AgentLoop class
│   ├── dispatcher.py           # NL routing to right agent
│   └── pipeline.py             # Pipeline: chain agents sequentially
├── cli/
│   ├── __init__.py
│   └── main.py                 # Typer app: run, ask, skills, status, project, pipeline
├── data/
│   ├── sites.json              # Starter site inventory (5 example sites)
│   └── accounts.json           # 6 WPE account mappings
├── projects/
│   └── _template/
│       ├── PROJECT.md
│       ├── skills/
│       │   └── .gitkeep
│       ├── agents/
│       │   └── .gitkeep
│       ├── data/
│       │   └── .gitkeep
│       └── outputs/
│           └── .gitkeep
└── tests/
    ├── __init__.py
    ├── conftest.py             # Shared fixtures
    ├── test_skills/
    │   ├── __init__.py
    │   ├── test_base.py        # SkillResult, BaseSkill
    │   ├── test_ping.py        # Ping skill
    │   └── test_echo.py        # Echo skill
    ├── test_core/
    │   ├── __init__.py
    │   ├── test_config.py
    │   ├── test_registry.py
    │   ├── test_llm.py
    │   └── test_logger.py
    └── test_agents/
        ├── __init__.py
        ├── test_base_agent.py
        ├── test_dispatcher.py
        └── test_pipeline.py
```

---

### Task 1: Project Scaffolding

**Files:**
- Create: `pyproject.toml`
- Create: `.env.example`
- Create: `core/__init__.py`
- Create: `skills/__init__.py`
- Create: `agents/__init__.py`
- Create: `cli/__init__.py`
- Create: `tests/__init__.py`
- Create: `tests/conftest.py`

- [ ] **Step 1: Create pyproject.toml**

```toml
[build-system]
requires = ["setuptools>=68.0"]
build-backend = "setuptools.backends._legacy:_Backend"

[project]
name = "wp-fleet-toolkit"
version = "0.1.0"
description = "AI-powered operations toolkit for ACME Co"
requires-python = ">=3.11"
dependencies = [
    "httpx>=0.27.0",
    "typer>=0.12.0",
    "rich>=13.0",
    "pydantic>=2.0",
    "python-dotenv>=1.0",
    "pyyaml>=6.0",
    "tenacity>=8.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
    "respx>=0.21",
]

[project.scripts]
nkp = "cli.main:app"

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

- [ ] **Step 2: Create .env.example**

```bash
ANTHROPIC_API_KEY=sk-ant-...
CF_API_TOKEN=
CF_ACCOUNT_ID=
WPE_API_USER=
WPE_API_PASSWORD=
MAINWP_URL=
MAINWP_API_KEY=
GOOGLE_API_KEY=
SLACK_WEBHOOK_URL=
LOG_LEVEL=INFO
```

- [ ] **Step 3: Create empty __init__.py files and conftest**

Create empty `__init__.py` in: `core/`, `skills/`, `agents/`, `cli/`, `tests/`, `tests/test_skills/`, `tests/test_core/`, `tests/test_agents/`.

Create `tests/conftest.py`:

```python
import os
import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-key")
os.environ.setdefault("LOG_LEVEL", "DEBUG")
```

- [ ] **Step 4: Install project in dev mode**

Run: `cd d:/wp-fleet-toolkit && pip install -e ".[dev]"`
Expected: installs successfully, `nkp --help` shows Typer help (will fail until CLI is built — that's ok)

- [ ] **Step 5: Commit**

```bash
git init
git add pyproject.toml .env.example core/__init__.py skills/__init__.py agents/__init__.py cli/__init__.py tests/
git commit -m "chore: scaffold wp-fleet-toolkit project structure"
```

---

### Task 2: Custom Exceptions (core/errors.py)

**Files:**
- Create: `core/errors.py`
- Create: `tests/test_core/__init__.py` (if not exists)

- [ ] **Step 1: Create core/errors.py**

```python
class ToolkitError(Exception):
    """Base exception for all the toolkit operations."""
    pass


class SkillNotFoundError(ToolkitError):
    """Raised when a skill is not found in the registry."""

    def __init__(self, name: str, available: list[str] | None = None):
        self.name = name
        self.available = available or []
        msg = f"Skill '{name}' not found."
        if self.available:
            msg += f" Available: {', '.join(self.available[:10])}"
        super().__init__(msg)


class ConfigError(ToolkitError):
    """Raised for configuration problems (missing env vars, bad config files)."""
    pass


class LLMError(ToolkitError):
    """Raised when Claude API calls fail after retries."""
    pass


class AgentError(ToolkitError):
    """Raised when an agent encounters an unrecoverable problem."""
    pass


class PipelineError(ToolkitError):
    """Raised when a pipeline step fails and cannot continue."""
    pass
```

- [ ] **Step 2: Commit**

```bash
git add core/errors.py
git commit -m "feat: add custom exception hierarchy"
```

---

### Task 3: Structured Logging (core/logger.py)

**Files:**
- Create: `core/logger.py`
- Create: `tests/test_core/test_logger.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_core/test_logger.py
import logging
from core.logger import get_logger


def test_get_logger_returns_named_logger():
    log = get_logger("test.module")
    assert log.name == "nkp.test.module"
    assert isinstance(log, logging.Logger)


def test_get_logger_has_handler():
    log = get_logger("test.handler")
    # Should have at least one handler (console)
    assert len(log.handlers) >= 1 or len(logging.getLogger("fleet").handlers) >= 1


def test_agent_trace_logger():
    log = get_logger("agent.devops", agent_run_id="run-123")
    assert log.name == "nkp.agent.devops"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_core/test_logger.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'core.logger'`

- [ ] **Step 3: Write implementation**

```python
# core/logger.py
import logging
import os
import json
from datetime import datetime, timezone


_configured = False


def _configure_root():
    global _configured
    if _configured:
        return
    _configured = True

    root = logging.getLogger("fleet")
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    root.setLevel(getattr(logging, level, logging.INFO))

    if not root.handlers:
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        ))
        root.addHandler(console)


def get_logger(name: str, agent_run_id: str | None = None) -> logging.Logger:
    """Get a namespaced logger under 'fleet.' prefix."""
    _configure_root()
    logger = logging.getLogger(f"fleet.{name}")
    if agent_run_id:
        logger = logging.LoggerAdapter(logger, {"agent_run_id": agent_run_id})  # type: ignore
    return logger  # type: ignore
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_core/test_logger.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add core/logger.py tests/test_core/test_logger.py
git commit -m "feat: add structured logging with nkp namespace"
```

---

### Task 4: Config Loading (core/config.py)

**Files:**
- Create: `core/config.py`
- Create: `data/sites.json`
- Create: `data/accounts.json`
- Create: `tests/test_core/test_config.py`

- [ ] **Step 1: Create starter data files**

`data/sites.json`:
```json
{
  "sites": [
    {
      "domain": "example-plastics.com",
      "wpe_account": "account-1",
      "wpe_install": "exampleplastics",
      "cf_zone_id": "",
      "client_name": "Example Plastics",
      "specialty": "plastic_surgery",
      "theme": "divi",
      "seo_plugin": "seopress",
      "active": true
    },
    {
      "domain": "example-derm.com",
      "wpe_account": "account-2",
      "wpe_install": "examplederm",
      "cf_zone_id": "",
      "client_name": "Example Dermatology",
      "specialty": "dermatology",
      "theme": "divi",
      "seo_plugin": "seopress",
      "active": true
    }
  ]
}
```

`data/accounts.json`:
```json
{
  "wpengine": {
    "account-1": { "id": "", "label": "ACME 1", "site_count": 42 },
    "account-2": { "id": "", "label": "ACME 2", "site_count": 45 },
    "account-3": { "id": "", "label": "ACME 3", "site_count": 40 },
    "account-4": { "id": "", "label": "ACME 4", "site_count": 38 },
    "account-5": { "id": "", "label": "ACME 5", "site_count": 41 },
    "account-6": { "id": "", "label": "ACME 6", "site_count": 42 }
  }
}
```

- [ ] **Step 2: Write the failing test**

```python
# tests/test_core/test_config.py
import json
import os
import pytest
from pathlib import Path
from core.config import ToolkitConfig


@pytest.fixture
def config_dir(tmp_path):
    sites = {
        "sites": [
            {"domain": "test.com", "wpe_account": "account-1", "wpe_install": "test", "active": True},
            {"domain": "inactive.com", "wpe_account": "account-1", "wpe_install": "inactive", "active": False},
        ]
    }
    accounts = {
        "wpengine": {
            "account-1": {"id": "acc1", "label": "Account 1", "site_count": 2}
        }
    }
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "sites.json").write_text(json.dumps(sites))
    (data_dir / "accounts.json").write_text(json.dumps(accounts))
    return tmp_path


def test_load_sites(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    sites = cfg.get_active_sites()
    assert len(sites) == 1
    assert sites[0]["domain"] == "test.com"


def test_get_site_by_domain(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    site = cfg.get_site("test.com")
    assert site is not None
    assert site["wpe_install"] == "test"


def test_get_site_not_found(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    assert cfg.get_site("nope.com") is None


def test_get_account(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    acc = cfg.get_account("account-1")
    assert acc["label"] == "Account 1"


def test_get_sites_by_account(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    sites = cfg.get_sites_by_account("account-1")
    assert len(sites) == 1
    assert sites[0]["domain"] == "test.com"


def test_env_var_access(config_dir):
    os.environ["ANTHROPIC_API_KEY"] = "sk-ant-test"
    cfg = ToolkitConfig(root_dir=config_dir)
    assert cfg.get_env("ANTHROPIC_API_KEY") == "sk-ant-test"
    assert cfg.get_env("NONEXISTENT", "default") == "default"
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_core/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 4: Write implementation**

```python
# core/config.py
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from core.errors import ConfigError
from core.logger import get_logger

log = get_logger("config")


class ToolkitConfig:
    """Loads and provides access to the toolkit configuration, sites, and accounts."""

    def __init__(self, root_dir: Path | str | None = None):
        self.root_dir = Path(root_dir) if root_dir else Path.cwd()
        load_dotenv(self.root_dir / ".env", override=False)
        self._sites = self._load_json("data/sites.json")
        self._accounts = self._load_json("data/accounts.json")

    def _load_json(self, relative_path: str) -> dict:
        path = self.root_dir / relative_path
        if not path.exists():
            log.warning(f"Config file not found: {path}")
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ConfigError(f"Invalid JSON in {path}: {e}")

    def get_active_sites(self) -> list[dict]:
        return [s for s in self._sites.get("sites", []) if s.get("active", True)]

    def get_site(self, domain: str) -> dict | None:
        for site in self._sites.get("sites", []):
            if site["domain"] == domain:
                return site
        return None

    def get_sites_by_account(self, account: str) -> list[dict]:
        return [
            s for s in self.get_active_sites()
            if s.get("wpe_account") == account
        ]

    def get_account(self, name: str) -> dict | None:
        return self._accounts.get("wpengine", {}).get(name)

    def get_all_accounts(self) -> dict:
        return self._accounts.get("wpengine", {})

    def get_env(self, key: str, default: str | None = None) -> str | None:
        return os.environ.get(key, default)

    def require_env(self, key: str) -> str:
        val = os.environ.get(key)
        if not val:
            raise ConfigError(f"Required environment variable '{key}' is not set")
        return val
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_core/test_config.py -v`
Expected: 6 passed

- [ ] **Step 6: Commit**

```bash
git add core/config.py data/sites.json data/accounts.json tests/test_core/test_config.py
git commit -m "feat: add config loading with site inventory and account mappings"
```

---

### Task 5: Skill Interface (skills/base.py)

**Files:**
- Create: `skills/base.py`
- Create: `tests/test_skills/test_base.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_skills/test_base.py
import pytest
from skills.base import BaseSkill, SkillResult, SkillStatus


class DummySkill(BaseSkill):
    name = "test.dummy"
    description = "A test skill"
    required_inputs = ["target"]
    optional_inputs = ["verbose"]

    async def run(self, **kwargs) -> SkillResult:
        target = kwargs["target"]
        return SkillResult(
            status=SkillStatus.SUCCESS,
            data={"target": target},
            message=f"Checked {target}",
        )


@pytest.mark.asyncio
async def test_skill_run_success():
    skill = DummySkill()
    result = await skill.run(target="example.com")
    assert result.status == SkillStatus.SUCCESS
    assert result.data["target"] == "example.com"
    assert result.message == "Checked example.com"
    assert result.errors == []
    assert result.suggestions == []


@pytest.mark.asyncio
async def test_skill_validate_inputs_passes():
    skill = DummySkill()
    await skill.validate_inputs(target="example.com")


@pytest.mark.asyncio
async def test_skill_validate_inputs_fails():
    skill = DummySkill()
    with pytest.raises(ValueError, match="Missing required inputs"):
        await skill.validate_inputs(verbose=True)


def test_skill_describe():
    skill = DummySkill()
    desc = skill.describe()
    assert desc["name"] == "test.dummy"
    assert desc["description"] == "A test skill"
    assert desc["required_inputs"] == ["target"]
    assert desc["optional_inputs"] == ["verbose"]


def test_skill_result_failure():
    result = SkillResult(
        status=SkillStatus.FAILURE,
        message="Connection failed",
        errors=["timeout after 30s"],
        suggestions=["Check if site is up"],
    )
    assert result.status == SkillStatus.FAILURE
    assert len(result.errors) == 1


def test_skill_status_values():
    assert SkillStatus.SUCCESS.value == "success"
    assert SkillStatus.FAILURE.value == "failure"
    assert SkillStatus.WARNING.value == "warning"
    assert SkillStatus.SKIPPED.value == "skipped"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_base.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# skills/base.py
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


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
            "version": self.version,
            "required_inputs": self.required_inputs,
            "optional_inputs": self.optional_inputs,
        }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_base.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add skills/base.py tests/test_skills/test_base.py
git commit -m "feat: add BaseSkill interface and SkillResult dataclass"
```

---

### Task 6: Example Skills (skills/example/)

**Files:**
- Create: `skills/example/__init__.py`
- Create: `skills/example/ping.py`
- Create: `skills/example/echo.py`
- Create: `tests/test_skills/test_ping.py`
- Create: `tests/test_skills/test_echo.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_skills/test_ping.py
import pytest
import respx
import httpx
from skills.example.ping import PingSkill
from skills.base import SkillStatus


@pytest.mark.asyncio
@respx.mock
async def test_ping_success():
    respx.get("https://example.com").mock(return_value=httpx.Response(200))
    skill = PingSkill()
    result = await skill.run(target="example.com")
    assert result.status == SkillStatus.SUCCESS
    assert result.data["status_code"] == 200


@pytest.mark.asyncio
@respx.mock
async def test_ping_failure():
    respx.get("https://down.com").mock(side_effect=httpx.ConnectError("refused"))
    skill = PingSkill()
    result = await skill.run(target="down.com")
    assert result.status == SkillStatus.FAILURE
    assert len(result.errors) > 0


@pytest.mark.asyncio
@respx.mock
async def test_ping_5xx():
    respx.get("https://broken.com").mock(return_value=httpx.Response(500))
    skill = PingSkill()
    result = await skill.run(target="broken.com")
    assert result.status == SkillStatus.WARNING
    assert result.data["status_code"] == 500
```

```python
# tests/test_skills/test_echo.py
import pytest
from skills.example.echo import EchoSkill
from skills.base import SkillStatus


@pytest.mark.asyncio
async def test_echo_returns_inputs():
    skill = EchoSkill()
    result = await skill.run(message="hello", extra="world")
    assert result.status == SkillStatus.SUCCESS
    assert result.data["message"] == "hello"
    assert result.data["extra"] == "world"


@pytest.mark.asyncio
async def test_echo_empty():
    skill = EchoSkill()
    result = await skill.run()
    assert result.status == SkillStatus.SUCCESS
    assert result.data == {}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_ping.py tests/test_skills/test_echo.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementations**

```python
# skills/example/__init__.py
```

```python
# skills/example/ping.py
import httpx
from skills.base import BaseSkill, SkillResult, SkillStatus


class PingSkill(BaseSkill):
    name = "example.ping"
    description = "HTTP ping a website and return status code + response time"
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        url = f"https://{target}" if not target.startswith("http") else target

        try:
            async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
                resp = await client.get(url)
            status_code = resp.status_code
            elapsed = resp.elapsed.total_seconds() if resp.elapsed else 0

            if status_code >= 500:
                return SkillResult(
                    status=SkillStatus.WARNING,
                    data={"status_code": status_code, "response_time": elapsed, "url": url},
                    message=f"{target} returned {status_code}",
                )
            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={"status_code": status_code, "response_time": elapsed, "url": url},
                message=f"{target} is up ({status_code}, {elapsed:.2f}s)",
            )
        except httpx.HTTPError as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"{target} is unreachable",
                errors=[str(e)],
                suggestions=["Check DNS", "Check if site is up"],
            )
```

```python
# skills/example/echo.py
from skills.base import BaseSkill, SkillResult, SkillStatus


class EchoSkill(BaseSkill):
    name = "example.echo"
    description = "Echo back all inputs — useful for testing agent orchestration"

    async def run(self, **kwargs) -> SkillResult:
        return SkillResult(
            status=SkillStatus.SUCCESS,
            data=dict(kwargs),
            message=f"Echoed {len(kwargs)} inputs",
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_ping.py tests/test_skills/test_echo.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add skills/example/ tests/test_skills/test_ping.py tests/test_skills/test_echo.py
git commit -m "feat: add example ping and echo skills"
```

---

### Task 7: Skill Registry (core/registry.py)

**Files:**
- Create: `core/registry.py`
- Create: `tests/test_core/test_registry.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_core/test_registry.py
import pytest
from core.registry import SkillRegistry
from skills.base import BaseSkill, SkillResult, SkillStatus


class FakeSkillA(BaseSkill):
    name = "fake.alpha"
    description = "Fake skill A"

    async def run(self, **kwargs) -> SkillResult:
        return SkillResult(status=SkillStatus.SUCCESS)


class FakeSkillB(BaseSkill):
    name = "fake.beta"
    description = "Fake skill B"

    async def run(self, **kwargs) -> SkillResult:
        return SkillResult(status=SkillStatus.SUCCESS)


@pytest.fixture
def registry():
    return SkillRegistry()


def test_register_and_get(registry):
    skill = FakeSkillA()
    registry.register(skill)
    assert registry.get("fake.alpha") is skill


def test_get_not_found(registry):
    from core.errors import SkillNotFoundError
    with pytest.raises(SkillNotFoundError):
        registry.get("nonexistent")


def test_register_with_namespace(registry):
    skill = FakeSkillA()
    registry.register(skill, namespace="project:myproject")
    assert registry.get("project:myproject.fake.alpha") is skill


def test_list_all(registry):
    registry.register(FakeSkillA())
    registry.register(FakeSkillB())
    skills = registry.list_skills()
    assert len(skills) == 2
    names = [s["name"] for s in skills]
    assert "fake.alpha" in names
    assert "fake.beta" in names


def test_list_by_domain(registry):
    registry.register(FakeSkillA())
    registry.register(FakeSkillB())
    skills = registry.list_skills(domain="fake")
    assert len(skills) == 2


def test_list_by_project(registry):
    skill = FakeSkillA()
    registry.register(skill, namespace="project:myproj")
    skills = registry.list_skills(project="myproj")
    assert len(skills) == 1


def test_discover_loads_example_skills(tmp_path):
    """Integration test: discover from the real skills/ directory."""
    from pathlib import Path
    registry = SkillRegistry()
    # Use the actual skills directory
    skills_dir = Path(__file__).parent.parent.parent / "skills"
    if skills_dir.exists():
        registry.discover(skills_dir=skills_dir)
        all_skills = registry.list_skills()
        names = [s["name"] for s in all_skills]
        assert "example.ping" in names
        assert "example.echo" in names
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_core/test_registry.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# core/registry.py
import importlib
from pathlib import Path
from skills.base import BaseSkill
from core.errors import SkillNotFoundError
from core.logger import get_logger

log = get_logger("registry")


class SkillRegistry:
    """Discovers, registers, and provides access to skills."""

    def __init__(self):
        self._skills: dict[str, BaseSkill] = {}

    def register(self, skill: BaseSkill, namespace: str | None = None):
        name = f"{namespace}.{skill.name}" if namespace else skill.name
        skill.name = name
        self._skills[name] = skill
        log.debug(f"Registered skill: {name}")

    def get(self, name: str) -> BaseSkill:
        if name not in self._skills:
            raise SkillNotFoundError(name, list(self._skills.keys()))
        return self._skills[name]

    def list_skills(self, domain: str | None = None, project: str | None = None) -> list[dict]:
        results = []
        for name, skill in self._skills.items():
            if domain and not name.startswith(domain) and not name.startswith(f"project:{domain}"):
                continue
            if project and not name.startswith(f"project:{project}"):
                continue
            results.append(skill.describe())
        return results

    def discover(self, skills_dir: Path | None = None, projects_dir: Path | None = None):
        if skills_dir is None:
            skills_dir = Path("skills")
        if skills_dir.exists():
            self._discover_from_dir(skills_dir, module_prefix="skills")
        if projects_dir is None:
            projects_dir = Path("projects")
        if projects_dir.exists():
            for project_dir in sorted(projects_dir.iterdir()):
                if not project_dir.is_dir() or project_dir.name.startswith("_"):
                    continue
                project_skills = project_dir / "skills"
                if project_skills.exists():
                    self._discover_from_dir(
                        project_skills,
                        namespace=f"project:{project_dir.name}",
                        module_prefix=f"projects.{project_dir.name}.skills",
                    )

    def _discover_from_dir(self, path: Path, namespace: str | None = None, module_prefix: str = "skills"):
        for py_file in path.glob("*.py"):
            if py_file.name.startswith("_") or py_file.name in ("base.py", "client.py"):
                continue
            self._load_module(f"{module_prefix}.{py_file.stem}", namespace)
        for sub_dir in path.iterdir():
            if not sub_dir.is_dir() or sub_dir.name.startswith("_"):
                continue
            for py_file in sub_dir.glob("*.py"):
                if py_file.name.startswith("_") or py_file.name == "client.py":
                    continue
                self._load_module(f"{module_prefix}.{sub_dir.name}.{py_file.stem}", namespace)

    def _load_module(self, module_path: str, namespace: str | None = None):
        try:
            module = importlib.import_module(module_path)
            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if (
                    isinstance(attr, type)
                    and issubclass(attr, BaseSkill)
                    and attr is not BaseSkill
                    and getattr(attr, "name", "")
                ):
                    self.register(attr(), namespace)
        except Exception as e:
            log.warning(f"Could not load skill module {module_path}: {e}")


# Global registry instance
_global_registry = SkillRegistry()


def get_registry() -> SkillRegistry:
    return _global_registry
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_core/test_registry.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add core/registry.py tests/test_core/test_registry.py
git commit -m "feat: add skill registry with discovery and namespacing"
```

---

### Task 8: Claude API Client (core/llm.py)

**Files:**
- Create: `core/llm.py`
- Create: `tests/test_core/test_llm.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_core/test_llm.py
import pytest
import respx
import httpx
from core.llm import call_claude


@pytest.mark.asyncio
@respx.mock
async def test_call_claude_text():
    respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(200, json={
            "content": [{"type": "text", "text": "Hello from Claude"}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        })
    )
    result = await call_claude(messages=[{"role": "user", "content": "Hi"}])
    assert result == "Hello from Claude"


@pytest.mark.asyncio
@respx.mock
async def test_call_claude_json():
    respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(200, json={
            "content": [{"type": "text", "text": '{"plan": ["step1"]}'}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        })
    )
    result = await call_claude(
        messages=[{"role": "user", "content": "Plan"}],
        response_format="json",
    )
    assert '"plan"' in result


@pytest.mark.asyncio
@respx.mock
async def test_call_claude_api_error():
    respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(500, json={"error": "overloaded"})
    )
    from core.errors import LLMError
    with pytest.raises(LLMError):
        await call_claude(messages=[{"role": "user", "content": "Hi"}])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_core/test_llm.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# core/llm.py
import os
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from core.errors import LLMError
from core.logger import get_logger

log = get_logger("llm")

DEFAULT_MODEL = "claude-sonnet-4-20250514"


class _RetryableError(Exception):
    pass


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type(_RetryableError),
    reraise=True,
)
async def call_claude(
    system: str = "",
    messages: list[dict] | None = None,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 4096,
    response_format: str = "text",
    tools: list[dict] | None = None,
) -> str:
    """Call Claude API and return text response."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise LLMError("ANTHROPIC_API_KEY not set")

    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body: dict = {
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

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=body,
                timeout=120,
            )
        if response.status_code >= 500:
            raise _RetryableError(f"API returned {response.status_code}")
        if response.status_code >= 400:
            raise LLMError(f"Claude API error {response.status_code}: {response.text}")

        data = response.json()
        text_parts = [block["text"] for block in data["content"] if block["type"] == "text"]
        result = "\n".join(text_parts)

        if response_format == "json":
            result = result.strip().removeprefix("```json").removesuffix("```").strip()

        log.debug(f"LLM call: {data.get('usage', {})}")
        return result

    except _RetryableError:
        raise LLMError("Claude API failed after retries")
    except httpx.HTTPError as e:
        raise LLMError(f"HTTP error calling Claude API: {e}")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_core/test_llm.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add core/llm.py tests/test_core/test_llm.py
git commit -m "feat: add Claude API client with retries"
```

---

### Task 9: CLI Output Helpers (core/output.py)

**Files:**
- Create: `core/output.py`

- [ ] **Step 1: Write implementation** (no test needed — thin wrapper around Rich)

```python
# core/output.py
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from skills.base import SkillResult, SkillStatus

console = Console()

STATUS_STYLES = {
    SkillStatus.SUCCESS: "bold green",
    SkillStatus.FAILURE: "bold red",
    SkillStatus.WARNING: "bold yellow",
    SkillStatus.SKIPPED: "dim",
}


def print_result(result: SkillResult):
    style = STATUS_STYLES.get(result.status, "")
    console.print(f"\n[{style}]{result.status.value.upper()}[/{style}]: {result.message}")
    if result.data:
        console.print_json(data=result.data)
    if result.errors:
        for err in result.errors:
            console.print(f"  [red]Error:[/red] {err}")
    if result.suggestions:
        for sug in result.suggestions:
            console.print(f"  [cyan]Suggestion:[/cyan] {sug}")


def print_skills_table(skills: list[dict]):
    table = Table(title="Available Skills")
    table.add_column("Name", style="bold cyan")
    table.add_column("Description")
    table.add_column("Version", style="dim")
    for s in skills:
        table.add_row(s["name"], s["description"], s.get("version", ""))
    console.print(table)


def print_agent_result(result: dict):
    status = result.get("status", "unknown")
    style = "bold green" if status == "complete" else "bold yellow"
    console.print(Panel(
        f"[{style}]Status: {status}[/{style}]\n\n{result.get('summary', '')}",
        title="Agent Result",
    ))
    if result.get("findings"):
        console.print("\n[bold]Findings:[/bold]")
        for f in result["findings"]:
            console.print(f"  - {f}")
    if result.get("recommendations"):
        console.print("\n[bold]Recommendations:[/bold]")
        for r in result["recommendations"]:
            console.print(f"  - {r}")


def print_error(msg: str):
    console.print(f"[bold red]Error:[/bold red] {msg}")


def print_success(msg: str):
    console.print(f"[bold green]{msg}[/bold green]")
```

- [ ] **Step 2: Commit**

```bash
git add core/output.py
git commit -m "feat: add Rich CLI output helpers"
```

---

### Task 10: Agent Loop (agents/base.py)

**Files:**
- Create: `agents/base.py`
- Create: `tests/test_agents/test_base_agent.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_agents/test_base_agent.py
import pytest
import json
import respx
import httpx
from agents.base import AgentLoop
from core.registry import SkillRegistry
from skills.example.echo import EchoSkill


@pytest.fixture
def registry():
    reg = SkillRegistry()
    reg.register(EchoSkill())
    return reg


@pytest.mark.asyncio
@respx.mock
async def test_agent_plans_and_executes(registry):
    # First call: agent plans
    plan_response = json.dumps({
        "plan": ["echo a message"],
        "first_action": {
            "skill": "example.echo",
            "inputs": {"message": "hello"},
            "reasoning": "testing"
        }
    })
    # Second call: agent says done
    done_response = json.dumps({
        "next_action": {"done": True},
        "summary": "Echoed successfully",
        "findings": ["echo works"],
        "recommendations": []
    })
    respx.post("https://api.anthropic.com/v1/messages").mock(
        side_effect=[
            httpx.Response(200, json={"content": [{"type": "text", "text": plan_response}], "usage": {}}),
            httpx.Response(200, json={"content": [{"type": "text", "text": done_response}], "usage": {}}),
        ]
    )

    agent = AgentLoop(
        name="test-agent",
        registry=registry,
        available_skills=["example.echo"],
    )
    result = await agent.run("echo hello")
    assert result["status"] == "complete"
    assert result["summary"] == "Echoed successfully"
    assert len(result["execution_log"]) == 1
    assert result["execution_log"][0]["skill"] == "example.echo"


@pytest.mark.asyncio
@respx.mock
async def test_agent_asks_for_clarification(registry):
    response = json.dumps({"clarification_needed": "Which site?"})
    respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(200, json={"content": [{"type": "text", "text": response}], "usage": {}})
    )

    agent = AgentLoop(name="test-agent", registry=registry, available_skills=["example.echo"])
    result = await agent.run("do something")
    assert result["status"] == "needs_input"
    assert result["question"] == "Which site?"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_agents/test_base_agent.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# agents/base.py
import json
from core.llm import call_claude
from core.registry import SkillRegistry
from core.logger import get_logger


class AgentLoop:
    """Base agent loop: plan > act > observe > decide."""

    def __init__(
        self,
        name: str,
        registry: SkillRegistry,
        available_skills: list[str],
        system_prompt: str = "",
        max_iterations: int = 10,
    ):
        self.name = name
        self.registry = registry
        self.available_skills = available_skills
        self.system_prompt = system_prompt
        self.max_iterations = max_iterations
        self.log = get_logger(f"agent.{name}")
        self.history: list[dict] = []
        self.execution_log: list[dict] = []

    async def run(self, task: str, context: dict | None = None, project_context: str = "") -> dict:
        skill_descriptions = []
        for skill_name in self.available_skills:
            skill = self.registry.get(skill_name)
            skill_descriptions.append(skill.describe())

        planning_prompt = f"""You are the {self.name} agent.

Available skills:
{json.dumps(skill_descriptions, indent=2)}

{f"Project context:{chr(10)}{project_context}" if project_context else ""}

Task: {task}
{f"Additional context: {json.dumps(context)}" if context else ""}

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

        self.history = [{"role": "user", "content": planning_prompt}]
        plan_text = await call_claude(
            system=self.system_prompt,
            messages=self.history,
            response_format="json",
        )
        self.history.append({"role": "assistant", "content": plan_text})
        plan = json.loads(plan_text)

        if "clarification_needed" in plan:
            return {"status": "needs_input", "question": plan["clarification_needed"]}

        self.log.info(f"Plan: {plan.get('plan', [])}")

        for i in range(self.max_iterations):
            action = plan.get("first_action") if i == 0 else plan.get("next_action")
            if not action or action.get("done"):
                break

            skill_name = action["skill"]
            inputs = action.get("inputs", {})
            self.log.info(f"Step {i + 1}: {skill_name} with {inputs}")

            skill = self.registry.get(skill_name)
            result = await skill.run(**inputs)

            self.execution_log.append({
                "step": i + 1,
                "skill": skill_name,
                "inputs": inputs,
                "result_status": result.status.value,
                "result_message": result.message,
            })

            observe_prompt = f"""Skill `{skill_name}` completed.
Result: status={result.status.value}, data={json.dumps(result.data) if result.data else 'None'}, message={result.message}, errors={result.errors}, suggestions={result.suggestions}
Steps completed: {i + 1}

Respond with JSON - either next action or done:
{{"next_action": {{"skill": "name", "inputs": {{}}, "reasoning": "why"}}, "observations": "..."}}
OR
{{"next_action": {{"done": true}}, "summary": "...", "findings": [...], "recommendations": [...]}}"""

            self.history.append({"role": "user", "content": observe_prompt})
            response_text = await call_claude(
                system=self.system_prompt,
                messages=self.history,
                response_format="json",
            )
            self.history.append({"role": "assistant", "content": response_text})
            plan = json.loads(response_text)

        return {
            "status": "complete",
            "summary": plan.get("summary", ""),
            "findings": plan.get("findings", []),
            "recommendations": plan.get("recommendations", []),
            "execution_log": self.execution_log,
        }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_agents/test_base_agent.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add agents/base.py tests/test_agents/test_base_agent.py
git commit -m "feat: add AgentLoop with plan-act-observe-decide cycle"
```

---

### Task 11: Dispatcher (agents/dispatcher.py)

**Files:**
- Create: `agents/dispatcher.py`
- Create: `tests/test_agents/test_dispatcher.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_agents/test_dispatcher.py
import pytest
from agents.dispatcher import Dispatcher


def test_classify_devops():
    d = Dispatcher.__new__(Dispatcher)
    assert d._classify("check account-3 health") == "devops"
    assert d._classify("CPU is high on drjones.com") == "devops"
    assert d._classify("purge cache for site") == "devops"


def test_classify_qa():
    d = Dispatcher.__new__(Dispatcher)
    assert d._classify("full QA check on drjones.com") == "qa_auditor"
    assert d._classify("check broken links") == "qa_auditor"
    assert d._classify("test forms on site") == "qa_auditor"


def test_classify_qa_migration():
    d = Dispatcher.__new__(Dispatcher)
    assert d._classify("validate migration for drjones.com") == "qa_migration"
    assert d._classify("capture baseline for site") == "qa_migration"
    assert d._classify("rescan after migration") == "qa_migration"


def test_classify_skill_builder():
    d = Dispatcher.__new__(Dispatcher)
    assert d._classify("build me a skill that checks SSL") == "skill_builder"
    assert d._classify("create a new skill for DNS") == "skill_builder"


def test_classify_seo():
    d = Dispatcher.__new__(Dispatcher)
    assert d._classify("SEO audit of drjones.com") == "seo_auditor"
    assert d._classify("check meta tags") == "seo_auditor"


def test_classify_site_doctor():
    d = Dispatcher.__new__(Dispatcher)
    assert d._classify("site is broken") == "site_doctor"
    assert d._classify("investigate 500 error") == "site_doctor"


def test_classify_reporter():
    d = Dispatcher.__new__(Dispatcher)
    assert d._classify("generate monthly report") == "reporter"
    assert d._classify("create summary for client") == "reporter"


def test_classify_fallback():
    d = Dispatcher.__new__(Dispatcher)
    assert d._classify("xyzzy foobar nonsense") == "site_doctor"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_agents/test_dispatcher.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# agents/dispatcher.py
import re
from core.logger import get_logger

log = get_logger("dispatcher")

# Keyword patterns mapped to agent names (checked in order — first match wins)
ROUTING_RULES: list[tuple[str, list[str]]] = [
    ("skill_builder", ["build me a skill", "create a skill", "create a new skill", "new skill", "build skill"]),
    ("qa_migration", ["migration", "baseline", "validate migration", "pre-migration", "post-migration", "rescan"]),
    ("qa_auditor", ["qa", "broken link", "form test", "visual regression", "layout check", "responsive", "console error", "accessibility", "navigation test"]),
    ("devops", ["health", "cpu", "cache", "waf", "bot", "dns", "cloudflare", "wpengine", "wpe", "o2o", "plugin drift", "plugin audit", "backup", "purge"]),
    ("seo_auditor", ["seo", "meta tag", "schema", "sitemap", "pagespeed", "page speed", "redirect audit", "canonical"]),
    ("reporter", ["report", "summary", "monthly", "executive", "comparison"]),
    ("investigator", ["research", "changelog", "best practice", "look up", "investigate changelog"]),
    ("site_doctor", ["broken", "error", "down", "investigate", "fix", "diagnose", "troubleshoot", "500", "403", "404"]),
]


class Dispatcher:
    """Routes natural language tasks to the appropriate agent."""

    def _classify(self, task: str) -> str:
        task_lower = task.lower()
        for agent_name, keywords in ROUTING_RULES:
            for keyword in keywords:
                if keyword in task_lower:
                    return agent_name
        return "site_doctor"  # fallback — Site Doctor can investigate anything

    def route(self, task: str, project: str | None = None) -> dict:
        agent_name = self._classify(task)
        log.info(f"Routing '{task[:60]}...' → {agent_name}" + (f" (project: {project})" if project else ""))
        return {
            "agent": agent_name,
            "task": task,
            "project": project,
        }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_agents/test_dispatcher.py -v`
Expected: 8 passed

- [ ] **Step 5: Commit**

```bash
git add agents/dispatcher.py tests/test_agents/test_dispatcher.py
git commit -m "feat: add keyword-based dispatcher for agent routing"
```

---

### Task 12: Pipeline System (agents/pipeline.py)

**Files:**
- Create: `agents/pipeline.py`
- Create: `tests/test_agents/test_pipeline.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_agents/test_pipeline.py
import pytest
from agents.pipeline import Pipeline, PipelineStep


@pytest.fixture
def steps():
    return [
        PipelineStep(agent="qa_migration", task="capture baseline for {domain}"),
        PipelineStep(agent="qa_auditor", task="full QA check on {domain}"),
        PipelineStep(agent="reporter", task="generate migration report for {domain}"),
    ]


def test_pipeline_creation(steps):
    pipe = Pipeline(name="migration-validate", steps=steps)
    assert pipe.name == "migration-validate"
    assert len(pipe.steps) == 3


def test_pipeline_step_interpolation():
    step = PipelineStep(agent="devops", task="check health of {domain}")
    resolved = step.resolve(domain="drjones.com")
    assert resolved == "check health of drjones.com"


def test_pipeline_step_with_depends_on():
    step = PipelineStep(
        agent="qa_auditor",
        task="QA check {domain}",
        stop_on_failure=True,
    )
    assert step.stop_on_failure is True


def test_pipeline_resolve_all_steps(steps):
    pipe = Pipeline(name="test", steps=steps)
    resolved = pipe.resolve_steps(domain="drjones.com")
    assert resolved[0] == "capture baseline for drjones.com"
    assert resolved[1] == "full QA check on drjones.com"
    assert resolved[2] == "generate migration report for drjones.com"


@pytest.mark.asyncio
async def test_pipeline_dry_run(steps):
    pipe = Pipeline(name="test", steps=steps)
    plan = pipe.dry_run(domain="drjones.com")
    assert len(plan) == 3
    assert plan[0]["agent"] == "qa_migration"
    assert plan[0]["task"] == "capture baseline for drjones.com"
    assert plan[1]["agent"] == "qa_auditor"
    assert plan[2]["agent"] == "reporter"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_agents/test_pipeline.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# agents/pipeline.py
from dataclasses import dataclass, field
from core.logger import get_logger
from core.errors import PipelineError

log = get_logger("pipeline")


@dataclass
class PipelineStep:
    """A single step in a pipeline — routes to an agent with a templated task."""
    agent: str
    task: str  # Can contain {placeholders} resolved at runtime
    stop_on_failure: bool = True

    def resolve(self, **kwargs) -> str:
        return self.task.format(**kwargs)


@dataclass
class PipelineResult:
    """Result of a full pipeline run."""
    name: str
    status: str  # "complete" | "failed" | "partial"
    steps_completed: int
    steps_total: int
    results: list[dict] = field(default_factory=list)
    failed_step: int | None = None
    error: str | None = None


class Pipeline:
    """Chain multiple agent tasks sequentially with variable interpolation."""

    def __init__(self, name: str, steps: list[PipelineStep]):
        self.name = name
        self.steps = steps

    def resolve_steps(self, **kwargs) -> list[str]:
        return [step.resolve(**kwargs) for step in self.steps]

    def dry_run(self, **kwargs) -> list[dict]:
        return [
            {"step": i + 1, "agent": step.agent, "task": step.resolve(**kwargs)}
            for i, step in enumerate(self.steps)
        ]

    async def execute(self, run_agent_fn, **kwargs) -> PipelineResult:
        """
        Execute pipeline steps sequentially.

        run_agent_fn: async callable(agent_name, task, context) -> dict
            Called for each step. Must return dict with 'status' key.
        **kwargs: variables for task interpolation (e.g. domain="drjones.com")
        """
        results = []
        for i, step in enumerate(self.steps):
            task = step.resolve(**kwargs)
            log.info(f"Pipeline '{self.name}' step {i + 1}/{len(self.steps)}: {step.agent} → {task}")

            prev_result = results[-1] if results else None
            context = {"pipeline": self.name, "step": i + 1, "previous_result": prev_result}

            try:
                result = await run_agent_fn(step.agent, task, context)
                results.append(result)

                if result.get("status") == "needs_input":
                    return PipelineResult(
                        name=self.name,
                        status="paused",
                        steps_completed=i,
                        steps_total=len(self.steps),
                        results=results,
                    )

                if result.get("status") != "complete" and step.stop_on_failure:
                    log.warning(f"Pipeline '{self.name}' stopped at step {i + 1}")
                    return PipelineResult(
                        name=self.name,
                        status="failed",
                        steps_completed=i,
                        steps_total=len(self.steps),
                        results=results,
                        failed_step=i + 1,
                        error=f"Step {i + 1} ({step.agent}) did not complete",
                    )

            except Exception as e:
                log.error(f"Pipeline '{self.name}' error at step {i + 1}: {e}")
                return PipelineResult(
                    name=self.name,
                    status="failed",
                    steps_completed=i,
                    steps_total=len(self.steps),
                    results=results,
                    failed_step=i + 1,
                    error=str(e),
                )

        return PipelineResult(
            name=self.name,
            status="complete",
            steps_completed=len(self.steps),
            steps_total=len(self.steps),
            results=results,
        )


# Pre-defined pipelines the user can invoke by name
PIPELINES: dict[str, Pipeline] = {
    "migration-validate": Pipeline(
        name="migration-validate",
        steps=[
            PipelineStep(agent="qa_migration", task="capture baseline for {domain}"),
            PipelineStep(agent="qa_migration", task="validate migration for {domain}"),
            PipelineStep(agent="qa_auditor", task="full QA check on {domain}"),
            PipelineStep(agent="reporter", task="generate migration report for {domain}"),
        ],
    ),
    "deploy-and-verify": Pipeline(
        name="deploy-and-verify",
        steps=[
            PipelineStep(agent="devops", task="check health of {domain} before deploy"),
            PipelineStep(agent="qa_auditor", task="full QA check on {domain}"),
            PipelineStep(agent="devops", task="verify health of {domain} after deploy"),
        ],
    ),
    "full-site-audit": Pipeline(
        name="full-site-audit",
        steps=[
            PipelineStep(agent="devops", task="check infrastructure health for {domain}"),
            PipelineStep(agent="qa_auditor", task="full QA check on {domain}", stop_on_failure=False),
            PipelineStep(agent="seo_auditor", task="full SEO audit of {domain}", stop_on_failure=False),
            PipelineStep(agent="reporter", task="generate comprehensive audit report for {domain}"),
        ],
    ),
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_agents/test_pipeline.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add agents/pipeline.py tests/test_agents/test_pipeline.py
git commit -m "feat: add pipeline system for chaining agents sequentially"
```

---

### Task 13: CLI (cli/main.py)

**Files:**
- Create: `cli/main.py`

- [ ] **Step 1: Write implementation**

```python
# cli/main.py
import typer
import asyncio
import json
from pathlib import Path
from rich.console import Console
from rich.table import Table

app = typer.Typer(name="fleet", help="Fleet Ops Agent System — AI-powered operations toolkit")
project_app = typer.Typer(help="Project management")
app.add_typer(project_app, name="project")
console = Console()


def _get_registry():
    from core.registry import SkillRegistry
    reg = SkillRegistry()
    reg.discover()
    return reg


@app.command()
def run(
    skill_name: str = typer.Argument(help="Skill to run (e.g. example.ping)"),
    target: str = typer.Option(None, "--target", "-t", help="Target domain or account"),
    output: str = typer.Option("console", "--output", "-o", help="Output format: console, json"),
):
    """Run a skill directly."""
    from core.output import print_result, print_error
    registry = _get_registry()
    try:
        skill = registry.get(skill_name)
    except Exception as e:
        print_error(str(e))
        raise typer.Exit(1)

    kwargs = {}
    if target:
        kwargs["target"] = target

    result = asyncio.run(skill.run(**kwargs))

    if output == "json":
        console.print_json(json.dumps({
            "status": result.status.value,
            "data": result.data,
            "message": result.message,
            "errors": result.errors,
            "suggestions": result.suggestions,
        }))
    else:
        print_result(result)


@app.command()
def ask(
    task: str = typer.Argument(help="Describe what you need in natural language"),
    project: str = typer.Option(None, "--project", "-p", help="Scope to a project"),
):
    """Ask an agent to handle a task."""
    from agents.dispatcher import Dispatcher
    from core.output import print_agent_result, print_error

    dispatcher = Dispatcher()
    route = dispatcher.route(task, project=project)
    console.print(f"[dim]Routing to: {route['agent']}[/dim]")

    # For now, print the routing — full agent execution comes when domain agents are built
    console.print(f"[yellow]Agent '{route['agent']}' would handle: {task}[/yellow]")
    console.print("[dim]Domain-specific agents will be built in later phases.[/dim]")


@app.command()
def skills(
    domain: str = typer.Option(None, "--domain", "-d", help="Filter by domain"),
    project: str = typer.Option(None, "--project", "-p", help="Filter by project"),
):
    """List available skills."""
    from core.output import print_skills_table
    registry = _get_registry()
    skill_list = registry.list_skills(domain=domain, project=project)
    if not skill_list:
        console.print("[yellow]No skills found.[/yellow]")
    else:
        print_skills_table(skill_list)


@app.command()
def status():
    """Show system status."""
    registry = _get_registry()
    all_skills = registry.list_skills()
    projects = _get_active_projects()
    from agents.pipeline import PIPELINES

    console.print("[bold]Fleet Ops Agent System[/bold]")
    console.print(f"  Skills loaded: {len(all_skills)}")
    console.print(f"  Active projects: {len(projects)}")
    for p in projects:
        console.print(f"    - {p}")
    console.print(f"  Pipelines available: {len(PIPELINES)}")
    for name in PIPELINES:
        console.print(f"    - {name}")


@app.command()
def pipeline(
    name: str = typer.Argument(help="Pipeline name (e.g. migration-validate)"),
    domain: str = typer.Option(..., "--domain", "-d", help="Target domain"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show plan without executing"),
):
    """Run a predefined pipeline."""
    from agents.pipeline import PIPELINES
    from core.output import print_error

    if name not in PIPELINES:
        print_error(f"Pipeline '{name}' not found. Available: {', '.join(PIPELINES.keys())}")
        raise typer.Exit(1)

    pipe = PIPELINES[name]

    if dry_run:
        plan = pipe.dry_run(domain=domain)
        table = Table(title=f"Pipeline: {name} (dry run)")
        table.add_column("Step", style="bold")
        table.add_column("Agent", style="cyan")
        table.add_column("Task")
        for p in plan:
            table.add_row(str(p["step"]), p["agent"], p["task"])
        console.print(table)
    else:
        console.print(f"[yellow]Pipeline '{name}' execution requires domain agents (built in later phases).[/yellow]")


# --- Project subcommands ---

@project_app.command("new")
def project_new(name: str):
    """Create a new project from template."""
    import shutil
    src = Path("projects/_template")
    dst = Path(f"projects/{name}")
    if dst.exists():
        console.print(f"[red]Project '{name}' already exists[/red]")
        raise typer.Exit(1)
    if not src.exists():
        console.print("[red]Template not found at projects/_template/[/red]")
        raise typer.Exit(1)
    shutil.copytree(src, dst)
    console.print(f"[green]Created project: {name}[/green]")


@project_app.command("list")
def project_list():
    """List active projects."""
    projects = _get_active_projects()
    if not projects:
        console.print("[yellow]No active projects.[/yellow]")
    for p in projects:
        console.print(f"  [bold]{p}[/bold]")


@project_app.command("info")
def project_info(name: str):
    """Show project details."""
    md = Path(f"projects/{name}/PROJECT.md")
    if md.exists():
        console.print(md.read_text())
    else:
        console.print(f"[red]Project '{name}' not found[/red]")


@project_app.command("archive")
def project_archive(name: str):
    """Move project to archive."""
    import shutil
    src = Path(f"projects/{name}")
    dst = Path(f"projects/_archive/{name}")
    if not src.exists():
        console.print(f"[red]Project '{name}' not found[/red]")
        raise typer.Exit(1)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    console.print(f"[yellow]Archived: {name}[/yellow]")


@project_app.command("promote")
def project_promote(
    project: str,
    skill: str,
    to_domain: str = typer.Option(..., "--to"),
):
    """Promote a project skill to global."""
    import shutil
    src = Path(f"projects/{project}/skills/{skill}.py")
    dst = Path(f"skills/{to_domain}/{skill}.py")
    if not src.exists():
        console.print(f"[red]Skill not found: {src}[/red]")
        raise typer.Exit(1)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(src), str(dst))
    console.print(f"[green]Promoted: project:{project}.{skill} → {to_domain}.{skill}[/green]")


def _get_active_projects() -> list[str]:
    d = Path("projects")
    if not d.exists():
        return []
    return [p.name for p in sorted(d.iterdir()) if p.is_dir() and not p.name.startswith("_")]


if __name__ == "__main__":
    app()
```

- [ ] **Step 2: Commit**

```bash
git add cli/main.py
git commit -m "feat: add CLI with run, ask, skills, status, pipeline, and project commands"
```

---

### Task 14: Project Template

**Files:**
- Create: `projects/_template/PROJECT.md`
- Create: `projects/_template/skills/.gitkeep`
- Create: `projects/_template/agents/.gitkeep`
- Create: `projects/_template/data/.gitkeep`
- Create: `projects/_template/outputs/.gitkeep`

- [ ] **Step 1: Create template**

`projects/_template/PROJECT.md`:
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

## Scope
Which sites/accounts/domains this project covers.

## Skills
- `skill_name.py` - description

## Data Files
- `data/file.json` - what it contains

## Notes
Any context, gotchas, or lessons learned.
```

Create empty `.gitkeep` files in `skills/`, `agents/`, `data/`, `outputs/`.

- [ ] **Step 2: Commit**

```bash
git add projects/_template/
git commit -m "feat: add project template"
```

---

### Task 15: Integration Test — End-to-End

**Files:**
- Create: `tests/test_integration.py`

- [ ] **Step 1: Write integration test**

```python
# tests/test_integration.py
import pytest
import subprocess
import sys


def test_cli_skills_command():
    """nkp skills should list example.ping and example.echo."""
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "skills"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "example.ping" in result.stdout
    assert "example.echo" in result.stdout


def test_cli_status_command():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "status"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "Fleet Ops Agent System" in result.stdout
    assert "Skills loaded:" in result.stdout


def test_cli_run_echo():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "run", "example.echo", "--target", "test"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "SUCCESS" in result.stdout


def test_cli_pipeline_dry_run():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "pipeline", "migration-validate",
         "--domain", "test.com", "--dry-run"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "qa_migration" in result.stdout
    assert "test.com" in result.stdout


def test_cli_ask_routes():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "ask", "check site health"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "devops" in result.stdout
```

- [ ] **Step 2: Run all tests**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/ -v`
Expected: All tests pass (unit + integration)

- [ ] **Step 3: Final commit**

```bash
git add tests/test_integration.py
git commit -m "test: add end-to-end CLI integration tests"
```

---

### Task 16: .gitignore and Cleanup

**Files:**
- Create: `.gitignore`

- [ ] **Step 1: Create .gitignore**

```
# Environment
.env
__pycache__/
*.pyc
*.pyo
.pytest_cache/
*.egg-info/
dist/
build/

# IDE
.vscode/
.idea/
*.swp
*.swo

# Logs
logs/*.log

# OS
.DS_Store
Thumbs.db

# Data (keep structure, ignore large files)
data/baselines/
data/migrations/
```

- [ ] **Step 2: Final commit**

```bash
git add .gitignore
git commit -m "chore: add .gitignore"
```

---

## Summary

After completing all 16 tasks, you'll have:

| Component | Status | Verified by |
|-----------|--------|-------------|
| Project scaffold + deps | Working | `pip install -e ".[dev]"` |
| Custom exceptions | Working | Used throughout |
| Structured logging | Working | `test_logger.py` (3 tests) |
| Config loading | Working | `test_config.py` (6 tests) |
| Skill interface | Working | `test_base.py` (6 tests) |
| Example skills (ping, echo) | Working | `test_ping.py` (3), `test_echo.py` (2) |
| Skill registry | Working | `test_registry.py` (7 tests) |
| Claude API client | Working | `test_llm.py` (3 tests) |
| CLI output helpers | Working | Used by CLI |
| Agent loop | Working | `test_base_agent.py` (2 tests) |
| Dispatcher | Working | `test_dispatcher.py` (8 tests) |
| Pipeline system | Working | `test_pipeline.py` (5 tests) |
| CLI (all commands) | Working | `test_integration.py` (5 tests) |
| Project template | Working | `nkp project new test` |
| .gitignore | Done | — |

**Total tests: ~50**

**Next plans (separate docs):**
- Phase 2: Cloudflare skills (pull from builds-reference/cloudflare-project/)
- Phase 3: WP Engine skills (pull from builds-reference/wpengine/)
- Phase 4: Domain agents (DevOps, QA Auditor, QA Migration, Skill Builder)
- Phase 5: SEO skills
- Phase 6: QA skills
- Phase 7: Reporting

# Phase 3A: WPE + MainWP + SSH Clients — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build three shared clients (WP Engine REST API, MainWP REST API, SSH+WP-CLI) plus test fixtures and config files — the foundation for all Phase 3B WPE/WordPress skills.

**Architecture:** Singleton async clients following the exact pattern from `skills/cloudflare/client.py` (APIError, tenacity retries, rate limiting via semaphore). SSH client uses paramiko wrapped in `asyncio.to_thread()` for non-blocking operation. All clients have `_reset_client()` for test isolation.

**Tech Stack:** Python 3.11+, httpx, paramiko, tenacity, respx, pytest-asyncio

---

## File Structure

```
pyproject.toml                              # MODIFY: add paramiko
.env.example                                # MODIFY: add WPE_SSH_KEY_PATH
data/standards/required-plugins.yml         # CREATE
skills/wpengine/__init__.py                 # CREATE
skills/wpengine/client.py                   # CREATE: WPE REST API client
skills/wpengine/ssh.py                      # CREATE: SSH + WP-CLI client
skills/wordpress/__init__.py                # CREATE
skills/wordpress/mainwp_client.py           # CREATE: MainWP REST API client
tests/fixtures/wpe_installs.json            # CREATE
tests/fixtures/wpe_install_single.json      # CREATE
tests/fixtures/wpe_domains.json             # CREATE
tests/fixtures/wpe_usage_metrics.json       # CREATE
tests/fixtures/wpe_usage_null_values.json   # CREATE
tests/fixtures/wpe_backups.json             # CREATE
tests/fixtures/wpe_accounts.json            # CREATE
tests/fixtures/mainwp_sites.json            # CREATE
tests/fixtures/mainwp_plugins.json          # CREATE
tests/fixtures/mainwp_updates.json          # CREATE
tests/fixtures/ssh_error_log.txt            # CREATE
tests/test_skills/test_wpe_client.py        # CREATE: ~12 tests
tests/test_skills/test_wpe_ssh.py           # CREATE: ~10 tests
tests/test_skills/test_mainwp_client.py     # CREATE: ~8 tests
```

---

### Task 1: Add paramiko dependency + config files

**Files:**
- Modify: `pyproject.toml`
- Modify: `.env.example`
- Create: `data/standards/required-plugins.yml`

- [ ] **Step 1: Add paramiko to pyproject.toml**

Add `"paramiko>=3.0",` to the `dependencies` list in `pyproject.toml`.

- [ ] **Step 2: Add SSH key path to .env.example**

Add this line to `.env.example`:
```
WPE_SSH_KEY_PATH=~/.ssh/wpengine_ed25519
```

- [ ] **Step 3: Create required-plugins.yml**

```yaml
# data/standards/required-plugins.yml
# Standard plugin list for ACME sites

required:
  - slug: seopress
    name: SEOPress
    category: seo
  - slug: contact-form-7
    name: Contact Form 7
    category: forms
  - slug: perfmatters
    name: Perfmatters
    category: performance
  - slug: wp-rocket
    name: WP Rocket
    category: caching
  - slug: updraftplus
    name: UpdraftPlus
    category: backup
  - slug: divi-builder
    name: Divi Builder
    category: builder

banned:
  - slug: wordfence
    reason: "Conflicts with Cloudflare WAF"
  - slug: nitropack
    reason: "Incompatible with O2O caching"
  - slug: all-in-one-seo-pack
    reason: "Replaced by SEOPress"
  - slug: yoast-seo
    reason: "Replaced by SEOPress"
  - slug: rank-math-seo
    reason: "Replaced by SEOPress"
```

- [ ] **Step 4: Install paramiko**

Run: `cd d:/wp-fleet-toolkit && pip install -e ".[dev]"`

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml .env.example data/standards/required-plugins.yml
git commit -m "feat: add paramiko dependency and required-plugins config"
```

---

### Task 2: WPE + MainWP + SSH Test Fixtures

**Files:**
- Create: 11 fixture files in `tests/fixtures/`

- [ ] **Step 1: Create all fixture files**

`tests/fixtures/wpe_accounts.json`:
```json
{
  "results": [
    {"id": "acc_001", "name": "account-1", "first_name": "Account", "last_name": "Co 1"},
    {"id": "acc_002", "name": "account-2", "first_name": "Account", "last_name": "Co 2"}
  ],
  "count": 2
}
```

`tests/fixtures/wpe_installs.json`:
```json
{
  "results": [
    {
      "id": "inst_001",
      "name": "drjones",
      "environment": "production",
      "status": "active",
      "cname": "drjones.wpengine.com",
      "php_version": "8.2",
      "is_multisite": false,
      "account": {"id": "acc_001"},
      "primary_domain": "drjones.com"
    },
    {
      "id": "inst_002",
      "name": "smithderm",
      "environment": "production",
      "status": "active",
      "cname": "smithderm.wpengine.com",
      "php_version": "8.1",
      "is_multisite": false,
      "account": {"id": "acc_001"},
      "primary_domain": "smithderm.com"
    }
  ],
  "count": 2
}
```

`tests/fixtures/wpe_install_single.json`:
```json
{
  "id": "inst_001",
  "name": "drjones",
  "environment": "production",
  "status": "active",
  "cname": "drjones.wpengine.com",
  "php_version": "8.2",
  "is_multisite": false,
  "account": {"id": "acc_001"},
  "primary_domain": "drjones.com"
}
```

`tests/fixtures/wpe_domains.json`:
```json
{
  "results": [
    {"id": "dom_001", "name": "drjones.com", "primary": true, "redirect_to": null},
    {"id": "dom_002", "name": "www.drjones.com", "primary": false, "redirect_to": "drjones.com"}
  ],
  "count": 2
}
```

`tests/fixtures/wpe_usage_metrics.json`:
```json
{
  "environment_metrics": [
    {
      "environment_name": "drjones",
      "metrics": [
        {
          "date": "2026-03-29",
          "visit_count": 450,
          "request_origin_count": 12000,
          "network_origin_bytes": 85000000,
          "network_cdn_bytes": 320000000,
          "storage_database_bytes": 524288000,
          "storage_file_bytes": 2147483648,
          "database_tables_count": 285,
          "autoloaded_bytes": 512000
        },
        {
          "date": "2026-03-28",
          "visit_count": 420,
          "request_origin_count": 11500,
          "network_origin_bytes": 80000000,
          "network_cdn_bytes": 310000000,
          "storage_database_bytes": 524288000,
          "storage_file_bytes": 2147483648,
          "database_tables_count": 285,
          "autoloaded_bytes": 512000
        }
      ]
    }
  ],
  "total_size": 1
}
```

`tests/fixtures/wpe_usage_null_values.json`:
```json
{
  "environment_metrics": [
    {
      "environment_name": "newsite",
      "metrics": [
        {
          "date": "2026-03-29",
          "visit_count": "null",
          "request_origin_count": "null",
          "network_origin_bytes": "null",
          "network_cdn_bytes": "null",
          "storage_database_bytes": 104857600,
          "storage_file_bytes": 536870912,
          "database_tables_count": 12,
          "autoloaded_bytes": "null"
        }
      ]
    }
  ],
  "total_size": 1
}
```

`tests/fixtures/wpe_backups.json`:
```json
{
  "results": [
    {"id": "bak_001", "status": "completed", "description": "Daily backup", "created_at": "2026-03-29T06:00:00Z"},
    {"id": "bak_002", "status": "completed", "description": "Pre-deploy", "created_at": "2026-03-28T14:30:00Z"}
  ],
  "count": 2
}
```

`tests/fixtures/mainwp_sites.json`:
```json
[
  {
    "id": 1,
    "name": "Dr. Jones",
    "url": "https://drjones.com",
    "wp_version": "6.7",
    "php_version": "8.2",
    "child_plugin_version": "5.0",
    "status": "connected",
    "last_sync": "2026-03-30T08:00:00Z",
    "health_value": 85
  },
  {
    "id": 2,
    "name": "Smith Dermatology",
    "url": "https://smithderm.com",
    "wp_version": "6.6",
    "php_version": "8.1",
    "child_plugin_version": "5.0",
    "status": "connected",
    "last_sync": "2026-03-30T07:55:00Z",
    "health_value": 72
  }
]
```

`tests/fixtures/mainwp_plugins.json`:
```json
[
  {"name": "SEOPress", "slug": "seopress", "version": "8.2", "active": 1, "update_available": false},
  {"name": "Contact Form 7", "slug": "contact-form-7", "version": "6.0", "active": 1, "update_available": true, "new_version": "6.1"},
  {"name": "Perfmatters", "slug": "perfmatters", "version": "2.3", "active": 1, "update_available": false},
  {"name": "Wordfence", "slug": "wordfence", "version": "7.11", "active": 1, "update_available": false},
  {"name": "Old Plugin", "slug": "old-plugin", "version": "1.0", "active": 0, "update_available": false}
]
```

`tests/fixtures/mainwp_updates.json`:
```json
[
  {"type": "plugin", "slug": "contact-form-7", "current_version": "6.0", "new_version": "6.1", "sites": [1, 2]},
  {"type": "core", "current_version": "6.6", "new_version": "6.7", "sites": [2]}
]
```

`tests/fixtures/ssh_error_log.txt`:
```
[29-Mar-2026 14:23:01 UTC] PHP Fatal error:  Uncaught Error: Call to undefined function wpcf7_contact_form() in /nas/content/live/drjones/wp-content/plugins/contact-form-7/includes/mail.php:42
[29-Mar-2026 14:23:15 UTC] PHP Warning:  Invalid argument supplied for foreach() in /nas/content/live/drjones/wp-content/plugins/divi-builder/includes/builder/module/helpers/MultiViewOptions.php:123
[29-Mar-2026 14:24:02 UTC] PHP Warning:  Invalid argument supplied for foreach() in /nas/content/live/drjones/wp-content/plugins/divi-builder/includes/builder/module/helpers/MultiViewOptions.php:123
[29-Mar-2026 14:25:30 UTC] PHP Notice:  Undefined variable: post_id in /nas/content/live/drjones/wp-content/plugins/seopress/inc/functions/options-advanced.php:88
[29-Mar-2026 14:30:00 UTC] PHP Deprecated: Function get_magic_quotes_gpc() is deprecated in /nas/content/live/drjones/wp-content/plugins/old-plugin/old-plugin.php:15
[29-Mar-2026 14:35:12 UTC] PHP Fatal error:  Allowed memory size of 268435456 bytes exhausted in /nas/content/live/drjones/wp-content/plugins/perfmatters/inc/functions.php:200
```

- [ ] **Step 2: Commit**

```bash
git add tests/fixtures/wpe_*.json tests/fixtures/mainwp_*.json tests/fixtures/ssh_error_log.txt
git commit -m "feat: add WPE, MainWP, and SSH test fixtures"
```

---

### Task 3: WP Engine API Client

**Files:**
- Create: `skills/wpengine/__init__.py`
- Create: `skills/wpengine/client.py`
- Create: `tests/test_skills/test_wpe_client.py`

- [ ] **Step 1: Create empty __init__.py**

```python
# skills/wpengine/__init__.py
```

- [ ] **Step 2: Write failing tests**

```python
# tests/test_skills/test_wpe_client.py
import pytest
import httpx
import respx
from skills.wpengine.client import WPEngineClient, get_wpe_client, _reset_client
from core.errors import APIError


@pytest.fixture(autouse=True)
def reset():
    _reset_client()
    yield
    _reset_client()


@pytest.fixture
def client():
    return WPEngineClient(username="test-user", password="test-pass")


BASE = "https://api.wpengineapi.com/v1"


# --- Auth ---

@pytest.mark.asyncio
@respx.mock
async def test_basic_auth_header(client):
    import base64
    route = respx.get(f"{BASE}/user").mock(
        return_value=httpx.Response(200, json={"id": "u1", "email": "test@test.com"})
    )
    await client.get("/user")
    auth = route.calls[0].request.headers["authorization"]
    expected = "Basic " + base64.b64encode(b"test-user:test-pass").decode()
    assert auth == expected


@pytest.mark.asyncio
@respx.mock
async def test_auth_failure_401(client):
    respx.get(f"{BASE}/installs").mock(
        return_value=httpx.Response(401, json={"message": "Invalid credentials"})
    )
    with pytest.raises(APIError, match="wpengine"):
        await client.get("/installs")


# --- Pagination ---

@pytest.mark.asyncio
@respx.mock
async def test_get_paginated_single_page(client):
    respx.get(f"{BASE}/installs").mock(
        return_value=httpx.Response(200, json={
            "results": [{"id": "i1", "name": "site1"}],
            "count": 1
        })
    )
    results = await client.get_paginated("/installs")
    assert len(results) == 1


@pytest.mark.asyncio
@respx.mock
async def test_get_paginated_multi_page(client):
    respx.get(f"{BASE}/installs", params__contains={"offset": "0"}).mock(
        return_value=httpx.Response(200, json={
            "results": [{"id": f"i{i}", "name": f"site{i}"} for i in range(100)],
            "count": 150
        })
    )
    respx.get(f"{BASE}/installs", params__contains={"offset": "100"}).mock(
        return_value=httpx.Response(200, json={
            "results": [{"id": f"i{i}", "name": f"site{i}"} for i in range(100, 150)],
            "count": 150
        })
    )
    results = await client.get_paginated("/installs")
    assert len(results) == 150


@pytest.mark.asyncio
@respx.mock
async def test_get_paginated_empty(client):
    respx.get(f"{BASE}/installs").mock(
        return_value=httpx.Response(200, json={"results": [], "count": 0})
    )
    results = await client.get_paginated("/installs")
    assert results == []


# --- Rate Limiting ---

@pytest.mark.asyncio
@respx.mock
async def test_rate_limit_429(client):
    call_count = 0
    def side_effect(request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(429, headers={"Retry-After": "1", "X-RateLimit-Remaining": "0"})
        return httpx.Response(200, json={"results": [], "count": 0})
    respx.get(f"{BASE}/installs").mock(side_effect=side_effect)
    result = await client.get("/installs")
    assert result is not None
    assert call_count == 2


# --- Server Errors ---

@pytest.mark.asyncio
@respx.mock
async def test_server_error_retries(client):
    respx.get(f"{BASE}/installs").mock(
        return_value=httpx.Response(500, json={"message": "Internal error"})
    )
    with pytest.raises(APIError, match="wpengine"):
        await client.get("/installs")


# --- Network Errors ---

@pytest.mark.asyncio
@respx.mock
async def test_network_timeout(client):
    respx.get(f"{BASE}/installs").mock(side_effect=httpx.ConnectTimeout("timeout"))
    with pytest.raises(APIError, match="wpengine"):
        await client.get("/installs")


# --- Install Helpers ---

@pytest.mark.asyncio
@respx.mock
async def test_get_installs(client):
    from tests.conftest import load_fixture
    respx.get(f"{BASE}/installs").mock(
        return_value=httpx.Response(200, json=load_fixture("wpe_installs"))
    )
    installs = await client.get_installs()
    assert len(installs) == 2
    assert installs[0]["name"] == "drjones"


@pytest.mark.asyncio
@respx.mock
async def test_get_install_by_name(client):
    from tests.conftest import load_fixture
    respx.get(f"{BASE}/installs").mock(
        return_value=httpx.Response(200, json=load_fixture("wpe_installs"))
    )
    install = await client.get_install_by_name("drjones")
    assert install is not None
    assert install["id"] == "inst_001"


@pytest.mark.asyncio
@respx.mock
async def test_get_install_by_name_not_found(client):
    respx.get(f"{BASE}/installs").mock(
        return_value=httpx.Response(200, json={"results": [], "count": 0})
    )
    install = await client.get_install_by_name("nonexistent")
    assert install is None


# --- Singleton ---

def test_singleton(monkeypatch):
    monkeypatch.setenv("WPE_API_USER", "u")
    monkeypatch.setenv("WPE_API_PASSWORD", "p")
    c1 = get_wpe_client()
    c2 = get_wpe_client()
    assert c1 is c2
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_wpe_client.py -v`
Expected: FAIL

- [ ] **Step 4: Write implementation**

```python
# skills/wpengine/client.py
import asyncio
import base64
import os
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from core.errors import APIError, ConfigError
from core.logger import get_logger

log = get_logger("wpengine.client")

BASE_URL = "https://api.wpengineapi.com/v1"


class _RetryableAPIError(Exception):
    pass


def _raise_retry_exhausted(retry_state):
    raise APIError("wpengine", None, f"Failed after {retry_state.attempt_number} retries")


class WPEngineClient:
    """Async WP Engine API v1 client with Basic auth, rate limiting, and pagination."""

    def __init__(self, username: str, password: str):
        self._credentials = base64.b64encode(f"{username}:{password}".encode()).decode()
        self._semaphore = asyncio.Semaphore(1)  # 60 req/min = 1 req/sec pacing
        self._headers = {
            "Authorization": f"Basic {self._credentials}",
            "Content-Type": "application/json",
        }
        self._install_cache: dict[str, dict] = {}

    # --- REST Methods ---

    async def get(self, path: str, params: dict | None = None) -> dict:
        return await self._request("GET", path, params=params)

    async def post(self, path: str, json: dict | None = None) -> dict:
        return await self._request("POST", path, json=json)

    async def patch(self, path: str, json: dict | None = None) -> dict:
        return await self._request("PATCH", path, json=json)

    async def delete(self, path: str) -> dict:
        return await self._request("DELETE", path)

    async def get_paginated(self, path: str, params: dict | None = None, limit: int = 100) -> list:
        """Fetch all pages using limit/offset pagination."""
        all_results = []
        offset = 0
        params = dict(params or {})
        while True:
            params["limit"] = str(limit)
            params["offset"] = str(offset)
            data = await self.get(path, params=params)
            results = data.get("results", [])
            all_results.extend(results)
            total = data.get("count", 0)
            if offset + limit >= total or not results:
                break
            offset += limit
        return all_results

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(_RetryableAPIError),
        retry_error_callback=_raise_retry_exhausted,
    )
    async def _request(self, method: str, path: str, **kwargs) -> dict:
        url = f"{BASE_URL}{path}" if path.startswith("/") else f"{BASE_URL}/{path}"
        async with self._semaphore:
            try:
                async with httpx.AsyncClient(timeout=30) as http:
                    resp = await http.request(method, url, headers=self._headers, **kwargs)

                if resp.status_code == 429:
                    wait = int(resp.headers.get("Retry-After", "5"))
                    log.warning(f"WPE rate limited, waiting {wait}s")
                    await asyncio.sleep(wait)
                    raise _RetryableAPIError("rate limited")

                if resp.status_code >= 500:
                    raise _RetryableAPIError(f"server error {resp.status_code}")

                if resp.status_code in (401, 403):
                    raise APIError("wpengine", resp.status_code, "Invalid API credentials")

                if resp.status_code == 404:
                    raise APIError("wpengine", 404, f"Not found: {path}")

                data = resp.json()
                return data

            except _RetryableAPIError:
                raise
            except APIError:
                raise
            except httpx.HTTPError as e:
                raise APIError("wpengine", None, f"Network error: {e}")

    # --- Install Helpers ---

    async def get_installs(self, account_id: str | None = None) -> list[dict]:
        """Get all installs, optionally filtered by account."""
        params = {}
        if account_id:
            params["account_id"] = account_id
        installs = await self.get_paginated("/installs", params=params)
        for inst in installs:
            self._install_cache[inst["name"]] = inst
        return installs

    async def get_install_by_name(self, name: str) -> dict | None:
        """Find an install by name. Caches results."""
        if name in self._install_cache:
            return self._install_cache[name]
        installs = await self.get_installs()
        return self._install_cache.get(name)

    async def get_install_domains(self, install_id: str) -> list[dict]:
        data = await self.get(f"/installs/{install_id}/domains")
        return data.get("results", [])

    async def get_accounts(self) -> list[dict]:
        return await self.get_paginated("/accounts")

    async def get_account(self, account_id: str) -> dict:
        return await self.get(f"/accounts/{account_id}")


# --- Singleton ---

_client_instance: WPEngineClient | None = None


def get_wpe_client() -> WPEngineClient:
    global _client_instance
    if _client_instance is None:
        username = os.environ.get("WPE_API_USER")
        password = os.environ.get("WPE_API_PASSWORD")
        if not username or not password:
            raise ConfigError("WPE_API_USER and WPE_API_PASSWORD must be set")
        _client_instance = WPEngineClient(username=username, password=password)
    return _client_instance


def _reset_client():
    global _client_instance
    _client_instance = None
```

- [ ] **Step 5: Run tests**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_wpe_client.py -v`
Expected: 12 passed

- [ ] **Step 6: Commit**

```bash
git add skills/wpengine/__init__.py skills/wpengine/client.py tests/test_skills/test_wpe_client.py
git commit -m "feat: add WP Engine API client with Basic auth, pagination, and install caching"
```

---

### Task 4: SSH + WP-CLI Client

**Files:**
- Create: `skills/wpengine/ssh.py`
- Create: `tests/test_skills/test_wpe_ssh.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_skills/test_wpe_ssh.py
import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from dataclasses import dataclass
from skills.wpengine.ssh import WPESSHClient, SSHResult
from core.errors import APIError


@pytest.fixture
def mock_paramiko():
    """Mock paramiko.SSHClient."""
    with patch("skills.wpengine.ssh.paramiko") as mock:
        ssh_instance = MagicMock()
        mock.SSHClient.return_value = ssh_instance
        mock.AutoAddPolicy.return_value = MagicMock()

        # Default: successful connection
        ssh_instance.connect.return_value = None

        # Default: successful command
        stdin = MagicMock()
        stdout = MagicMock()
        stderr = MagicMock()
        stdout.read.return_value = b"command output"
        stderr.read.return_value = b""
        stdout.channel.recv_exit_status.return_value = 0
        ssh_instance.exec_command.return_value = (stdin, stdout, stderr)

        yield ssh_instance


def test_ssh_result_success():
    r = SSHResult(stdout="output", stderr="", exit_code=0)
    assert r.success is True


def test_ssh_result_failure():
    r = SSHResult(stdout="", stderr="error", exit_code=1)
    assert r.success is False


@pytest.mark.asyncio
async def test_exec_success(mock_paramiko):
    client = WPESSHClient(install_name="drjones")
    result = await client.exec("ls -la")
    assert result.success is True
    assert result.stdout == "command output"
    assert result.exit_code == 0


@pytest.mark.asyncio
async def test_exec_command_failure(mock_paramiko):
    stdout = MagicMock()
    stderr = MagicMock()
    stdout.read.return_value = b""
    stderr.read.return_value = b"No such file"
    stdout.channel.recv_exit_status.return_value = 1
    mock_paramiko.exec_command.return_value = (MagicMock(), stdout, stderr)

    client = WPESSHClient(install_name="drjones")
    result = await client.exec("cat /nonexistent")
    assert result.success is False
    assert result.exit_code == 1
    assert "No such file" in result.stderr


@pytest.mark.asyncio
async def test_wp_cli(mock_paramiko):
    client = WPESSHClient(install_name="drjones")
    result = await client.wp_cli("core version")
    # Should have called exec_command with "wp core version"
    call_args = mock_paramiko.exec_command.call_args[0][0]
    assert "wp core version" in call_args


@pytest.mark.asyncio
async def test_tail_log(mock_paramiko):
    log_content = b"[error] line1\n[error] line2\n[error] line3\n"
    stdout = MagicMock()
    stdout.read.return_value = log_content
    stdout.channel.recv_exit_status.return_value = 0
    mock_paramiko.exec_command.return_value = (MagicMock(), stdout, MagicMock(read=MagicMock(return_value=b"")))

    client = WPESSHClient(install_name="drjones")
    result = await client.tail_log("/var/log/php/error.log", lines=50)
    assert "line1" in result


@pytest.mark.asyncio
async def test_connection_refused(mock_paramiko):
    import paramiko
    mock_paramiko.connect.side_effect = Exception("Connection refused")

    client = WPESSHClient(install_name="drjones")
    with pytest.raises(APIError, match="ssh"):
        await client.exec("ls")


@pytest.mark.asyncio
async def test_auth_failure(mock_paramiko):
    import paramiko
    mock_paramiko.connect.side_effect = paramiko.AuthenticationException("Auth failed")

    client = WPESSHClient(install_name="drjones")
    with pytest.raises(APIError, match="ssh"):
        await client.exec("ls")


@pytest.mark.asyncio
async def test_check_wp_cli(mock_paramiko):
    client = WPESSHClient(install_name="drjones")
    result = await client.check_wp_cli()
    assert result is True


@pytest.mark.asyncio
async def test_check_wp_cli_not_found(mock_paramiko):
    stdout = MagicMock()
    stderr = MagicMock()
    stdout.read.return_value = b""
    stderr.read.return_value = b"command not found"
    stdout.channel.recv_exit_status.return_value = 127
    mock_paramiko.exec_command.return_value = (MagicMock(), stdout, stderr)

    client = WPESSHClient(install_name="drjones")
    result = await client.check_wp_cli()
    assert result is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_wpe_ssh.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# skills/wpengine/ssh.py
import asyncio
import os
from dataclasses import dataclass
from pathlib import Path
from core.errors import APIError
from core.logger import get_logger

try:
    import paramiko
except ImportError:
    paramiko = None  # type: ignore

log = get_logger("wpengine.ssh")


@dataclass
class SSHResult:
    stdout: str
    stderr: str
    exit_code: int

    @property
    def success(self) -> bool:
        return self.exit_code == 0


class WPESSHClient:
    """SSH client for WP Engine installs using paramiko (wrapped in asyncio.to_thread)."""

    def __init__(
        self,
        install_name: str,
        key_path: str | None = None,
    ):
        if paramiko is None:
            raise APIError("ssh", None, "paramiko not installed — run: pip install paramiko")

        self.install_name = install_name
        self.host = f"{install_name}.ssh.wpengine.net"
        self.username = install_name
        self.key_path = key_path or os.environ.get(
            "WPE_SSH_KEY_PATH",
            str(Path.home() / ".ssh" / "wpengine_ed25519")
        )

    def _connect(self) -> "paramiko.SSHClient":
        """Create and return a connected SSH client (sync)."""
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            ssh.connect(
                hostname=self.host,
                username=self.username,
                key_filename=self.key_path,
                timeout=30,
            )
            return ssh
        except paramiko.AuthenticationException as e:
            raise APIError("ssh", None, f"SSH auth failed for {self.host}: {e}")
        except Exception as e:
            raise APIError("ssh", None, f"SSH connection failed to {self.host}: {e}")

    def _exec_sync(self, command: str, timeout: int = 30) -> SSHResult:
        """Execute a command over SSH (sync)."""
        ssh = self._connect()
        try:
            stdin, stdout, stderr = ssh.exec_command(command, timeout=timeout)
            out = stdout.read().decode("utf-8", errors="replace")
            err = stderr.read().decode("utf-8", errors="replace")
            code = stdout.channel.recv_exit_status()
            return SSHResult(stdout=out, stderr=err, exit_code=code)
        finally:
            ssh.close()

    async def exec(self, command: str, timeout: int = 30) -> SSHResult:
        """Execute a command over SSH (async wrapper)."""
        return await asyncio.to_thread(self._exec_sync, command, timeout)

    async def wp_cli(self, command: str, timeout: int = 30) -> SSHResult:
        """Run a WP-CLI command on the install."""
        full_command = f"cd ~/sites/{self.install_name} && wp {command}"
        return await asyncio.to_thread(self._exec_sync, full_command, timeout)

    async def tail_log(self, log_path: str, lines: int = 100) -> str:
        """Tail a log file and return contents."""
        result = await self.exec(f"tail -n {lines} {log_path}")
        if result.success:
            return result.stdout
        log.warning(f"Failed to tail {log_path}: {result.stderr}")
        return ""

    async def get_site_size(self) -> str:
        """Get site directory size."""
        result = await self.exec(f"du -sh ~/sites/{self.install_name}/")
        return result.stdout.strip() if result.success else "unknown"

    async def check_wp_cli(self) -> bool:
        """Check if WP-CLI is available."""
        result = await self.exec("wp --version")
        return result.success
```

- [ ] **Step 4: Run tests**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_wpe_ssh.py -v`
Expected: 10 passed

- [ ] **Step 5: Commit**

```bash
git add skills/wpengine/ssh.py tests/test_skills/test_wpe_ssh.py
git commit -m "feat: add SSH + WP-CLI client for WP Engine installs"
```

---

### Task 5: MainWP REST API Client

**Files:**
- Create: `skills/wordpress/__init__.py`
- Create: `skills/wordpress/mainwp_client.py`
- Create: `tests/test_skills/test_mainwp_client.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_skills/test_mainwp_client.py
import pytest
import httpx
import respx
from skills.wordpress.mainwp_client import MainWPClient, get_mainwp_client, _reset_client
from core.errors import APIError


DASH = "https://mainwp.example.com"
BASE_V2 = f"{DASH}/wp-json/mainwp/v2"
BASE_V1 = f"{DASH}/wp-json/mainwp/v1"


@pytest.fixture(autouse=True)
def reset():
    _reset_client()
    yield
    _reset_client()


@pytest.fixture
def client():
    return MainWPClient(dashboard_url=DASH, api_key="test-key-123")


# --- Auth ---

@pytest.mark.asyncio
@respx.mock
async def test_bearer_auth_header(client):
    route = respx.get(f"{BASE_V2}/sites").mock(
        return_value=httpx.Response(200, json=[])
    )
    await client.get("/sites")
    assert route.calls[0].request.headers["authorization"] == "Bearer test-key-123"


@pytest.mark.asyncio
@respx.mock
async def test_auth_failure(client):
    respx.get(f"{BASE_V2}/sites").mock(
        return_value=httpx.Response(401, json={"message": "Unauthorized"})
    )
    with pytest.raises(APIError, match="mainwp"):
        await client.get("/sites")


# --- Requests ---

@pytest.mark.asyncio
@respx.mock
async def test_get_success(client):
    from tests.conftest import load_fixture
    respx.get(f"{BASE_V2}/sites").mock(
        return_value=httpx.Response(200, json=load_fixture("mainwp_sites"))
    )
    result = await client.get("/sites")
    assert len(result) == 2


@pytest.mark.asyncio
@respx.mock
async def test_get_paginated(client):
    respx.get(f"{BASE_V2}/sites").mock(side_effect=[
        httpx.Response(200, json=[{"id": 1}, {"id": 2}]),
        httpx.Response(200, json=[{"id": 3}]),
        httpx.Response(200, json=[]),
    ])
    results = await client.get_paginated("/sites", per_page=2)
    assert len(results) == 3


# --- v2 to v1 Fallback ---

@pytest.mark.asyncio
@respx.mock
async def test_v2_to_v1_fallback(client):
    respx.get(f"{BASE_V2}/sites").mock(
        return_value=httpx.Response(404, json={"message": "Not found"})
    )
    respx.get(f"{BASE_V1}/sites").mock(
        return_value=httpx.Response(200, json=[{"id": 1}])
    )
    result = await client.get("/sites")
    assert len(result) == 1


# --- Network Error ---

@pytest.mark.asyncio
@respx.mock
async def test_network_error(client):
    respx.get(f"{BASE_V2}/sites").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(APIError, match="mainwp"):
        await client.get("/sites")


# --- Graceful None ---

def test_no_config_returns_none(monkeypatch):
    monkeypatch.delenv("MAINWP_URL", raising=False)
    monkeypatch.delenv("MAINWP_API_KEY", raising=False)
    client = get_mainwp_client()
    assert client is None


# --- Singleton ---

def test_singleton(monkeypatch):
    monkeypatch.setenv("MAINWP_URL", DASH)
    monkeypatch.setenv("MAINWP_API_KEY", "key")
    c1 = get_mainwp_client()
    c2 = get_mainwp_client()
    assert c1 is c2
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_mainwp_client.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# skills/wordpress/__init__.py
```

```python
# skills/wordpress/mainwp_client.py
import asyncio
import os
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from core.errors import APIError, ConfigError
from core.logger import get_logger

log = get_logger("wordpress.mainwp")


class _RetryableAPIError(Exception):
    pass


def _raise_retry_exhausted(retry_state):
    raise APIError("mainwp", None, f"Failed after {retry_state.attempt_number} retries")


class MainWPClient:
    """Async MainWP REST API client with Bearer auth, pagination, and v2→v1 fallback."""

    def __init__(self, dashboard_url: str, api_key: str):
        self._dashboard_url = dashboard_url.rstrip("/")
        self._api_key = api_key
        self._semaphore = asyncio.Semaphore(1)
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _url(self, endpoint: str, version: str = "v2") -> str:
        ep = endpoint.lstrip("/")
        return f"{self._dashboard_url}/wp-json/mainwp/{version}/{ep}"

    # --- REST Methods ---

    async def get(self, endpoint: str, params: dict | None = None) -> dict | list:
        return await self._request("GET", endpoint, params=params)

    async def post(self, endpoint: str, json: dict | None = None) -> dict | list:
        return await self._request("POST", endpoint, json=json)

    async def get_paginated(self, endpoint: str, params: dict | None = None, per_page: int = 100) -> list:
        """Fetch all pages. Stops when empty result returned."""
        all_results = []
        offset = 0
        params = dict(params or {})
        while True:
            params["per_page"] = str(per_page)
            params["offset"] = str(offset)
            data = await self.get(endpoint, params=params)
            if not isinstance(data, list):
                data = data.get("data", []) if isinstance(data, dict) else []
            if not data:
                break
            all_results.extend(data)
            if len(data) < per_page:
                break
            offset += per_page
        return all_results

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(_RetryableAPIError),
        retry_error_callback=_raise_retry_exhausted,
    )
    async def _request(self, method: str, endpoint: str, **kwargs) -> dict | list:
        url = self._url(endpoint, "v2")
        async with self._semaphore:
            try:
                async with httpx.AsyncClient(timeout=30) as http:
                    resp = await http.request(method, url, headers=self._headers, **kwargs)

                # v2 not found → try v1
                if resp.status_code == 404:
                    log.info(f"MainWP v2 returned 404 for {endpoint}, trying v1")
                    url_v1 = self._url(endpoint, "v1")
                    async with httpx.AsyncClient(timeout=30) as http:
                        resp = await http.request(method, url_v1, headers=self._headers, **kwargs)

                if resp.status_code == 429:
                    wait = int(resp.headers.get("Retry-After", "5"))
                    await asyncio.sleep(wait)
                    raise _RetryableAPIError("rate limited")

                if resp.status_code >= 500:
                    raise _RetryableAPIError(f"server error {resp.status_code}")

                if resp.status_code in (401, 403):
                    raise APIError("mainwp", resp.status_code, "Invalid MainWP API credentials")

                if resp.status_code >= 400:
                    raise APIError("mainwp", resp.status_code, f"API error: {resp.text[:200]}")

                return resp.json()

            except _RetryableAPIError:
                raise
            except APIError:
                raise
            except httpx.HTTPError as e:
                raise APIError("mainwp", None, f"Network error: {e}")

    # --- Site Helpers ---

    async def get_sites(self) -> list:
        return await self.get_paginated("/sites")

    async def get_site(self, site_id: int) -> dict:
        result = await self.get(f"/sites/{site_id}")
        return result if isinstance(result, dict) else {}

    async def get_site_plugins(self, site_id: int) -> list:
        """Get plugins for a specific site."""
        try:
            result = await self.get(f"/sites/{site_id}/plugins")
            return result if isinstance(result, list) else []
        except APIError:
            # Fallback to v1 query param style
            result = await self.get("/site/site-installed-plugins", params={"site_id": str(site_id)})
            return result if isinstance(result, list) else []

    async def get_all_plugins(self) -> list:
        return await self.get_paginated("/plugins")

    async def get_available_updates(self) -> list:
        result = await self.get("/updates")
        return result if isinstance(result, list) else []


# --- Singleton ---

_client_instance: MainWPClient | None = None


def get_mainwp_client() -> MainWPClient | None:
    """Get MainWP client. Returns None if not configured (graceful degradation)."""
    global _client_instance
    if _client_instance is None:
        url = os.environ.get("MAINWP_URL")
        key = os.environ.get("MAINWP_API_KEY")
        if not url or not key:
            log.warning("MAINWP_URL/MAINWP_API_KEY not set — MainWP integration disabled")
            return None
        _client_instance = MainWPClient(dashboard_url=url, api_key=key)
    return _client_instance


def _reset_client():
    global _client_instance
    _client_instance = None
```

- [ ] **Step 4: Run tests**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_mainwp_client.py -v`
Expected: 8 passed

- [ ] **Step 5: Run ALL tests**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/ --tb=short -q`
Expected: All pass (137 existing + ~30 new = ~167)

- [ ] **Step 6: Commit**

```bash
git add skills/wordpress/__init__.py skills/wordpress/mainwp_client.py tests/test_skills/test_mainwp_client.py
git commit -m "feat: add MainWP REST API client with Bearer auth, v2→v1 fallback"
```

---

## Summary — Plan 3A

| Task | Component | Tests |
|------|-----------|-------|
| 1 | paramiko dep + required-plugins.yml + .env update | 0 |
| 2 | Test fixtures (11 files) | 0 |
| 3 | WPEngineClient (singleton, Basic auth, pagination, install cache) | ~12 |
| 4 | WPESSHClient (paramiko, asyncio.to_thread, WP-CLI, tail_log) | ~10 |
| 5 | MainWPClient (singleton, Bearer auth, v2→v1 fallback, graceful None) | ~8 |

**Total new tests: ~30**
**Running total after 3A: ~167 tests**

**After Plan 3A:** All three clients are in place. Plan 3B builds the 9 domain skills on top of them.

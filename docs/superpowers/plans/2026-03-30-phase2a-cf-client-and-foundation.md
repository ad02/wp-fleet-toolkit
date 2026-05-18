# Phase 2A: CF Client & Foundation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Cloudflare API client, Monday.com client, target resolver, test fixtures, and config files — the foundation all CF skills depend on.

**Architecture:** Singleton async CF client with global rate limiter, zone ID cache, and auto-pagination. Monday.com direct GraphQL API client (not MCP). Shared target resolver maps domain/account/"all" to zone IDs. YAML-based O2O standards config.

**Tech Stack:** Python 3.11+, httpx, tenacity, pyyaml, respx (mocking), pytest-asyncio

---

## File Structure

```
core/errors.py                          # MODIFY: add APIError
data/standards/cf-config.yml            # CREATE: O2O standards
data/standards/monday-config.yml        # CREATE: Monday board mappings
.env.example                            # MODIFY: add MONDAY_API_TOKEN
tests/fixtures/                         # CREATE: 15 JSON fixture files
skills/cloudflare/__init__.py           # CREATE
skills/cloudflare/client.py             # CREATE: singleton async CF client
skills/cloudflare/_resolve.py           # CREATE: target → zone ID resolver
skills/monday/__init__.py               # CREATE
skills/monday/client.py                 # CREATE: Monday GraphQL client
skills/monday/site_status.py            # CREATE: site status skill
tests/test_skills/test_cf_client.py     # CREATE: ~18 tests
tests/test_skills/test_cf_resolve.py    # CREATE: ~5 tests
tests/test_skills/test_monday_client.py # CREATE: ~4 tests
tests/test_skills/test_monday_site_status.py # CREATE: ~5 tests
```

---

### Task 1: Add APIError to core/errors.py

**Files:**
- Modify: `core/errors.py`

- [ ] **Step 1: Add APIError class**

Add after the `LLMError` class in `core/errors.py`:

```python
class APIError(ToolkitError):
    """Raised when an external API call fails (Cloudflare, WP Engine, Monday, etc.)."""

    def __init__(self, service: str, status_code: int | None = None, message: str = ""):
        self.service = service
        self.status_code = status_code
        msg = f"{service} API error"
        if status_code:
            msg += f" ({status_code})"
        if message:
            msg += f": {message}"
        super().__init__(msg)
```

- [ ] **Step 2: Verify import works**

Run: `cd d:/wp-fleet-toolkit && python -c "from core.errors import APIError; e = APIError('cloudflare', 429, 'rate limited'); print(e)"`
Expected: `cloudflare API error (429): rate limited`

- [ ] **Step 3: Commit**

```bash
git add core/errors.py
git commit -m "feat: add APIError for external API failures"
```

---

### Task 2: Create O2O Standards Config

**Files:**
- Create: `data/standards/cf-config.yml`
- Create: `data/standards/monday-config.yml`
- Modify: `.env.example`

- [ ] **Step 1: Create cf-config.yml**

```yaml
# data/standards/cf-config.yml
# O2O standards — all CF audit/verify skills reference this file

o2o_base: &o2o_base
  ssl: strict
  always_use_https: "on"
  security_header:
    enabled: true
    max_age: 31536000
  rocket_loader: "off"
  early_hints: "on"
  automatic_platform_optimization:
    enabled: false
  minify:
    css: "off"
    html: "off"
    js: "off"
  smart_tiered_cache: "on"
  cache_rule_required: true

o2o_lite:
  <<: *o2o_base
  waf_challenge_rule_required: false

o2o_full:
  <<: *o2o_base
  waf_challenge_rule_required: true
  challenge_expression: '(ip.src.country ne "US" and not cf.client.bot)'
  challenge_action: managed_challenge

dns_requirements:
  www_record:
    type: CNAME
    content: wp.wpenginepowered.com
    proxied: true

divi_cache_exclusions:
  - 'http.request.uri.query contains "et_fb"'
  - 'http.request.uri.query contains "et_bfb"'
  - 'http.request.uri.query contains "et_pb_preview"'

wp_cache_exclusions:
  - 'starts_with(http.request.uri.path, "/wp-")'
  - 'http.cookie contains "wordpress_logged_in"'
```

- [ ] **Step 2: Create monday-config.yml**

```yaml
# data/standards/monday-config.yml
# Monday.com board configuration for site status lookups

site_board_id: 0  # Replace with actual board ID
status_column_id: "status"
domain_column_id: "text0"
client_name_column_id: "text1"

status_mapping:
  "Working on it": "active"
  "Done": "active"
  "Notice to Cancel": "cancelling"
  "Cancelled": "cancelled"
  "Stuck": "issue"
```

- [ ] **Step 3: Update .env.example**

Add these lines to `.env.example`:

```
MONDAY_API_TOKEN=
MONDAY_BOARD_ID=
```

- [ ] **Step 4: Commit**

```bash
git add data/standards/cf-config.yml data/standards/monday-config.yml .env.example
git commit -m "feat: add O2O standards config and Monday board mappings"
```

---

### Task 3: Create Test Fixtures

**Files:**
- Create: `tests/fixtures/` directory with 15 JSON files

- [ ] **Step 1: Create all fixture files**

`tests/fixtures/cf_zone_list_page1.json` — First page of zones (50 zones, total_pages=2):
```json
{
  "success": true,
  "result": [
    {"id": "zone_001", "name": "drjones.com", "status": "active", "plan": {"name": "Pro"}},
    {"id": "zone_002", "name": "smithderm.com", "status": "active", "plan": {"name": "Pro"}}
  ],
  "result_info": {"page": 1, "per_page": 50, "count": 2, "total_count": 4, "total_pages": 2}
}
```

`tests/fixtures/cf_zone_list_page2.json` — Second page:
```json
{
  "success": true,
  "result": [
    {"id": "zone_003", "name": "example-medspa.com", "status": "active", "plan": {"name": "Pro"}},
    {"id": "zone_004", "name": "example-plasticsurg.com", "status": "active", "plan": {"name": "Pro"}}
  ],
  "result_info": {"page": 2, "per_page": 50, "count": 2, "total_count": 4, "total_pages": 2}
}
```

`tests/fixtures/cf_zone_single.json` — Single zone lookup by name:
```json
{
  "success": true,
  "result": [{"id": "zone_001", "name": "drjones.com", "status": "active", "plan": {"name": "Pro"}}],
  "result_info": {"page": 1, "per_page": 50, "count": 1, "total_count": 1, "total_pages": 1}
}
```

`tests/fixtures/cf_zone_empty.json` — Zone not found:
```json
{
  "success": true,
  "result": [],
  "result_info": {"page": 1, "per_page": 50, "count": 0, "total_count": 0, "total_pages": 1}
}
```

`tests/fixtures/cf_settings_compliant.json` — All O2O settings correct:
```json
{
  "success": true,
  "result": [
    {"id": "ssl", "value": "strict", "editable": true},
    {"id": "always_use_https", "value": "on", "editable": true},
    {"id": "security_header", "value": {"strict_transport_security": {"enabled": true, "max_age": 31536000, "include_subdomains": false, "nosniff": true, "preload": false}}, "editable": true},
    {"id": "rocket_loader", "value": "off", "editable": true},
    {"id": "early_hints", "value": "on", "editable": true},
    {"id": "automatic_platform_optimization", "value": {"enabled": false, "cf": false, "wordpress": false, "wp_plugin": false, "hostnames": [], "cache_by_device_type": false}, "editable": true},
    {"id": "minify", "value": {"css": "off", "html": "off", "js": "off"}, "editable": true}
  ]
}
```

`tests/fixtures/cf_settings_drifted.json` — SSL wrong, APO enabled:
```json
{
  "success": true,
  "result": [
    {"id": "ssl", "value": "flexible", "editable": true},
    {"id": "always_use_https", "value": "on", "editable": true},
    {"id": "security_header", "value": {"strict_transport_security": {"enabled": false, "max_age": 0}}, "editable": true},
    {"id": "rocket_loader", "value": "on", "editable": true},
    {"id": "early_hints", "value": "off", "editable": true},
    {"id": "automatic_platform_optimization", "value": {"enabled": true, "cf": true, "wordpress": true}, "editable": true},
    {"id": "minify", "value": {"css": "on", "html": "on", "js": "on"}, "editable": true}
  ]
}
```

`tests/fixtures/cf_dns_records_o2o.json` — Correct O2O DNS:
```json
{
  "success": true,
  "result": [
    {"id": "rec_001", "type": "CNAME", "name": "www.drjones.com", "content": "wp.wpenginepowered.com", "proxied": true, "ttl": 1},
    {"id": "rec_002", "type": "A", "name": "drjones.com", "content": "141.193.213.10", "proxied": false, "ttl": 1}
  ]
}
```

`tests/fixtures/cf_dns_records_wrong.json` — Wrong CNAME, unproxied:
```json
{
  "success": true,
  "result": [
    {"id": "rec_001", "type": "CNAME", "name": "www.smithderm.com", "content": "smithderm.wpengine.com", "proxied": false, "ttl": 300},
    {"id": "rec_002", "type": "A", "name": "smithderm.com", "content": "141.193.213.10", "proxied": false, "ttl": 1}
  ]
}
```

`tests/fixtures/cf_waf_rules_full.json` — Zone with non-US challenge:
```json
{
  "success": true,
  "result": {
    "id": "ruleset_001",
    "phase": "http_request_firewall_custom",
    "rules": [
      {
        "id": "rule_001",
        "expression": "(ip.src.country ne \"US\" and not cf.client.bot)",
        "action": "managed_challenge",
        "description": "Challenge Non-US Traffic",
        "enabled": true
      }
    ]
  }
}
```

`tests/fixtures/cf_waf_rules_empty.json` — No custom rules:
```json
{
  "success": true,
  "result": {
    "id": "ruleset_002",
    "phase": "http_request_firewall_custom",
    "rules": []
  }
}
```

`tests/fixtures/cf_cache_rule.json` — Cache ruleset:
```json
{
  "success": true,
  "result": {
    "id": "ruleset_003",
    "phase": "http_request_cache_settings",
    "rules": [
      {
        "id": "rule_cache_001",
        "expression": "(http.host eq \"www.drjones.com\" and not starts_with(http.request.uri.path, \"/wp-\") and not http.cookie contains \"wordpress_logged_in\")",
        "action": "set_cache_settings",
        "action_parameters": {"cache": true, "edge_ttl": {"mode": "override_origin", "default": 7200}},
        "description": "Cache HTML (exclude WP)"
      }
    ]
  }
}
```

`tests/fixtures/cf_graphql_traffic.json` — 7-day traffic:
```json
{
  "data": {
    "viewer": {
      "zones": [
        {
          "httpRequests1dGroups": [
            {"dimensions": {"date": "2026-03-24"}, "sum": {"requests": 6500, "cachedRequests": 5200, "bytes": 45000000, "cachedBytes": 36000000, "threats": 1800}, "uniq": {"uniques": 320}},
            {"dimensions": {"date": "2026-03-25"}, "sum": {"requests": 6200, "cachedRequests": 4900, "bytes": 42000000, "cachedBytes": 33000000, "threats": 1600}, "uniq": {"uniques": 310}},
            {"dimensions": {"date": "2026-03-26"}, "sum": {"requests": 6800, "cachedRequests": 5500, "bytes": 48000000, "cachedBytes": 39000000, "threats": 2000}, "uniq": {"uniques": 340}}
          ]
        }
      ]
    }
  }
}
```

`tests/fixtures/cf_graphql_security.json` — Security events (single day):
```json
{
  "data": {
    "viewer": {
      "zones": [
        {
          "firewallEventsAdaptiveGroups": [
            {"count": 1200, "dimensions": {"action": "managed_challenge", "clientCountryName": "CN"}},
            {"count": 800, "dimensions": {"action": "managed_challenge", "clientCountryName": "RU"}},
            {"count": 300, "dimensions": {"action": "block", "clientCountryName": "CN"}},
            {"count": 100, "dimensions": {"action": "block", "clientCountryName": "IN"}}
          ]
        }
      ]
    }
  }
}
```

`tests/fixtures/cf_graphql_empty.json` — No traffic:
```json
{
  "data": {
    "viewer": {
      "zones": [
        {
          "httpRequests1dGroups": [],
          "firewallEventsAdaptiveGroups": []
        }
      ]
    }
  }
}
```

`tests/fixtures/cf_security_headers.json` — HSTS + transform rules:
```json
{
  "success": true,
  "result": {
    "id": "ruleset_headers",
    "phase": "http_response_headers_transform",
    "rules": [
      {
        "id": "rule_headers_001",
        "expression": "true",
        "action": "rewrite",
        "action_parameters": {
          "headers": {
            "X-Content-Type-Options": {"operation": "set", "value": "nosniff"},
            "X-Frame-Options": {"operation": "set", "value": "SAMEORIGIN"},
            "Referrer-Policy": {"operation": "set", "value": "strict-origin-when-cross-origin"}
          }
        }
      }
    ]
  }
}
```

`tests/fixtures/monday_board_response.json` — Monday items:
```json
{
  "data": {
    "boards": [
      {
        "items_page": {
          "items": [
            {
              "name": "Dr. Jones - drjones.com",
              "column_values": [
                {"id": "status", "text": "Working on it"},
                {"id": "text0", "text": "drjones.com"},
                {"id": "text1", "text": "Dr. Jones"}
              ]
            },
            {
              "name": "Smith Derm - smithderm.com",
              "column_values": [
                {"id": "status", "text": "Notice to Cancel"},
                {"id": "text0", "text": "smithderm.com"},
                {"id": "text1", "text": "Smith Dermatology"}
              ]
            }
          ]
        }
      }
    ]
  }
}
```

- [ ] **Step 2: Create conftest fixture loader**

Add to `tests/conftest.py`:

```python
import json
from pathlib import Path

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    """Load a JSON fixture file by name (without .json extension)."""
    path = FIXTURES_DIR / f"{name}.json"
    return json.loads(path.read_text())
```

- [ ] **Step 3: Commit**

```bash
git add tests/fixtures/ tests/conftest.py
git commit -m "feat: add test fixtures for CF and Monday API responses"
```

---

### Task 4: Cloudflare API Client

**Files:**
- Create: `skills/cloudflare/__init__.py`
- Create: `skills/cloudflare/client.py`
- Create: `tests/test_skills/test_cf_client.py`

- [ ] **Step 1: Create empty __init__.py**

```python
# skills/cloudflare/__init__.py
```

- [ ] **Step 2: Write the failing tests**

```python
# tests/test_skills/test_cf_client.py
import pytest
import httpx
import respx
from skills.cloudflare.client import CloudflareClient, get_cf_client
from core.errors import APIError, ConfigError


@pytest.fixture
def client():
    return CloudflareClient(api_token="test-token-123")


# --- Auth ---

@pytest.mark.asyncio
@respx.mock
async def test_auth_header_sent(client):
    route = respx.get("https://api.cloudflare.com/client/v4/zones").mock(
        return_value=httpx.Response(200, json={"success": True, "result": [], "result_info": {"page": 1, "per_page": 50, "count": 0, "total_count": 0, "total_pages": 1}})
    )
    await client.get("/zones")
    assert route.calls[0].request.headers["authorization"] == "Bearer test-token-123"


@pytest.mark.asyncio
@respx.mock
async def test_auth_failure_401(client):
    respx.get("https://api.cloudflare.com/client/v4/zones").mock(
        return_value=httpx.Response(401, json={"success": False, "errors": [{"message": "Invalid API Token"}]})
    )
    with pytest.raises(APIError, match="cloudflare"):
        await client.get("/zones")


@pytest.mark.asyncio
@respx.mock
async def test_auth_forbidden_403(client):
    respx.get("https://api.cloudflare.com/client/v4/zones").mock(
        return_value=httpx.Response(403, json={"success": False, "errors": [{"message": "Forbidden"}]})
    )
    with pytest.raises(APIError, match="cloudflare"):
        await client.get("/zones")


# --- Pagination ---

@pytest.mark.asyncio
@respx.mock
async def test_get_paginated_single_page(client):
    respx.get("https://api.cloudflare.com/client/v4/zones").mock(
        return_value=httpx.Response(200, json={
            "success": True,
            "result": [{"id": "z1", "name": "a.com"}],
            "result_info": {"page": 1, "per_page": 50, "count": 1, "total_count": 1, "total_pages": 1}
        })
    )
    results = await client.get_paginated("/zones")
    assert len(results) == 1
    assert results[0]["name"] == "a.com"


@pytest.mark.asyncio
@respx.mock
async def test_get_paginated_multi_page(client):
    respx.get("https://api.cloudflare.com/client/v4/zones", params__contains={"page": "1"}).mock(
        return_value=httpx.Response(200, json={
            "success": True,
            "result": [{"id": "z1", "name": "a.com"}, {"id": "z2", "name": "b.com"}],
            "result_info": {"page": 1, "per_page": 2, "count": 2, "total_count": 3, "total_pages": 2}
        })
    )
    respx.get("https://api.cloudflare.com/client/v4/zones", params__contains={"page": "2"}).mock(
        return_value=httpx.Response(200, json={
            "success": True,
            "result": [{"id": "z3", "name": "c.com"}],
            "result_info": {"page": 2, "per_page": 2, "count": 1, "total_count": 3, "total_pages": 2}
        })
    )
    results = await client.get_paginated("/zones", per_page=2)
    assert len(results) == 3


@pytest.mark.asyncio
@respx.mock
async def test_get_paginated_empty(client):
    respx.get("https://api.cloudflare.com/client/v4/zones").mock(
        return_value=httpx.Response(200, json={
            "success": True, "result": [],
            "result_info": {"page": 1, "per_page": 50, "count": 0, "total_count": 0, "total_pages": 1}
        })
    )
    results = await client.get_paginated("/zones")
    assert results == []


# --- Rate Limiting ---

@pytest.mark.asyncio
@respx.mock
async def test_rate_limit_429_retries(client):
    call_count = 0
    def side_effect(request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(429, headers={"Retry-After": "1"}, json={"success": False})
        return httpx.Response(200, json={"success": True, "result": [{"id": "z1"}], "result_info": {"page": 1, "per_page": 50, "count": 1, "total_count": 1, "total_pages": 1}})

    respx.get("https://api.cloudflare.com/client/v4/zones").mock(side_effect=side_effect)
    result = await client.get("/zones")
    assert result["success"] is True
    assert call_count == 2


# --- Server Errors ---

@pytest.mark.asyncio
@respx.mock
async def test_server_error_retries_then_fails(client):
    respx.get("https://api.cloudflare.com/client/v4/zones").mock(
        return_value=httpx.Response(500, json={"success": False, "errors": [{"message": "Internal"}]})
    )
    with pytest.raises(APIError, match="cloudflare"):
        await client.get("/zones")


# --- Network Errors ---

@pytest.mark.asyncio
@respx.mock
async def test_network_timeout(client):
    respx.get("https://api.cloudflare.com/client/v4/zones").mock(side_effect=httpx.ConnectTimeout("timeout"))
    with pytest.raises(APIError, match="cloudflare"):
        await client.get("/zones")


@pytest.mark.asyncio
@respx.mock
async def test_connection_refused(client):
    respx.get("https://api.cloudflare.com/client/v4/zones").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(APIError, match="cloudflare"):
        await client.get("/zones")


# --- Zone ID Cache ---

@pytest.mark.asyncio
@respx.mock
async def test_get_zone_id_caches(client):
    respx.get("https://api.cloudflare.com/client/v4/zones", params__contains={"name": "drjones.com"}).mock(
        return_value=httpx.Response(200, json={
            "success": True, "result": [{"id": "zone_001", "name": "drjones.com"}],
            "result_info": {"page": 1, "per_page": 50, "count": 1, "total_count": 1, "total_pages": 1}
        })
    )
    id1 = await client.get_zone_id("drjones.com")
    id2 = await client.get_zone_id("drjones.com")
    assert id1 == "zone_001"
    assert id2 == "zone_001"
    # Only one API call made (second was cached)
    assert len(respx.calls) == 1


@pytest.mark.asyncio
@respx.mock
async def test_get_zone_id_not_found(client):
    respx.get("https://api.cloudflare.com/client/v4/zones", params__contains={"name": "nope.com"}).mock(
        return_value=httpx.Response(200, json={
            "success": True, "result": [],
            "result_info": {"page": 1, "per_page": 50, "count": 0, "total_count": 0, "total_pages": 1}
        })
    )
    with pytest.raises(APIError, match="not found"):
        await client.get_zone_id("nope.com")


# --- GraphQL ---

@pytest.mark.asyncio
@respx.mock
async def test_graphql_query(client):
    respx.post("https://api.cloudflare.com/client/v4/graphql").mock(
        return_value=httpx.Response(200, json={
            "data": {"viewer": {"zones": [{"httpRequests1dGroups": []}]}},
            "errors": None
        })
    )
    result = await client.graphql("query { viewer { zones { httpRequests1dGroups { sum { requests } } } } }")
    assert "data" in result


@pytest.mark.asyncio
@respx.mock
async def test_graphql_error(client):
    respx.post("https://api.cloudflare.com/client/v4/graphql").mock(
        return_value=httpx.Response(200, json={
            "data": None,
            "errors": [{"message": "Query too complex"}]
        })
    )
    with pytest.raises(APIError, match="GraphQL"):
        await client.graphql("query { bad }")


# --- Zone Settings ---

@pytest.mark.asyncio
@respx.mock
async def test_get_zone_settings(client):
    from tests.conftest import load_fixture
    respx.get("https://api.cloudflare.com/client/v4/zones/zone_001/settings").mock(
        return_value=httpx.Response(200, json=load_fixture("cf_settings_compliant"))
    )
    settings = await client.get_zone_settings("zone_001")
    assert settings["ssl"] == "strict"
    assert settings["rocket_loader"] == "off"


# --- Singleton ---

def test_singleton_returns_same_instance():
    import os
    os.environ["CF_API_TOKEN"] = "test-token"
    from skills.cloudflare.client import _reset_client
    _reset_client()  # reset for test isolation
    c1 = get_cf_client()
    c2 = get_cf_client()
    assert c1 is c2
    _reset_client()
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_cf_client.py -v`
Expected: FAIL — module not found

- [ ] **Step 4: Write the implementation**

```python
# skills/cloudflare/client.py
import asyncio
import os
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from core.errors import APIError, ConfigError
from core.logger import get_logger

log = get_logger("cloudflare.client")

BASE_URL = "https://api.cloudflare.com/client/v4"
GRAPHQL_URL = f"{BASE_URL}/graphql"


class _RetryableAPIError(Exception):
    """Internal: triggers tenacity retry."""
    pass


class CloudflareClient:
    """Async Cloudflare API v4 client with rate limiting, pagination, and zone caching."""

    def __init__(self, api_token: str):
        self._token = api_token
        self._zone_cache: dict[str, str] = {}
        self._rest_semaphore = asyncio.Semaphore(4)
        self._graphql_semaphore = asyncio.Semaphore(1)
        self._headers = {
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        }

    # --- REST Methods ---

    async def get(self, path: str, params: dict | None = None) -> dict:
        return await self._request("GET", path, params=params)

    async def post(self, path: str, json: dict | None = None) -> dict:
        return await self._request("POST", path, json=json)

    async def patch(self, path: str, json: dict | None = None) -> dict:
        return await self._request("PATCH", path, json=json)

    async def delete(self, path: str) -> dict:
        return await self._request("DELETE", path)

    async def get_paginated(self, path: str, params: dict | None = None, per_page: int = 50) -> list:
        """Fetch all pages of a paginated endpoint."""
        all_results = []
        page = 1
        params = dict(params or {})
        while True:
            params["page"] = str(page)
            params["per_page"] = str(per_page)
            data = await self.get(path, params=params)
            all_results.extend(data.get("result", []))
            info = data.get("result_info", {})
            if page >= info.get("total_pages", 1):
                break
            page += 1
        return all_results

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(_RetryableAPIError),
        reraise=True,
    )
    async def _request(self, method: str, path: str, **kwargs) -> dict:
        url = f"{BASE_URL}{path}" if path.startswith("/") else f"{BASE_URL}/{path}"
        async with self._rest_semaphore:
            try:
                async with httpx.AsyncClient(timeout=30) as http:
                    resp = await http.request(method, url, headers=self._headers, **kwargs)

                if resp.status_code == 429:
                    wait = int(resp.headers.get("Retry-After", "5"))
                    log.warning(f"Rate limited, waiting {wait}s")
                    await asyncio.sleep(wait)
                    raise _RetryableAPIError("rate limited")

                if resp.status_code >= 500:
                    raise _RetryableAPIError(f"server error {resp.status_code}")

                if resp.status_code in (401, 403):
                    raise APIError("cloudflare", resp.status_code, "Invalid or insufficient API token")

                data = resp.json()
                if not data.get("success", True) and "errors" in data:
                    errors = data.get("errors", [])
                    msg = errors[0].get("message", "Unknown error") if errors else "Unknown error"
                    raise APIError("cloudflare", resp.status_code, msg)

                return data

            except _RetryableAPIError:
                raise
            except APIError:
                raise
            except httpx.HTTPError as e:
                raise APIError("cloudflare", None, f"Network error: {e}")

    # --- GraphQL ---

    async def graphql(self, query: str, variables: dict | None = None) -> dict:
        async with self._graphql_semaphore:
            try:
                async with httpx.AsyncClient(timeout=60) as http:
                    resp = await http.post(
                        GRAPHQL_URL,
                        headers=self._headers,
                        json={"query": query, "variables": variables or {}},
                    )
                data = resp.json()
                if data.get("errors"):
                    msg = data["errors"][0].get("message", "GraphQL error")
                    raise APIError("cloudflare", None, f"GraphQL error: {msg}")
                return data

            except APIError:
                raise
            except httpx.HTTPError as e:
                raise APIError("cloudflare", None, f"GraphQL network error: {e}")

    # --- Zone Helpers ---

    async def get_zone_id(self, domain: str) -> str:
        """Get zone ID for a domain, with caching."""
        if domain in self._zone_cache:
            return self._zone_cache[domain]

        data = await self.get("/zones", params={"name": domain})
        zones = data.get("result", [])
        if not zones:
            raise APIError("cloudflare", 404, f"Zone not found for domain: {domain}")

        zone_id = zones[0]["id"]
        self._zone_cache[domain] = zone_id
        log.debug(f"Cached zone ID: {domain} -> {zone_id}")
        return zone_id

    async def get_all_zones(self) -> list[dict]:
        """Get all zones with pagination, populates cache."""
        zones = await self.get_paginated("/zones")
        for z in zones:
            self._zone_cache[z["name"]] = z["id"]
        log.info(f"Loaded {len(zones)} zones into cache")
        return zones

    async def get_zone_settings(self, zone_id: str) -> dict:
        """Get all settings for a zone as a flat dict {setting_id: value}."""
        data = await self.get(f"/zones/{zone_id}/settings")
        settings = {}
        for item in data.get("result", []):
            settings[item["id"]] = item["value"]
        return settings

    async def get_ruleset(self, zone_id: str, phase: str) -> dict | None:
        """Get a ruleset for a zone by phase. Returns None if not found."""
        try:
            data = await self.get(f"/zones/{zone_id}/rulesets/phases/{phase}/entrypoint")
            return data.get("result")
        except APIError as e:
            if e.status_code == 404:
                return None
            raise


# --- Singleton ---

_client_instance: CloudflareClient | None = None


def get_cf_client() -> CloudflareClient:
    """Get or create the singleton CloudflareClient."""
    global _client_instance
    if _client_instance is None:
        token = os.environ.get("CF_API_TOKEN")
        if not token:
            raise ConfigError("CF_API_TOKEN environment variable not set")
        _client_instance = CloudflareClient(api_token=token)
    return _client_instance


def _reset_client():
    """Reset singleton for testing."""
    global _client_instance
    _client_instance = None
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_cf_client.py -v`
Expected: 18 passed

- [ ] **Step 6: Commit**

```bash
git add skills/cloudflare/__init__.py skills/cloudflare/client.py tests/test_skills/test_cf_client.py
git commit -m "feat: add Cloudflare API client with rate limiting, pagination, and zone caching"
```

---

### Task 5: Target Resolver

**Files:**
- Create: `skills/cloudflare/_resolve.py`
- Create: `tests/test_skills/test_cf_resolve.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_skills/test_cf_resolve.py
import pytest
import json
import respx
import httpx
from skills.cloudflare._resolve import resolve_targets
from skills.cloudflare.client import CloudflareClient


@pytest.fixture
def client():
    return CloudflareClient(api_token="test-token")


@pytest.fixture
def sites_json(tmp_path):
    sites = {
        "sites": [
            {"domain": "drjones.com", "wpe_account": "account-1", "active": True},
            {"domain": "smithderm.com", "wpe_account": "account-1", "active": True},
            {"domain": "medspa.com", "wpe_account": "account-2", "active": True},
            {"domain": "inactive.com", "wpe_account": "account-1", "active": False},
        ]
    }
    path = tmp_path / "data" / "sites.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(sites))
    return tmp_path


@pytest.mark.asyncio
@respx.mock
async def test_resolve_single_domain(client, sites_json):
    respx.get("https://api.cloudflare.com/client/v4/zones", params__contains={"name": "drjones.com"}).mock(
        return_value=httpx.Response(200, json={
            "success": True, "result": [{"id": "z1", "name": "drjones.com"}],
            "result_info": {"page": 1, "per_page": 50, "count": 1, "total_count": 1, "total_pages": 1}
        })
    )
    targets = await resolve_targets("drjones.com", client, root_dir=sites_json)
    assert len(targets) == 1
    assert targets[0] == {"domain": "drjones.com", "zone_id": "z1"}


@pytest.mark.asyncio
@respx.mock
async def test_resolve_account(client, sites_json):
    respx.get("https://api.cloudflare.com/client/v4/zones", params__contains={"name": "drjones.com"}).mock(
        return_value=httpx.Response(200, json={"success": True, "result": [{"id": "z1", "name": "drjones.com"}], "result_info": {"page": 1, "per_page": 50, "count": 1, "total_count": 1, "total_pages": 1}})
    )
    respx.get("https://api.cloudflare.com/client/v4/zones", params__contains={"name": "smithderm.com"}).mock(
        return_value=httpx.Response(200, json={"success": True, "result": [{"id": "z2", "name": "smithderm.com"}], "result_info": {"page": 1, "per_page": 50, "count": 1, "total_count": 1, "total_pages": 1}})
    )
    targets = await resolve_targets("account-1", client, root_dir=sites_json)
    assert len(targets) == 2
    domains = [t["domain"] for t in targets]
    assert "drjones.com" in domains
    assert "smithderm.com" in domains
    assert "inactive.com" not in domains


@pytest.mark.asyncio
@respx.mock
async def test_resolve_all(client, sites_json):
    for domain, zid in [("drjones.com", "z1"), ("smithderm.com", "z2"), ("medspa.com", "z3")]:
        respx.get("https://api.cloudflare.com/client/v4/zones", params__contains={"name": domain}).mock(
            return_value=httpx.Response(200, json={"success": True, "result": [{"id": zid, "name": domain}], "result_info": {"page": 1, "per_page": 50, "count": 1, "total_count": 1, "total_pages": 1}})
        )
    targets = await resolve_targets("all", client, root_dir=sites_json)
    assert len(targets) == 3


@pytest.mark.asyncio
@respx.mock
async def test_resolve_unknown_account(client, sites_json):
    targets = await resolve_targets("account-99", client, root_dir=sites_json)
    assert targets == []


@pytest.mark.asyncio
@respx.mock
async def test_resolve_domain_zone_not_found(client, sites_json):
    respx.get("https://api.cloudflare.com/client/v4/zones", params__contains={"name": "missing.com"}).mock(
        return_value=httpx.Response(200, json={"success": True, "result": [], "result_info": {"page": 1, "per_page": 50, "count": 0, "total_count": 0, "total_pages": 1}})
    )
    from core.errors import APIError
    with pytest.raises(APIError, match="not found"):
        await resolve_targets("missing.com", client, root_dir=sites_json)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_cf_resolve.py -v`
Expected: FAIL

- [ ] **Step 3: Write the implementation**

```python
# skills/cloudflare/_resolve.py
"""Shared target resolution: domain/account/'all' → list of {domain, zone_id}."""

from pathlib import Path
from core.config import ToolkitConfig
from core.logger import get_logger

log = get_logger("cloudflare.resolve")


async def resolve_targets(
    target: str,
    client,  # CloudflareClient — not typed to avoid circular import
    root_dir: Path | None = None,
) -> list[dict]:
    """
    Resolve a target string to a list of {domain, zone_id} dicts.

    target can be:
    - A domain (contains '.'): resolve to single zone
    - An account name (e.g. 'account-3'): look up all active domains for that account
    - 'all': all active domains from sites.json
    """
    config = ToolkitConfig(root_dir=root_dir)

    if target == "all":
        domains = [s["domain"] for s in config.get_active_sites()]
    elif "." in target:
        # Looks like a domain
        zone_id = await client.get_zone_id(target)
        return [{"domain": target, "zone_id": zone_id}]
    else:
        # Assume account name
        sites = config.get_sites_by_account(target)
        domains = [s["domain"] for s in sites]

    if not domains:
        log.warning(f"No domains found for target: {target}")
        return []

    results = []
    errors = []
    for domain in domains:
        try:
            zone_id = await client.get_zone_id(domain)
            results.append({"domain": domain, "zone_id": zone_id})
        except Exception as e:
            log.warning(f"Could not resolve zone for {domain}: {e}")
            errors.append({"domain": domain, "error": str(e)})

    if errors:
        log.warning(f"Failed to resolve {len(errors)}/{len(domains)} domains")

    return results
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_cf_resolve.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add skills/cloudflare/_resolve.py tests/test_skills/test_cf_resolve.py
git commit -m "feat: add shared target resolver (domain/account/all → zone IDs)"
```

---

### Task 6: Monday.com Client

**Files:**
- Create: `skills/monday/__init__.py`
- Create: `skills/monday/client.py`
- Create: `tests/test_skills/test_monday_client.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_skills/test_monday_client.py
import pytest
import httpx
import respx
from skills.monday.client import MondayClient


@pytest.fixture
def client():
    return MondayClient(api_token="monday-test-token")


@pytest.mark.asyncio
@respx.mock
async def test_query_success(client):
    respx.post("https://api.monday.com/v2").mock(
        return_value=httpx.Response(200, json={
            "data": {"boards": [{"items_page": {"items": []}}]}
        })
    )
    result = await client.query("{ boards { items_page { items { name } } } }")
    assert "data" in result


@pytest.mark.asyncio
@respx.mock
async def test_auth_header(client):
    route = respx.post("https://api.monday.com/v2").mock(
        return_value=httpx.Response(200, json={"data": {}})
    )
    await client.query("{ me { name } }")
    assert route.calls[0].request.headers["authorization"] == "monday-test-token"


@pytest.mark.asyncio
@respx.mock
async def test_api_error(client):
    respx.post("https://api.monday.com/v2").mock(
        return_value=httpx.Response(500, json={"errors": ["Internal error"]})
    )
    from core.errors import APIError
    with pytest.raises(APIError, match="monday"):
        await client.query("{ bad }")


@pytest.mark.asyncio
@respx.mock
async def test_network_error(client):
    respx.post("https://api.monday.com/v2").mock(side_effect=httpx.ConnectError("refused"))
    from core.errors import APIError
    with pytest.raises(APIError, match="monday"):
        await client.query("{ me { name } }")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_monday_client.py -v`
Expected: FAIL

- [ ] **Step 3: Write the implementation**

```python
# skills/monday/__init__.py
```

```python
# skills/monday/client.py
import os
import httpx
from core.errors import APIError, ConfigError
from core.logger import get_logger

log = get_logger("monday.client")

MONDAY_API_URL = "https://api.monday.com/v2"


class MondayClient:
    """Monday.com GraphQL API client."""

    def __init__(self, api_token: str):
        self._token = api_token

    async def query(self, query: str, variables: dict | None = None) -> dict:
        headers = {
            "Authorization": self._token,
            "Content-Type": "application/json",
        }
        body = {"query": query}
        if variables:
            body["variables"] = variables

        try:
            async with httpx.AsyncClient(timeout=30) as http:
                resp = await http.post(MONDAY_API_URL, headers=headers, json=body)

            if resp.status_code >= 400:
                raise APIError("monday", resp.status_code, f"API error: {resp.text[:200]}")

            data = resp.json()
            if "errors" in data and data["errors"]:
                msg = data["errors"][0] if isinstance(data["errors"][0], str) else data["errors"][0].get("message", "Unknown")
                raise APIError("monday", None, f"GraphQL error: {msg}")

            return data

        except APIError:
            raise
        except httpx.HTTPError as e:
            raise APIError("monday", None, f"Network error: {e}")


_client_instance: MondayClient | None = None


def get_monday_client() -> MondayClient | None:
    """Get Monday client. Returns None if token not set (graceful degradation)."""
    global _client_instance
    if _client_instance is None:
        token = os.environ.get("MONDAY_API_TOKEN")
        if not token:
            log.warning("MONDAY_API_TOKEN not set — Monday.com integration disabled")
            return None
        _client_instance = MondayClient(api_token=token)
    return _client_instance


def _reset_client():
    global _client_instance
    _client_instance = None
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_monday_client.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add skills/monday/__init__.py skills/monday/client.py tests/test_skills/test_monday_client.py
git commit -m "feat: add Monday.com GraphQL API client"
```

---

### Task 7: Monday Site Status Skill

**Files:**
- Create: `skills/monday/site_status.py`
- Create: `tests/test_skills/test_monday_site_status.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_skills/test_monday_site_status.py
import pytest
import respx
import httpx
from skills.monday.site_status import MondaySiteStatusSkill
from skills.base import SkillStatus


@pytest.fixture
def skill():
    return MondaySiteStatusSkill()


@pytest.mark.asyncio
@respx.mock
async def test_site_active(skill, monkeypatch):
    monkeypatch.setenv("MONDAY_API_TOKEN", "test-token")
    monkeypatch.setenv("MONDAY_BOARD_ID", "123")
    from skills.monday.client import _reset_client
    _reset_client()

    respx.post("https://api.monday.com/v2").mock(
        return_value=httpx.Response(200, json={
            "data": {"boards": [{"items_page": {"items": [
                {"name": "Dr. Jones", "column_values": [
                    {"id": "status", "text": "Working on it"},
                    {"id": "text0", "text": "drjones.com"},
                    {"id": "text1", "text": "Dr. Jones"}
                ]}
            ]}}]}
        })
    )
    result = await skill.run(target="drjones.com")
    assert result.status == SkillStatus.SUCCESS
    assert result.data["status"] == "active"
    assert result.data["domain"] == "drjones.com"
    _reset_client()


@pytest.mark.asyncio
@respx.mock
async def test_site_cancelling(skill, monkeypatch):
    monkeypatch.setenv("MONDAY_API_TOKEN", "test-token")
    monkeypatch.setenv("MONDAY_BOARD_ID", "123")
    from skills.monday.client import _reset_client
    _reset_client()

    respx.post("https://api.monday.com/v2").mock(
        return_value=httpx.Response(200, json={
            "data": {"boards": [{"items_page": {"items": [
                {"name": "Smith Derm", "column_values": [
                    {"id": "status", "text": "Notice to Cancel"},
                    {"id": "text0", "text": "smithderm.com"},
                    {"id": "text1", "text": "Smith Dermatology"}
                ]}
            ]}}]}
        })
    )
    result = await skill.run(target="smithderm.com")
    assert result.status == SkillStatus.SUCCESS
    assert result.data["status"] == "cancelling"
    _reset_client()


@pytest.mark.asyncio
async def test_site_not_found(skill, monkeypatch):
    monkeypatch.setenv("MONDAY_API_TOKEN", "test-token")
    monkeypatch.setenv("MONDAY_BOARD_ID", "123")
    from skills.monday.client import _reset_client
    _reset_client()

    respx.mock(assert_all_mocked=False)
    import respx as rx
    with rx.mock:
        rx.post("https://api.monday.com/v2").mock(
            return_value=httpx.Response(200, json={
                "data": {"boards": [{"items_page": {"items": []}}]}
            })
        )
        result = await skill.run(target="unknown.com")
        assert result.status == SkillStatus.WARNING
        assert result.data["status"] == "not_found"
    _reset_client()


@pytest.mark.asyncio
async def test_monday_unavailable_fallback(skill, monkeypatch):
    monkeypatch.delenv("MONDAY_API_TOKEN", raising=False)
    from skills.monday.client import _reset_client
    _reset_client()

    result = await skill.run(target="drjones.com")
    assert result.status == SkillStatus.WARNING
    assert result.data["status"] == "unknown"
    assert "unavailable" in result.message.lower() or "not set" in result.message.lower()
    _reset_client()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_monday_site_status.py -v`
Expected: FAIL

- [ ] **Step 3: Write the implementation**

```python
# skills/monday/site_status.py
import os
import yaml
from pathlib import Path
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.monday.client import get_monday_client, _reset_client
from core.logger import get_logger

log = get_logger("monday.site_status")

STATUS_MAPPING = {
    "Working on it": "active",
    "Done": "active",
    "Notice to Cancel": "cancelling",
    "Cancelled": "cancelled",
    "Stuck": "issue",
}


class MondaySiteStatusSkill(BaseSkill):
    name = "monday.site_status"
    description = "Get site status from Monday.com (active, cancelling, cancelled)"
    required_inputs = ["target"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]

        client = get_monday_client()
        if client is None:
            return SkillResult(
                status=SkillStatus.WARNING,
                data={"domain": target, "status": "unknown"},
                message="Monday.com API token not set — status unavailable",
            )

        board_id = os.environ.get("MONDAY_BOARD_ID", "0")

        query = """
        query ($boardId: [ID!]) {
          boards(ids: $boardId) {
            items_page(limit: 500) {
              items {
                name
                column_values {
                  id
                  text
                }
              }
            }
          }
        }
        """

        try:
            result = await client.query(query, variables={"boardId": [board_id]})
            items = result.get("data", {}).get("boards", [{}])[0].get("items_page", {}).get("items", [])

            for item in items:
                cols = {c["id"]: c["text"] for c in item.get("column_values", [])}
                domain = cols.get("text0", "")
                if domain.lower() == target.lower():
                    raw_status = cols.get("status", "")
                    mapped_status = STATUS_MAPPING.get(raw_status, "unknown")
                    client_name = cols.get("text1", item.get("name", ""))
                    return SkillResult(
                        status=SkillStatus.SUCCESS,
                        data={
                            "domain": target,
                            "status": mapped_status,
                            "raw_status": raw_status,
                            "client_name": client_name,
                            "board_id": board_id,
                        },
                        message=f"{target}: {mapped_status}",
                    )

            return SkillResult(
                status=SkillStatus.WARNING,
                data={"domain": target, "status": "not_found"},
                message=f"{target} not found in Monday.com board",
            )

        except Exception as e:
            log.error(f"Monday.com query failed: {e}")
            return SkillResult(
                status=SkillStatus.WARNING,
                data={"domain": target, "status": "unknown"},
                message=f"Monday.com unavailable: {e}",
            )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/test_skills/test_monday_site_status.py -v`
Expected: 4 passed (or adjust test for the not_found case — the respx mocking may need adjustment)

- [ ] **Step 5: Run ALL tests**

Run: `cd d:/wp-fleet-toolkit && python -m pytest tests/ -v --tb=short`
Expected: All tests pass (previous 50 + new ~32 = ~82 total)

- [ ] **Step 6: Commit**

```bash
git add skills/monday/site_status.py tests/test_skills/test_monday_site_status.py
git commit -m "feat: add Monday.com site status skill with graceful fallback"
```

---

## Summary — Plan 2A

| Task | Component | Tests | Depends on |
|------|-----------|-------|------------|
| 1 | `APIError` in core/errors.py | 0 (verified by import) | — |
| 2 | cf-config.yml + monday-config.yml | 0 | — |
| 3 | Test fixtures (15 files) + conftest helper | 0 | — |
| 4 | CloudflareClient (singleton, rate-limited, cached) | ~18 | Task 1 |
| 5 | Target resolver (_resolve.py) | ~5 | Task 4 |
| 6 | MondayClient | ~4 | Task 1 |
| 7 | monday.site_status skill | ~5 | Task 6 |

**Total new tests: ~32**
**Running total: ~82 tests**

**After Plan 2A:** The CF client, Monday client, target resolver, fixtures, and configs are all in place. Plan 2B builds the 8 CF domain skills on top of this foundation.

---

## Next: Plan 2B

Plan 2B covers tasks 8-17:
- cloudflare.zone_inventory
- cloudflare.dns_check
- cloudflare.audit_config
- cloudflare.o2o_verify
- cloudflare.check_waf
- cloudflare.purge_cache
- cloudflare.bot_analysis
- cloudflare.security_headers
- cloudflare.wpe_crossref
- SKILL.md documentation

Will be written as a separate plan file after Plan 2A is implemented.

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

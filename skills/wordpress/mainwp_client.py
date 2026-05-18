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
        """Fetch all pages. MainWP v2 uses ?page=N (1-indexed); ignores offset.
        Stops when page returns empty or fewer than per_page results.
        """
        all_results = []
        page = 1
        params = dict(params or {})
        seen_ids: set = set()  # safety net against non-paginating endpoints
        while True:
            params["per_page"] = str(per_page)
            params["page"] = str(page)
            raw = await self.get(endpoint, params=params)
            if isinstance(raw, list):
                data = raw
            elif isinstance(raw, dict):
                data = raw.get("data", [])
            else:
                data = []
            if not data:
                break
            # Detect endpoint that ignores pagination (returns same rows).
            first_id = data[0].get("id") if isinstance(data[0], dict) else None
            if page > 1 and first_id is not None and first_id in seen_ids:
                break
            if first_id is not None:
                seen_ids.add(first_id)
            all_results.extend(data)
            if len(data) < per_page:
                break
            page += 1
            if page > 100:  # hard safety cap
                break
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
                raise _RetryableAPIError(f"network error: {e}")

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

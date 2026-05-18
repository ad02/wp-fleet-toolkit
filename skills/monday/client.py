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

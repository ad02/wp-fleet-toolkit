"""Tests for the async HTTP fetcher. Session patched at the curl_cffi layer."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from curl_cffi.requests.errors import RequestsError

from core.divi_gform.fetcher import Fetcher


def _resp(status: int, text: str = "") -> MagicMock:
    r = MagicMock()
    r.status_code = status
    r.text = text
    return r


async def _patched_fetcher(monkeypatch, side_effect, **kwargs) -> Fetcher:
    """Build a Fetcher whose session.get returns/raises per `side_effect`."""
    fetcher = Fetcher(**kwargs)
    await fetcher.__aenter__()
    fetcher._session.get = AsyncMock(side_effect=side_effect)  # type: ignore[attr-defined]
    return fetcher


@pytest.mark.asyncio
async def test_fetch_returns_body_on_200(monkeypatch):
    fetcher = await _patched_fetcher(monkeypatch, side_effect=[_resp(200, "hello")])
    try:
        result = await fetcher.get("https://example.com/")
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.ok is True
    assert result.status == 200
    assert result.text == "hello"
    assert result.error == ""


@pytest.mark.asyncio
async def test_fetch_reports_error_on_4xx(monkeypatch):
    fetcher = await _patched_fetcher(monkeypatch, side_effect=[_resp(403)])
    try:
        result = await fetcher.get("https://example.com/")
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.ok is False
    assert result.status == 403
    assert "403" in result.error


@pytest.mark.asyncio
async def test_fetch_retries_on_5xx_then_succeeds(monkeypatch):
    fetcher = await _patched_fetcher(
        monkeypatch,
        side_effect=[_resp(502), _resp(503), _resp(200, "ok")],
        max_attempts=3,
        backoff_base=0.0,
    )
    try:
        result = await fetcher.get("https://example.com/")
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.ok is True
    assert result.status == 200
    assert result.text == "ok"


@pytest.mark.asyncio
async def test_fetch_reports_error_after_max_retries(monkeypatch):
    fetcher = await _patched_fetcher(
        monkeypatch,
        side_effect=[_resp(502), _resp(502)],
        max_attempts=2,
        backoff_base=0.0,
    )
    try:
        result = await fetcher.get("https://example.com/")
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.ok is False
    assert result.status == 502


@pytest.mark.asyncio
async def test_fetch_sends_expected_user_agent(monkeypatch):
    """Fetcher constructs the session with our scanner UA."""
    from core.divi_gform.fetcher import USER_AGENT
    async with Fetcher() as fetcher:
        headers = fetcher._session.headers  # type: ignore[attr-defined]
        # Handle both dict-like and Headers-like accessors
        ua = headers.get("User-Agent") if hasattr(headers, "get") else dict(headers).get("User-Agent")
    assert USER_AGENT in ua
    assert "Fleet-Ops-Scanner" in ua


@pytest.mark.asyncio
async def test_fetch_retries_on_network_error_then_succeeds(monkeypatch):
    fetcher = await _patched_fetcher(
        monkeypatch,
        side_effect=[RequestsError("boom"), _resp(200, "recovered")],
        max_attempts=3,
        backoff_base=0.0,
    )
    try:
        result = await fetcher.get("https://example.com/")
    finally:
        await fetcher.__aexit__(None, None, None)
    assert result.ok is True
    assert result.status == 200
    assert result.text == "recovered"

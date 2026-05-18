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

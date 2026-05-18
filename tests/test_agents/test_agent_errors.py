# tests/test_agents/test_agent_errors.py
import pytest
import json
import respx
import httpx
from agents.base import AgentLoop
from agents.factory import create_agent
from core.registry import SkillRegistry
from core.errors import AgentError
from skills.example.echo import EchoSkill


@pytest.fixture
def registry():
    reg = SkillRegistry()
    reg.register(EchoSkill())
    return reg


# --- Invalid JSON from LLM ---

@pytest.mark.asyncio
@respx.mock
async def test_invalid_json_from_llm(registry):
    """Agent should handle malformed JSON from Claude gracefully."""
    respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(200, json={
            "content": [{"type": "text", "text": "This is not JSON at all"}],
            "usage": {}
        })
    )
    agent = AgentLoop(name="test", registry=registry, available_skills=["example.echo"])
    with pytest.raises(json.JSONDecodeError):
        await agent.run("do something")


# --- LLM picks non-existent skill ---

@pytest.mark.asyncio
@respx.mock
async def test_llm_picks_bad_skill(registry):
    """Agent should handle when LLM references a skill that doesn't exist."""
    plan = json.dumps({
        "plan": ["use nonexistent skill"],
        "first_action": {"skill": "nonexistent.skill", "inputs": {}, "reasoning": "test"}
    })
    respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(200, json={
            "content": [{"type": "text", "text": plan}],
            "usage": {}
        })
    )
    agent = AgentLoop(name="test", registry=registry, available_skills=["example.echo"])
    # Should raise SkillNotFoundError (or handle gracefully)
    from core.errors import SkillNotFoundError
    with pytest.raises(SkillNotFoundError):
        await agent.run("use bad skill")


# --- Max iterations cap ---

@pytest.mark.asyncio
@respx.mock
async def test_max_iterations_cap(registry):
    """Agent should stop after max_iterations even if LLM never says done."""
    plan = json.dumps({
        "plan": ["echo forever"],
        "first_action": {"skill": "example.echo", "inputs": {"msg": "1"}, "reasoning": "loop"}
    })
    # LLM always returns another action, never "done"
    never_done = json.dumps({
        "next_action": {"skill": "example.echo", "inputs": {"msg": "again"}, "reasoning": "loop"},
        "observations": "still going"
    })
    responses = [
        httpx.Response(200, json={"content": [{"type": "text", "text": plan}], "usage": {}}),
    ]
    # Add enough "never done" responses for max_iterations
    for _ in range(5):
        responses.append(
            httpx.Response(200, json={"content": [{"type": "text", "text": never_done}], "usage": {}})
        )
    respx.post("https://api.anthropic.com/v1/messages").mock(side_effect=responses)

    agent = AgentLoop(name="test", registry=registry, available_skills=["example.echo"], max_iterations=3)
    result = await agent.run("echo forever")
    # Should stop at 3 iterations
    assert result["status"] == "complete"
    assert len(result["execution_log"]) == 3


# --- Factory with full registry ---

def test_devops_agent_has_cf_skills():
    """DevOps agent should include Cloudflare skills when fully discovered."""
    reg = SkillRegistry()
    reg.discover()
    agent = create_agent("devops", reg)
    skill_names = agent.available_skills
    # Should have CF skills
    assert any("cloudflare" in s for s in skill_names)
    # Should have WPE skills
    assert any("wpengine" in s for s in skill_names)

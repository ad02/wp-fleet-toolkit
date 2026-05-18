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
    plan_response = json.dumps({
        "plan": ["echo a message"],
        "first_action": {
            "skill": "example.echo",
            "inputs": {"message": "hello"},
            "reasoning": "testing"
        }
    })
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

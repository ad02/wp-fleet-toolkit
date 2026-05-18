import pytest
from agents.dispatcher import Dispatcher


def test_classify_devops():
    d = Dispatcher()
    assert d._classify("check account-3 health") == "devops"
    assert d._classify("CPU is high on drjones.com") == "devops"
    assert d._classify("purge cache for site") == "devops"


def test_classify_qa():
    d = Dispatcher()
    assert d._classify("full QA check on drjones.com") == "qa_auditor"
    assert d._classify("check broken links") == "qa_auditor"
    assert d._classify("test forms on site") == "qa_auditor"


def test_classify_qa_migration():
    d = Dispatcher()
    assert d._classify("validate migration for drjones.com") == "qa_migration"
    assert d._classify("capture baseline for site") == "qa_migration"
    assert d._classify("rescan after migration") == "qa_migration"


def test_classify_skill_builder():
    d = Dispatcher()
    assert d._classify("build me a skill that checks SSL") == "skill_builder"
    assert d._classify("create a new skill for DNS") == "skill_builder"


def test_classify_seo():
    d = Dispatcher()
    assert d._classify("SEO audit of drjones.com") == "seo_auditor"
    assert d._classify("check meta tags") == "seo_auditor"


def test_classify_site_doctor():
    d = Dispatcher()
    assert d._classify("site is broken") == "site_doctor"
    assert d._classify("investigate 500 error") == "site_doctor"


def test_classify_reporter():
    d = Dispatcher()
    assert d._classify("generate monthly report") == "reporter"
    assert d._classify("create summary for client") == "reporter"


def test_classify_fallback():
    d = Dispatcher()
    assert d._classify("xyzzy foobar nonsense") == "site_doctor"


@pytest.mark.asyncio
@pytest.mark.respx(base_url="https://api.anthropic.com")
async def test_dispatch_executes_agent(respx_mock):
    """dispatch() should create an agent and run it."""
    import json
    import httpx
    from core.registry import SkillRegistry
    from skills.example.echo import EchoSkill

    reg = SkillRegistry()
    reg.register(EchoSkill())

    # Mock Claude API to return a plan that uses echo, then done
    plan_response = json.dumps({
        "plan": ["echo test"],
        "first_action": {"skill": "example.echo", "inputs": {"message": "hello"}, "reasoning": "test"}
    })
    done_response = json.dumps({
        "next_action": {"done": True},
        "summary": "Echoed successfully",
        "findings": ["test works"],
        "recommendations": []
    })
    respx_mock.post("/v1/messages").mock(
        side_effect=[
            httpx.Response(200, json={"content": [{"type": "text", "text": plan_response}], "usage": {}}),
            httpx.Response(200, json={"content": [{"type": "text", "text": done_response}], "usage": {}}),
        ]
    )

    d = Dispatcher(registry=reg)
    result = await d.dispatch("build me a skill that tests echo")
    assert result["status"] == "complete"
    assert result["summary"] == "Echoed successfully"


def test_dispatch_without_registry():
    """Dispatcher() without registry should still support route()."""
    d = Dispatcher()
    route = d.route("check site health")
    assert route["agent"] == "devops"


@pytest.mark.asyncio
async def test_dispatch_unknown_agent_fallback():
    """Unknown tasks should fall back to site_doctor."""
    from core.registry import SkillRegistry
    from skills.example.echo import EchoSkill
    reg = SkillRegistry()
    reg.register(EchoSkill())
    d = Dispatcher(registry=reg)
    # This will try to create site_doctor but it has no skills in this registry
    # It should still work (agent with 0 available skills)
    route = d.route("xyzzy nonsense")
    assert route["agent"] == "site_doctor"

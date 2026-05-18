# tests/test_agents/test_factory.py
import pytest
from agents.factory import create_agent, list_agents, AGENT_CONFIGS
from core.registry import SkillRegistry
from core.errors import AgentError
from skills.example.echo import EchoSkill


@pytest.fixture
def registry():
    """Registry with just echo skill for basic tests."""
    reg = SkillRegistry()
    reg.register(EchoSkill())
    return reg


@pytest.fixture
def full_registry():
    """Registry with all skills discovered."""
    reg = SkillRegistry()
    reg.discover()
    return reg


def test_create_devops_agent(full_registry):
    agent = create_agent("devops", full_registry)
    assert agent.name == "devops"
    assert len(agent.available_skills) > 0
    assert "DevOps" in agent.system_prompt


def test_create_qa_auditor(full_registry):
    agent = create_agent("qa_auditor", full_registry)
    assert agent.name == "qa_auditor"
    assert "QA" in agent.system_prompt


def test_create_skill_builder(registry):
    agent = create_agent("skill_builder", registry)
    assert agent.name == "skill_builder"
    assert "example.echo" in agent.available_skills


def test_unknown_agent_raises(registry):
    with pytest.raises(AgentError, match="Unknown agent"):
        create_agent("nonexistent", registry)


def test_missing_skills_filtered(registry):
    """Agent with skills not in registry should still create, just with fewer skills."""
    agent = create_agent("devops", registry)
    # DevOps config has 19 skills, but registry only has echo
    # All CF/WPE skills should be filtered out
    assert len(agent.available_skills) == 0  # none of devops skills are in basic registry


def test_list_agents():
    agents = list_agents()
    assert len(agents) == len(AGENT_CONFIGS)
    names = [a["name"] for a in agents]
    assert "devops" in names
    assert "qa_auditor" in names
    assert "skill_builder" in names
    assert "site_doctor" in names


def test_all_agent_configs_valid():
    """Every agent config has required fields."""
    for name, config in AGENT_CONFIGS.items():
        assert "skills" in config, f"{name} missing skills"
        assert "system_prompt" in config, f"{name} missing system_prompt"
        assert isinstance(config["skills"], list), f"{name} skills not a list"
        assert len(config["system_prompt"]) > 50, f"{name} system_prompt too short"

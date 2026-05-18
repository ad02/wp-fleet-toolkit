import pytest
from core.registry import SkillRegistry
from skills.base import BaseSkill, SkillResult, SkillStatus


class FakeSkillA(BaseSkill):
    name = "fake.alpha"
    description = "Fake skill A"

    async def run(self, **kwargs) -> SkillResult:
        return SkillResult(status=SkillStatus.SUCCESS)


class FakeSkillB(BaseSkill):
    name = "fake.beta"
    description = "Fake skill B"

    async def run(self, **kwargs) -> SkillResult:
        return SkillResult(status=SkillStatus.SUCCESS)


@pytest.fixture
def registry():
    return SkillRegistry()


def test_register_and_get(registry):
    skill = FakeSkillA()
    registry.register(skill)
    assert registry.get("fake.alpha") is skill


def test_get_not_found(registry):
    from core.errors import SkillNotFoundError
    with pytest.raises(SkillNotFoundError):
        registry.get("nonexistent")


def test_register_with_namespace(registry):
    skill = FakeSkillA()
    registry.register(skill, namespace="project:myproject")
    assert registry.get("project:myproject.fake.alpha") is skill


def test_list_all(registry):
    registry.register(FakeSkillA())
    registry.register(FakeSkillB())
    skills = registry.list_skills()
    assert len(skills) == 2
    names = [s["name"] for s in skills]
    assert "fake.alpha" in names
    assert "fake.beta" in names


def test_list_by_domain(registry):
    registry.register(FakeSkillA())
    registry.register(FakeSkillB())
    skills = registry.list_skills(domain="fake")
    assert len(skills) == 2


def test_list_by_project(registry):
    skill = FakeSkillA()
    registry.register(skill, namespace="project:myproj")
    skills = registry.list_skills(project="myproj")
    assert len(skills) == 1


def test_discover_loads_example_skills():
    """Integration test: discover from the real skills/ directory."""
    from pathlib import Path
    registry = SkillRegistry()
    skills_dir = Path("d:/wp-fleet-toolkit/skills")
    if skills_dir.exists():
        registry.discover(skills_dir=skills_dir)
        all_skills = registry.list_skills()
        names = [s["name"] for s in all_skills]
        assert "example.ping" in names
        assert "example.echo" in names

import pytest
from agents.pipeline import Pipeline, PipelineStep


@pytest.fixture
def steps():
    return [
        PipelineStep(agent="qa_migration", task="capture baseline for {domain}"),
        PipelineStep(agent="qa_auditor", task="full QA check on {domain}"),
        PipelineStep(agent="reporter", task="generate migration report for {domain}"),
    ]


def test_pipeline_creation(steps):
    pipe = Pipeline(name="migration-validate", steps=steps)
    assert pipe.name == "migration-validate"
    assert len(pipe.steps) == 3


def test_pipeline_step_interpolation():
    step = PipelineStep(agent="devops", task="check health of {domain}")
    resolved = step.resolve(domain="drjones.com")
    assert resolved == "check health of drjones.com"


def test_pipeline_step_with_stop_on_failure():
    step = PipelineStep(agent="qa_auditor", task="QA check {domain}", stop_on_failure=True)
    assert step.stop_on_failure is True


def test_pipeline_resolve_all_steps(steps):
    pipe = Pipeline(name="test", steps=steps)
    resolved = pipe.resolve_steps(domain="drjones.com")
    assert resolved[0] == "capture baseline for drjones.com"
    assert resolved[1] == "full QA check on drjones.com"
    assert resolved[2] == "generate migration report for drjones.com"


def test_pipeline_dry_run(steps):
    pipe = Pipeline(name="test", steps=steps)
    plan = pipe.dry_run(domain="drjones.com")
    assert len(plan) == 3
    assert plan[0]["agent"] == "qa_migration"
    assert plan[0]["task"] == "capture baseline for drjones.com"
    assert plan[1]["agent"] == "qa_auditor"
    assert plan[2]["agent"] == "reporter"

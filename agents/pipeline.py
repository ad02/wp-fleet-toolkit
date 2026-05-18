from dataclasses import dataclass, field
from core.logger import get_logger
from core.errors import PipelineError

log = get_logger("pipeline")


@dataclass
class PipelineStep:
    agent: str
    task: str
    stop_on_failure: bool = True

    def resolve(self, **kwargs) -> str:
        return self.task.format(**kwargs)


@dataclass
class PipelineResult:
    name: str
    status: str
    steps_completed: int
    steps_total: int
    results: list[dict] = field(default_factory=list)
    failed_step: int | None = None
    error: str | None = None


class Pipeline:
    def __init__(self, name: str, steps: list[PipelineStep]):
        self.name = name
        self.steps = steps

    def resolve_steps(self, **kwargs) -> list[str]:
        return [step.resolve(**kwargs) for step in self.steps]

    def dry_run(self, **kwargs) -> list[dict]:
        return [
            {"step": i + 1, "agent": step.agent, "task": step.resolve(**kwargs)}
            for i, step in enumerate(self.steps)
        ]

    async def execute(self, run_agent_fn, **kwargs) -> PipelineResult:
        results = []
        for i, step in enumerate(self.steps):
            task = step.resolve(**kwargs)
            log.info(f"Pipeline '{self.name}' step {i + 1}/{len(self.steps)}: {step.agent} -> {task}")

            prev_result = results[-1] if results else None
            context = {"pipeline": self.name, "step": i + 1, "previous_result": prev_result}

            try:
                result = await run_agent_fn(step.agent, task, context)
                results.append(result)

                if result.get("status") == "needs_input":
                    return PipelineResult(
                        name=self.name, status="paused",
                        steps_completed=i, steps_total=len(self.steps), results=results,
                    )

                if result.get("status") != "complete" and step.stop_on_failure:
                    return PipelineResult(
                        name=self.name, status="failed",
                        steps_completed=i, steps_total=len(self.steps),
                        results=results, failed_step=i + 1,
                        error=f"Step {i + 1} ({step.agent}) did not complete",
                    )

            except Exception as e:
                return PipelineResult(
                    name=self.name, status="failed",
                    steps_completed=i, steps_total=len(self.steps),
                    results=results, failed_step=i + 1, error=str(e),
                )

        return PipelineResult(
            name=self.name, status="complete",
            steps_completed=len(self.steps), steps_total=len(self.steps), results=results,
        )


PIPELINES: dict[str, Pipeline] = {
    "migration-validate": Pipeline(
        name="migration-validate",
        steps=[
            PipelineStep(agent="qa_migration", task="capture baseline for {domain}"),
            PipelineStep(agent="qa_migration", task="validate migration for {domain}"),
            PipelineStep(agent="qa_auditor", task="full QA check on {domain}"),
            PipelineStep(agent="reporter", task="generate migration report for {domain}"),
        ],
    ),
    "deploy-and-verify": Pipeline(
        name="deploy-and-verify",
        steps=[
            PipelineStep(agent="devops", task="check health of {domain} before deploy"),
            PipelineStep(agent="qa_auditor", task="full QA check on {domain}"),
            PipelineStep(agent="devops", task="verify health of {domain} after deploy"),
        ],
    ),
    "full-site-audit": Pipeline(
        name="full-site-audit",
        steps=[
            PipelineStep(agent="devops", task="check infrastructure health for {domain}"),
            PipelineStep(agent="qa_auditor", task="full QA check on {domain}", stop_on_failure=False),
            PipelineStep(agent="seo_auditor", task="full SEO audit of {domain}", stop_on_failure=False),
            PipelineStep(agent="reporter", task="generate comprehensive audit report for {domain}"),
        ],
    ),
}

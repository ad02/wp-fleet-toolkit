from pathlib import Path

from core.logger import get_logger

log = get_logger("dispatcher")

ROUTING_RULES: list[tuple[str, list[str]]] = [
    ("skill_builder", ["build me a skill", "create a skill", "create a new skill", "new skill", "build skill"]),
    ("qa_migration", ["migration", "baseline", "validate migration", "pre-migration", "post-migration", "rescan"]),
    ("qa_auditor", ["qa", "broken link", "form test", "forms", "visual regression", "layout check", "responsive", "console error", "accessibility", "navigation test"]),
    ("devops", ["health", "cpu", "cache", "waf", "bot", "dns", "cloudflare", "wpengine", "wpe", "o2o", "plugin drift", "plugin audit", "backup", "purge"]),
    ("seo_auditor", ["seo", "meta tag", "schema", "sitemap", "pagespeed", "page speed", "redirect audit", "canonical"]),
    ("reporter", ["report", "summary", "monthly", "executive", "comparison"]),
    ("investigator", ["research", "changelog", "best practice", "look up", "investigate changelog"]),
    ("site_doctor", ["broken", "error", "down", "investigate", "fix", "diagnose", "troubleshoot", "500", "403", "404"]),
]


class Dispatcher:
    def __init__(self, registry=None):
        self.registry = registry

    def _classify(self, task: str) -> str:
        task_lower = task.lower()
        for agent_name, keywords in ROUTING_RULES:
            for keyword in keywords:
                if keyword in task_lower:
                    return agent_name
        return "site_doctor"

    def route(self, task: str, project: str | None = None) -> dict:
        agent_name = self._classify(task)
        log.info(f"Routing '{task[:60]}...' -> {agent_name}" + (f" (project: {project})" if project else ""))
        return {"agent": agent_name, "task": task, "project": project}

    async def dispatch(self, task: str, project: str = None) -> dict:
        """Classify task, create agent, load project context, and run."""
        from agents.factory import create_agent

        if self.registry is None:
            raise RuntimeError("Dispatcher requires a registry to dispatch tasks. Instantiate with Dispatcher(registry).")

        agent_name = self._classify(task)
        log.info(f"Dispatching '{task[:60]}...' -> {agent_name}" + (f" (project: {project})" if project else ""))

        agent = create_agent(agent_name, self.registry)

        project_context = None
        if project:
            project_md = Path(f"projects/{project}/PROJECT.md")
            if project_md.exists():
                project_context = project_md.read_text(encoding="utf-8")
                log.info(f"Loaded project context from {project_md}")
            else:
                log.warning(f"Project context file not found: {project_md}")

        result = await agent.run(task, project_context=project_context)
        return result

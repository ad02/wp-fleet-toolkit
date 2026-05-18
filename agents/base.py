import json
from core.llm import call_claude
from core.registry import SkillRegistry
from core.logger import get_logger


class AgentLoop:
    """Base agent loop: plan > act > observe > decide."""

    def __init__(
        self,
        name: str,
        registry: SkillRegistry,
        available_skills: list[str],
        system_prompt: str = "",
        max_iterations: int = 10,
    ):
        self.name = name
        self.registry = registry
        self.available_skills = available_skills
        self.system_prompt = system_prompt
        self.max_iterations = max_iterations
        self.log = get_logger(f"agent.{name}")
        self.history: list[dict] = []
        self.execution_log: list[dict] = []

    async def run(self, task: str, context: dict | None = None, project_context: str = "") -> dict:
        skill_descriptions = []
        for skill_name in self.available_skills:
            skill = self.registry.get(skill_name)
            skill_descriptions.append(skill.describe())

        planning_prompt = f"""You are the {self.name} agent.

Available skills:
{json.dumps(skill_descriptions, indent=2)}

{f"Project context:{chr(10)}{project_context}" if project_context else ""}

Task: {task}
{f"Additional context: {json.dumps(context)}" if context else ""}

Respond with JSON:
{{
    "plan": ["step 1", "step 2", ...],
    "first_action": {{
        "skill": "skill.name",
        "inputs": {{"key": "value"}},
        "reasoning": "why this skill first"
    }}
}}

If the task is unclear:
{{
    "clarification_needed": "what you need to know"
}}"""

        self.history = [{"role": "user", "content": planning_prompt}]
        plan_text = await call_claude(
            system=self.system_prompt,
            messages=self.history,
            response_format="json",
        )
        self.history.append({"role": "assistant", "content": plan_text})
        plan = json.loads(plan_text)

        if "clarification_needed" in plan:
            return {"status": "needs_input", "question": plan["clarification_needed"]}

        self.log.info(f"Plan: {plan.get('plan', [])}")

        for i in range(self.max_iterations):
            action = plan.get("first_action") if i == 0 else plan.get("next_action")
            if not action or action.get("done"):
                break

            skill_name = action["skill"]
            inputs = action.get("inputs", {})
            self.log.info(f"Step {i + 1}: {skill_name} with {inputs}")

            skill = self.registry.get(skill_name)
            result = await skill.run(**inputs)

            self.execution_log.append({
                "step": i + 1,
                "skill": skill_name,
                "inputs": inputs,
                "result_status": result.status.value,
                "result_message": result.message,
            })

            observe_prompt = f"""Skill `{skill_name}` completed.
Result: status={result.status.value}, data={json.dumps(result.data) if result.data else 'None'}, message={result.message}, errors={result.errors}, suggestions={result.suggestions}
Steps completed: {i + 1}

Respond with JSON - either next action or done:
{{"next_action": {{"skill": "name", "inputs": {{}}, "reasoning": "why"}}, "observations": "..."}}
OR
{{"next_action": {{"done": true}}, "summary": "...", "findings": [...], "recommendations": [...]}}"""

            self.history.append({"role": "user", "content": observe_prompt})
            response_text = await call_claude(
                system=self.system_prompt,
                messages=self.history,
                response_format="json",
            )
            self.history.append({"role": "assistant", "content": response_text})
            plan = json.loads(response_text)

        return {
            "status": "complete",
            "summary": plan.get("summary", ""),
            "findings": plan.get("findings", []),
            "recommendations": plan.get("recommendations", []),
            "execution_log": self.execution_log,
        }

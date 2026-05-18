# Phase 4: Domain Agents — Design Spec

> **Date:** 2026-03-30
> **Status:** Approved
> **Depends on:** Phase 1 (agent loop, dispatcher, pipeline), Phase 2 (CF skills), Phase 3 (WPE skills)
> **Purpose:** Wire up domain agents that orchestrate the 21 existing skills via Claude API reasoning, upgrade dispatcher and CLI to execute agents, enable pipeline execution.

---

## 1. Overview

Agents are **configuration, not code**. Each agent is a system prompt + skill list configured on top of the existing `AgentLoop`. The factory creates agents by name. The dispatcher routes natural language tasks to the right agent and executes them. Pipelines chain agents sequentially.

**Key insight:** The reasoning comes from Claude API. The skills do the work. Agents are the glue — they tell Claude what tools are available and what domain expertise to apply.

---

## 2. Agent Factory (agents/factory.py)

Single file that maps agent names to configurations and creates `AgentLoop` instances.

```python
AGENT_CONFIGS = {
    "devops": {
        "skills": [...],
        "system_prompt": "...",
        "max_iterations": 10,
    },
    ...
}

def create_agent(name, registry) -> AgentLoop
```

**Why a factory, not separate files:** Each agent is ~5 lines of config (skill list + prompt). Putting 8 agents in 8 files creates unnecessary navigation. One file with all configs is easier to maintain and compare.

---

## 3. Agent Configurations

### 3.1 DevOps Agent (Priority 1)

**Skills:**
- `cloudflare.zone_inventory`, `cloudflare.audit_config`, `cloudflare.o2o_verify`, `cloudflare.check_waf`, `cloudflare.purge_cache`, `cloudflare.bot_analysis`, `cloudflare.dns_check`, `cloudflare.security_headers`, `cloudflare.wpe_crossref`
- `wpengine.install_info`, `wpengine.site_health`, `wpengine.cpu_monitor`, `wpengine.backup`, `wpengine.cache_manage`, `wpengine.plugin_audit`, `wpengine.environment`
- `wordpress.php_check`, `wordpress.security_scan`
- `monday.site_status`

**System prompt focus:**
- You manage 200+ WordPress sites across multiple WP Engine accounts behind Cloudflare O2O
- Check Monday.com site status before bulk operations — skip cancelled sites
- Self-healing chains: CPU spike → bot analysis → block IPs → purge cache → verify
- WAF blocking forms → check rules → compare known-good → apply exception → verify
- Always verify after making changes
- Report findings with severity (critical/high/medium/low)

### 3.2 QA Auditor Agent (Priority 2)

**Skills:**
- `cloudflare.dns_check`, `cloudflare.o2o_verify`
- `wpengine.site_health`, `wpengine.plugin_audit`
- `wordpress.php_check`, `wordpress.security_scan`
- `monday.site_status`

**System prompt focus:**
- Full-site quality validation
- Run checks systematically: infrastructure first, then WordPress layer
- Classify findings by severity
- For fleet scans: run critical checks only (health + php errors) across all sites
- For deep audits: run everything on a single site

### 3.3 QA Migration Agent (Priority 3)

**Skills:**
- `cloudflare.dns_check`, `cloudflare.audit_config`, `cloudflare.o2o_verify`
- `wpengine.site_health`, `wpengine.backup`
- `wordpress.php_check`
- `monday.site_status`

**System prompt focus:**
- Migration validation specialist (RankMath→SEOPress, DNS moves, hosting changes)
- Always create backup before validation
- Compare pre/post state systematically
- Track what changed vs what shouldn't have changed
- Iterative: after fixes, re-run only failed checks

### 3.4 Skill Builder Agent (Priority 4)

**Skills:**
- `example.echo` (for testing the skill interface)

**System prompt focus:**
- You create new skills for the wp-fleet-toolkit system
- Research builds-reference/ for existing patterns
- Generate skill class extending BaseSkill, returning SkillResult
- Generate pytest tests with respx mocks
- Follow conventions: async, type hints, structured logging
- Present design spec for approval before writing code
- This agent plans and designs skills — actual code generation happens in Claude Code interactive mode

**Note:** The Skill Builder in CLI mode is a planner/designer. In Claude Code interactive mode, it becomes a full code generator. This phase implements the planner version.

### 3.5 Site Doctor Agent

**Skills:** All 21 skills.

**System prompt focus:**
- Takes any problem description, investigates systematically
- Start broad (site_health, php_check), narrow based on findings
- Try the most likely cause first
- If you can fix it (cache purge, etc.), do it and verify
- If you can't fix it, report findings with actionable recommendations

### 3.6 Reporter Agent

**Skills:**
- `cloudflare.audit_config`, `cloudflare.bot_analysis`, `cloudflare.zone_inventory`
- `wpengine.install_info`, `wpengine.site_health`, `wpengine.cpu_monitor`
- `wpengine.plugin_audit`
- `monday.site_status`

**System prompt focus:**
- Generate structured reports from skill data
- Format findings as executive summaries
- Include metrics, trends, action items
- Group by severity and category

### 3.7 Investigator Agent

**Skills:** All 21 skills.

**System prompt focus:**
- Research and comparison specialist
- Compare configurations across sites
- Document findings thoroughly
- Look for patterns across the fleet

### 3.8 SEO Auditor Agent

**Skills:**
- `cloudflare.dns_check`
- `wpengine.site_health`
- `monday.site_status`

**System prompt focus:**
- SEO analysis and recommendations
- Will gain more skills in Phase 5 (SEO skills)
- For now: basic checks using available infrastructure skills

---

## 4. Dispatcher Upgrade (agents/dispatcher.py)

Current dispatcher only routes. Upgrade to:
1. Accept a `SkillRegistry` in constructor
2. New `dispatch()` method that creates agent via factory and executes
3. Load project context from `projects/{name}/PROJECT.md` when `--project` passed
4. Return agent result dict
5. Keep `_classify()` and `route()` for backward compatibility

---

## 5. CLI Upgrades (cli/main.py)

### `nkp ask` — Execute agents

```
nkp ask "check drjones.com health"
→ Dispatcher classifies → "devops"
→ Factory creates DevOps agent with 19 skills
→ AgentLoop runs: plan → act → observe → decide
→ Print result with findings + recommendations
```

### `nkp pipeline` — Execute pipelines

```
nkp pipeline migration-validate --domain drjones.com
→ Pipeline resolves steps
→ For each step: create agent → execute → pass result to next step
→ Print pipeline result
```

### `nkp ask` with `--project`

```
nkp ask "validate migration" --project rankmath-seopress-migration
→ Loads projects/rankmath-seopress-migration/PROJECT.md
→ Injects as project_context into agent
→ Agent uses project context to scope decisions
```

---

## 6. QA Strategy

| Risk | Test |
|------|------|
| **LLM returns invalid JSON** | Mock malformed response, verify agent returns error gracefully (not crash) |
| **LLM picks non-existent skill** | Mock response with bad skill name, verify SkillNotFoundError caught and agent reports error |
| **Agent hits max iterations** | Mock LLM that never says "done", verify cap at max_iterations |
| **Dispatcher routes wrong agent** | Already tested (8 tests). Add dispatch execution tests |
| **Pipeline step fails mid-chain** | Mock agent failure at step 2 of 4, verify pipeline stops + reports |
| **Pipeline with real agent execution** | Mock LLM responses for 2-step pipeline, verify both agents run |
| **System prompt too large** | Verify 21-skill agent prompt is under token limit |
| **Factory unknown agent name** | Request "nonexistent" agent, verify clear error |
| **Project context loading** | Mock PROJECT.md, verify it's injected into agent |
| **Agent result formatting** | Verify CLI prints findings and recommendations correctly |
| **Concurrent pipeline** | Not needed (pipelines are sequential by design) |

### Test Breakdown

| Component | Tests |
|-----------|-------|
| `agents/factory.py` | ~6 (create each priority agent, unknown name, skill list validation) |
| `agents/dispatcher.py` (upgrade) | ~5 (dispatch executes, project context, routing + execution, error handling) |
| `cli/main.py` (ask upgrade) | ~3 (ask executes, ask with --project, ask error handling) |
| `cli/main.py` (pipeline upgrade) | ~3 (pipeline executes, pipeline step failure, pipeline with --domain) |
| Agent config validation | ~4 (each priority agent has valid skills, system prompt non-empty) |
| Error handling | ~4 (invalid JSON from LLM, bad skill name, max iterations, factory error) |

**Total: ~25 new tests**
**Running total: ~234 tests**

---

## 7. File Structure

```
agents/
├── __init__.py          # EXISTS
├── base.py              # EXISTS (AgentLoop)
├── factory.py           # CREATE: agent configs + create_agent()
├── dispatcher.py        # MODIFY: add dispatch() method, accept registry
├── pipeline.py          # EXISTS (Pipeline, PIPELINES)
cli/
├── main.py              # MODIFY: wire ask + pipeline to real execution
tests/
├── test_agents/
│   ├── test_factory.py      # CREATE
│   ├── test_dispatcher.py   # EXISTS — add dispatch execution tests
│   ├── test_pipeline.py     # EXISTS — add execution tests
│   └── test_base_agent.py   # EXISTS
├── test_integration.py      # MODIFY: update ask + pipeline tests
```

---

## 8. Build Order

1. `agents/factory.py` + tests — agent configs and factory function
2. `agents/dispatcher.py` upgrade + tests — dispatch() method with real execution
3. `cli/main.py` upgrade — wire ask + pipeline to dispatcher/factory
4. Integration tests — end-to-end with mocked LLM
5. Error handling tests — invalid JSON, bad skills, max iterations

**Milestone:** `nkp ask "check drjones.com health"` routes to DevOps agent, which plans and executes skills via Claude API.
**Milestone:** `nkp pipeline migration-validate --domain drjones.com` executes 4 agents sequentially.

---

## 9. Dependencies

No new dependencies. Uses existing: httpx, tenacity, typer, rich, Claude API via core/llm.py.

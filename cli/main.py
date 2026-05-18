import typer
import asyncio
import json
from pathlib import Path
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

# Load .env at CLI startup
load_dotenv()

app = typer.Typer(name="fleet", help="Fleet Ops Agent System — AI-powered operations toolkit")
project_app = typer.Typer(help="Project management")
app.add_typer(project_app, name="project")
console = Console()


def _get_registry():
    from core.registry import SkillRegistry
    reg = SkillRegistry()
    reg.discover()
    return reg


@app.command()
def run(
    skill_name: str = typer.Argument(help="Skill to run (e.g. example.ping)"),
    target: str = typer.Option(None, "--target", "-t", help="Target domain or account"),
    output: str = typer.Option("console", "--output", "-o", help="Output format: console, json"),
):
    """Run a skill directly."""
    from core.output import print_result, print_error
    registry = _get_registry()
    try:
        skill = registry.get(skill_name)
    except Exception as e:
        print_error(str(e))
        raise typer.Exit(1)

    kwargs = {}
    if target:
        kwargs["target"] = target

    result = asyncio.run(skill.run(**kwargs))

    if output == "json":
        console.print_json(json.dumps({
            "status": result.status.value,
            "data": result.data,
            "message": result.message,
            "errors": result.errors,
            "suggestions": result.suggestions,
        }))
    else:
        print_result(result)


@app.command()
def ask(
    task: str = typer.Argument(help="Describe what you need in natural language"),
    project: str = typer.Option(None, "--project", "-p", help="Scope to a project"),
):
    """Ask an agent to handle a task."""
    from agents.dispatcher import Dispatcher
    from core.output import print_agent_result, print_error

    registry = _get_registry()
    dispatcher = Dispatcher(registry=registry)

    route = dispatcher.route(task, project=project)
    console.print(f"[dim]Routing to: {route['agent']}[/dim]")

    try:
        result = asyncio.run(dispatcher.dispatch(task, project=project))
        if result.get("status") == "needs_input":
            console.print(f"[yellow]Agent needs clarification: {result.get('question', 'unknown')}[/yellow]")
        else:
            print_agent_result(result)
    except Exception as e:
        print_error(f"Agent execution failed: {e}")
        raise typer.Exit(1)


@app.command()
def skills(
    domain: str = typer.Option(None, "--domain", "-d", help="Filter by domain"),
    project: str = typer.Option(None, "--project", "-p", help="Filter by project"),
):
    """List available skills."""
    from core.output import print_skills_table
    registry = _get_registry()
    skill_list = registry.list_skills(domain=domain, project=project)
    if not skill_list:
        console.print("[yellow]No skills found.[/yellow]")
    else:
        print_skills_table(skill_list)


@app.command()
def status():
    """Show system status."""
    registry = _get_registry()
    all_skills = registry.list_skills()
    projects = _get_active_projects()
    from agents.pipeline import PIPELINES

    console.print("[bold]Fleet Ops Agent System[/bold]")
    console.print(f"  Skills loaded: {len(all_skills)}")
    console.print(f"  Active projects: {len(projects)}")
    for p in projects:
        console.print(f"    - {p}")
    console.print(f"  Pipelines available: {len(PIPELINES)}")
    for name in PIPELINES:
        console.print(f"    - {name}")
    from agents.factory import list_agents
    agents = list_agents()
    console.print(f"  Agents available: {len(agents)}")
    for a in agents:
        console.print(f"    - {a['name']} ({a['skill_count']} skills)")


@app.command()
def pipeline(
    name: str = typer.Argument(help="Pipeline name (e.g. migration-validate)"),
    domain: str = typer.Option(..., "--domain", "-d", help="Target domain"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show plan without executing"),
):
    """Run a predefined pipeline."""
    from agents.pipeline import PIPELINES
    from core.output import print_error

    if name not in PIPELINES:
        print_error(f"Pipeline '{name}' not found. Available: {', '.join(PIPELINES.keys())}")
        raise typer.Exit(1)

    pipe = PIPELINES[name]

    if dry_run:
        plan = pipe.dry_run(domain=domain)
        table = Table(title=f"Pipeline: {name} (dry run)")
        table.add_column("Step", style="bold")
        table.add_column("Agent", style="cyan")
        table.add_column("Task")
        for p in plan:
            table.add_row(str(p["step"]), p["agent"], p["task"])
        console.print(table)
    else:
        from agents.factory import create_agent

        registry = _get_registry()

        async def run_agent_fn(agent_name, task, context):
            agent = create_agent(agent_name, registry)
            return await agent.run(task, context=context)

        result = asyncio.run(pipe.execute(run_agent_fn, domain=domain))
        console.print(f"\n[bold]Pipeline: {name}[/bold]")
        console.print(f"  Status: {result.status}")
        console.print(f"  Steps: {result.steps_completed}/{result.steps_total}")
        if result.error:
            console.print(f"  [red]Error: {result.error}[/red]")
        for i, r in enumerate(result.results):
            console.print(f"\n  [cyan]Step {i+1}:[/cyan] {r.get('summary', 'no summary')}")


@project_app.command("new")
def project_new(name: str):
    """Create a new project from template."""
    import shutil
    src = Path("projects/_template")
    dst = Path(f"projects/{name}")
    if dst.exists():
        console.print(f"[red]Project '{name}' already exists[/red]")
        raise typer.Exit(1)
    if not src.exists():
        console.print("[red]Template not found at projects/_template/[/red]")
        raise typer.Exit(1)
    shutil.copytree(src, dst)
    console.print(f"[green]Created project: {name}[/green]")


@project_app.command("list")
def project_list():
    """List active projects."""
    projects = _get_active_projects()
    if not projects:
        console.print("[yellow]No active projects.[/yellow]")
    for p in projects:
        console.print(f"  [bold]{p}[/bold]")


@project_app.command("info")
def project_info(name: str):
    """Show project details."""
    md = Path(f"projects/{name}/PROJECT.md")
    if md.exists():
        console.print(md.read_text())
    else:
        console.print(f"[red]Project '{name}' not found[/red]")


@project_app.command("archive")
def project_archive(name: str):
    """Move project to archive."""
    import shutil
    src = Path(f"projects/{name}")
    dst = Path(f"projects/_archive/{name}")
    if not src.exists():
        console.print(f"[red]Project '{name}' not found[/red]")
        raise typer.Exit(1)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    console.print(f"[yellow]Archived: {name}[/yellow]")


@project_app.command("promote")
def project_promote(
    project_name: str = typer.Argument(help="Project name"),
    skill: str = typer.Argument(help="Skill file name (without .py)"),
    to_domain: str = typer.Option(..., "--to", help="Target domain directory"),
):
    """Promote a project skill to global."""
    import shutil
    src = Path(f"projects/{project_name}/skills/{skill}.py")
    dst = Path(f"skills/{to_domain}/{skill}.py")
    if not src.exists():
        console.print(f"[red]Skill not found: {src}[/red]")
        raise typer.Exit(1)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(src), str(dst))
    console.print(f"[green]Promoted: project:{project_name}.{skill} -> {to_domain}.{skill}[/green]")


def _get_active_projects() -> list[str]:
    d = Path("projects")
    if not d.exists():
        return []
    return [p.name for p in sorted(d.iterdir()) if p.is_dir() and not p.name.startswith("_")]


if __name__ == "__main__":
    app()

import pytest
import subprocess
import sys


def test_cli_skills_command():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "skills"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "example.ping" in result.stdout
    assert "example.echo" in result.stdout


def test_cli_status_command():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "status"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "Fleet Ops Agent System" in result.stdout
    assert "Skills loaded:" in result.stdout


def test_cli_run_echo():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "run", "example.echo", "--target", "test"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "SUCCESS" in result.stdout


def test_cli_pipeline_dry_run():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "pipeline", "migration-validate",
         "--domain", "test.com", "--dry-run"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "qa_migration" in result.stdout
    assert "test.com" in result.stdout


def test_cli_ask_routes():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "ask", "check site health"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    # Routing line is printed before the API call; actual execution may fail without a real key
    assert "devops" in result.stdout


def test_cli_status_shows_agents():
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "status"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit"
    )
    assert result.returncode == 0
    assert "Agents available:" in result.stdout
    assert "devops" in result.stdout


def test_cli_ask_shows_routing():
    """ask should at least show routing info (actual execution needs Claude API)."""
    result = subprocess.run(
        [sys.executable, "-m", "cli.main", "ask", "check site health"],
        capture_output=True, text=True, cwd="d:/wp-fleet-toolkit",
        timeout=10,
    )
    # Will fail with API error (no real key) but should show routing first
    assert "devops" in result.stdout or "devops" in result.stderr

"""Run the real CLI: `dlthub init` of the installed dlt, the AI harness and `uv sync`. Needs uv and network."""

import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from create_dlthub_workspace.cli import main
from create_dlthub_workspace.dlthub import WORKSPACE_MARKER, read_installed_entry_skill
from create_dlthub_workspace.samples import SAMPLE_SHOP, SNOWFLAKE_JAFFLE_SHOP
from create_dlthub_workspace.uv import isolated_project_env

from .conftest import HARNESS_LOCATION

SNAPSHOT = Path("notebooks/onboarding_success/__marimo__/session/onboarding_success.py.json")


@pytest.mark.parametrize(
    "agent",
    [
        "claude",
        "codex",
        "cursor",
        pytest.param(
            "cortex",
            marks=pytest.mark.skipif(
                not HARNESS_LOCATION,
                reason="the released harness has no one-shot toolkit for cortex: set DLTHUB_START_HARNESS_LOCATION",
            ),
        ),
    ],
)
def test_creates_the_workspace_for_each_agent(uv: str, tmp_path: Path, harness_args: list[str], agent: str) -> None:
    project_dir = tmp_path / "ws"

    assert main([str(project_dir), "--agent", agent, "--scaffold-only", "--no-telemetry", *harness_args]) == 0

    assert (project_dir / WORKSPACE_MARKER).is_file()
    assert (project_dir / "pipeline.py").is_file()
    assert not (project_dir / ".venv").exists()
    entry_skill = read_installed_entry_skill(project_dir, SAMPLE_SHOP.toolkit)
    assert entry_skill.agent == agent
    assert (project_dir / entry_skill.path / "SKILL.md").is_file()
    pyproject = tomllib.loads((project_dir / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["name"] == "ws"
    dependencies = pyproject["project"]["dependencies"]
    assert "marimo==0.25.1" in dependencies
    # the platform commands and the SDK of the sample, also where `dlthub init` leaves the client out
    assert any(dependency.startswith("dlthub-client") for dependency in dependencies)


@pytest.mark.usefixtures("no_agent_session")
def test_setup_only_syncs_a_workspace_that_deploys_the_notebook_snapshot(uv: str, tmp_path: Path) -> None:
    project_dir = tmp_path / "ws"

    # dlt finds no agent here, so --setup-only sets up the recommended one
    assert main([str(project_dir), "--setup-only", "--no-telemetry"]) == 0

    assert read_installed_entry_skill(project_dir, SAMPLE_SHOP.toolkit).agent == "claude"
    assert (project_dir / ".venv").is_dir()
    assert (project_dir / "uv.lock").is_file()
    marimo = subprocess.run(
        [uv, "run", "--no-sync", "python", "-c", "import marimo; print(marimo.__version__)"],
        cwd=project_dir,
        env=isolated_project_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    assert marimo.stdout.strip() == "0.25.1"
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed")
    subprocess.run([git, "init", "-q"], cwd=project_dir, check=True)
    # deploy selects files with the .gitignore rules, which `dlthub init` writes with `__marimo__/`
    ignored = subprocess.run([git, "check-ignore", "-q", SNAPSHOT.as_posix()], cwd=project_dir, check=False)
    assert ignored.returncode == 1


@pytest.mark.parametrize("agent", SNOWFLAKE_JAFFLE_SHOP.agents)
def test_snowflake_workspace_runs_its_jobs_without_dlthub_client(
    uv: str, tmp_path: Path, harness_args: list[str], capsys, agent: str
) -> None:
    project_dir = tmp_path / "ws"

    # no login and no terminal, so the full run ends with the hand-off prompt
    assert main([str(project_dir), "--snowflake", "--agent", agent, "--no-telemetry", *harness_args]) == 0

    # every skill that the prompt names is installed where it says
    skills = project_dir / read_installed_entry_skill(project_dir, SNOWFLAKE_JAFFLE_SHOP.toolkit).path.parent
    prompt = capsys.readouterr().out.split("first ask the user:")[1]
    assert str(skills) in prompt
    named = set(re.findall(r"`([a-z]+(?:-[a-z]+)+)`", prompt))
    assert "admin-init-context-runner" in named
    assert [name for name in named if not (skills / name / "SKILL.md").is_file()] == []

    lock = tomllib.loads((project_dir / "uv.lock").read_text(encoding="utf-8"))
    packages = {package["name"] for package in lock["package"]}
    assert {"dlt", "dlthub", "dlthub-snowflake"} <= packages
    assert "dlthub-client" not in packages

    for job in ("load_jaffle_shop", "transform_jaffle_shop_cdm"):
        result = subprocess.run(
            [uv, "run", "--no-sync", "dlthub", "--non-interactive", "local", "run", job],
            cwd=project_dir,
            env=isolated_project_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.usefixtures("no_agent_session")
def test_without_an_agent_and_a_terminal_it_writes_nothing(uv: str, tmp_path: Path, capsys) -> None:
    project_dir = tmp_path / "ws"

    assert main([str(project_dir), "--scaffold-only", "--no-telemetry"]) == 1

    assert "Could not detect AI coding agent" in capsys.readouterr().out
    assert list(project_dir.iterdir()) == []


def test_second_run_at_the_same_path_relocates_to_a_sibling(uv: str, tmp_path: Path) -> None:
    project_dir = tmp_path / "ws"
    args = ["--agent", "claude", "--scaffold-only", "--no-telemetry"]

    assert main([str(project_dir), *args]) == 0
    assert main([str(project_dir), *args]) == 0

    assert (project_dir / WORKSPACE_MARKER).is_file()
    assert (project_dir.with_name("ws-1") / WORKSPACE_MARKER).is_file()


def test_installed_entry_point_relocates_an_occupied_target(uv: str, tmp_path: Path) -> None:
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "README.md").write_text("not empty\n", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "create_dlthub_workspace",
            str(occupied),
            "--agent",
            "claude",
            "--scaffold-only",
            "--no-telemetry",
        ],
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout.decode(errors="replace")
    assert (occupied.with_name("occupied-1") / "pyproject.toml").is_file()
    assert (occupied / "README.md").read_text(encoding="utf-8") == "not empty\n"

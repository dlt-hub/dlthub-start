"""Build and run the `dlthub` commands that create the workspace and set up the coding agent."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import sysconfig
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any, Literal

import yaml
from packaging.version import Version

from . import strings
from .config import ONE_SHOT_TOOLKIT
from .errors import AgentNotSelectedError, DlthubCommandError, WorkspaceError
from .uv import format_captured, isolated_project_env

StepName = Literal["init", "ai init", "toolkit install"]

WORKSPACE_MARKER = Path(".dlt") / ".workspace"
TOOLKITS_INDEX = Path(".dlt") / ".toolkits"

_GLOBAL_ARGS = ["--non-interactive", "-y"]


@dataclass(frozen=True)
class DlthubStep:
    name: StepName
    args: list[str]
    """Arguments that follow the `dlthub` executable."""
    autoselect_agent: bool = False
    """True when dlt picks the coding agent itself."""


@dataclass(frozen=True)
class EntrySkill:
    """The skill that the coding agent starts with."""

    agent: str
    name: str
    path: Path
    """Folder of the skill, relative to the workspace."""


def get_dlt_version() -> Version:
    return Version(version("dlt"))


def init_step(name: str, agent: str | None) -> DlthubStep:
    """`dlthub init` that sets up `agent`, or the coding agent that dlt detects when `None`."""
    # `--agent` takes an optional value, so it goes last
    args = ["init", "--name", name, "--dependencies", "pyproject", "--agent", *([agent] if agent else [])]
    return DlthubStep("init", [*_GLOBAL_ARGS, *args], autoselect_agent=agent is None)


def harness_step(location: str, branch: str | None) -> DlthubStep:
    """Installs the `init` toolkit again from the harness at `location`, which the next commands default to."""
    path = Path(location).expanduser()
    # the `dlthub` commands run in the workspace, so a relative path would resolve against it
    if path.exists():
        location = str(path.resolve())
    args = ["ai", "init", "--location", location, *(["--branch", branch] if branch else []), "--overwrite"]
    return DlthubStep("ai init", [*_GLOBAL_ARGS, *args])


def toolkit_step() -> DlthubStep:
    """Installs the one-shot toolkit for the coding agent that `dlthub init` set up."""
    return DlthubStep("toolkit install", [*_GLOBAL_ARGS, "ai", "toolkit", "install", ONE_SHOT_TOOLKIT])


def find_dlthub() -> str:
    """The `dlthub` executable of the dlt installed next to this interpreter."""
    scripts_dir = sysconfig.get_path("scripts")
    found = shutil.which("dlthub", path=scripts_dir)
    if found is None:
        raise WorkspaceError(strings.ERROR_DLTHUB_NOT_FOUND.format(path=scripts_dir))
    return found


def build_env(uv_executable: str | None, *, telemetry_off: bool) -> dict[str, str]:
    """Environment of the `dlthub` commands."""
    env = isolated_project_env()
    if uv_executable is not None:
        # dlthub runs `uv` from PATH
        env["PATH"] = os.pathsep.join(p for p in (str(Path(uv_executable).parent), env.get("PATH")) if p)
    # the captured output is decoded as utf-8, also on Windows
    env["PYTHONUTF8"] = "1"
    if telemetry_off:
        env["RUNTIME__DLTHUB_TELEMETRY"] = "false"
    return env


def run_step(
    dlthub: str, step: DlthubStep, project_dir: Path, env: dict[str, str], *, verbose: bool = False
) -> tuple[int, str]:
    """Runs `step` in `project_dir` and returns its exit code and output. With `verbose` the output
    goes to the terminal instead."""
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        completed = subprocess.run(
            [dlthub, *step.args], cwd=project_dir, env=env, check=False, capture_output=not verbose
        )
    except OSError as exc:
        raise WorkspaceError(strings.ERROR_DLTHUB_FAILED_TO_START.format(cmd=dlthub, reason=exc)) from exc
    return completed.returncode, format_captured(completed.stderr, completed.stdout)


def raise_on_failure(step: DlthubStep, returncode: int, output: str, project_dir: Path) -> None:
    if returncode == 0:
        return
    # dlt picks the coding agent before it writes anything, so a failed pick leaves no workspace
    if step.autoselect_agent and not (project_dir / WORKSPACE_MARKER).exists():
        raise AgentNotSelectedError(step.name, returncode, output)
    raise DlthubCommandError(step.name, returncode, output, hint=get_failure_hint(step))


def get_failure_hint(step: DlthubStep) -> str | None:
    """What to do next after `step` failed."""
    if step.name == "toolkit install":
        return strings.HINT_FINISH_TOOLKIT_INSTALL.format(toolkit=ONE_SHOT_TOOLKIT)
    return None


def read_installed_agent(project_dir: Path) -> str | None:
    """The coding agent that `dlthub init` set up, from the toolkits index."""
    agent = _get_mapping(_get_mapping(_read_toolkits_index(project_dir), "toolkits"), "init").get("agent")
    return agent if isinstance(agent, str) else None


def read_installed_entry_skill(project_dir: Path) -> EntrySkill:
    """The coding agent and the entry skill of the one-shot toolkit, from the toolkits index."""
    toolkit = _get_mapping(_get_mapping(_read_toolkits_index(project_dir), "toolkits"), ONE_SHOT_TOOLKIT)
    agent, name = toolkit.get("agent"), toolkit.get("workflow_entry_skill")
    for file_name in _get_mapping(toolkit, "files"):
        skill_file = Path(file_name)
        if name and skill_file.name == "SKILL.md" and skill_file.parent.name == name and isinstance(agent, str):
            return EntrySkill(agent=agent, name=name, path=skill_file.parent)
    raise WorkspaceError(
        strings.ERROR_NO_ENTRY_SKILL.format(toolkit=ONE_SHOT_TOOLKIT, path=project_dir / TOOLKITS_INDEX)
    )


def _read_toolkits_index(project_dir: Path) -> Any:
    index_path = project_dir / TOOLKITS_INDEX
    try:
        return yaml.safe_load(index_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise WorkspaceError(strings.ERROR_READ_FAILED.format(path=index_path, reason=exc)) from exc


def _get_mapping(container: Any, key: str) -> dict[str, Any]:
    value = container.get(key) if isinstance(container, dict) else None
    return value if isinstance(value, dict) else {}

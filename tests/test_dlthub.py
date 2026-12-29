import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from create_dlthub_workspace import dlthub, strings
from create_dlthub_workspace.dlthub import (
    TOOLKITS_INDEX,
    WORKSPACE_MARKER,
    EntrySkill,
    build_env,
    get_dlthub_command,
    harness_step,
    init_step,
    raise_on_failure,
    read_installed_agent,
    read_installed_entry_skill,
    run_step,
    toolkit_step,
)
from create_dlthub_workspace.errors import AgentNotSelectedError, DlthubCommandError, WorkspaceError

# the toolkits index that dlt 1.33.0 writes, trimmed
TOOLKITS_INDEX_TEXT = """engine_version: 1
toolkits:
  init:
    version: 0.2.0
    agent: {agent}
    files:
      {skills}/dlthub-router/SKILL.md:
        sha3_256: abc
  one-shot:
    version: 0.2.0
    workflow_entry_skill: deploy-run-sample-pipeline
    agent: {agent}
    files:
      {skills}/one-shot-workflow/SKILL.md:
        sha3_256: def
      {skills}/deploy-run-sample-pipeline/SKILL.md:
        sha3_256: ghi
"""
# the entry skill of `snowflake-platform` belongs to `local-workspace`, which it depends on
SNOWFLAKE_INDEX_TEXT = """engine_version: 1
toolkits:
  init:
    agent: claude
    files: {}
  local-workspace:
    agent: claude
    files:
      .claude/skills/prepare-deployment/SKILL.md:
        sha3_256: abc
  snowflake-platform:
    workflow_entry_skill: prepare-deployment
    agent: claude
    files:
      .claude/skills/setup-snowflake-workspace/SKILL.md:
        sha3_256: def
"""


def _write_index(project_dir: Path, text: str) -> None:
    (project_dir / TOOLKITS_INDEX).parent.mkdir(parents=True, exist_ok=True)
    (project_dir / TOOLKITS_INDEX).write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    "agent, agent_args, autoselect",
    [
        pytest.param(None, ["--agent"], True, id="dlt-picks-the-agent"),
        pytest.param("codex", ["--agent", "codex"], False, id="named-agent"),
    ],
)
def test_init_step(agent: str | None, agent_args: list[str], autoselect: bool) -> None:
    step = init_step("my-ws", agent)
    assert step.name == "init"
    # `--agent` goes last, because its value is optional
    assert step.args == [
        "--non-interactive",
        "-y",
        "init",
        "--name",
        "my-ws",
        "--dependencies",
        "pyproject",
        *agent_args,
    ]
    assert step.autoselect_agent is autoselect


def test_toolkit_step_installs_for_the_agent_that_init_set_up() -> None:
    step = toolkit_step("one-shot")
    assert step.args == ["--non-interactive", "-y", "ai", "toolkit", "install", "one-shot"]
    assert "--agent" not in step.args


def test_harness_step_resolves_a_local_path_against_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "harness").mkdir()
    monkeypatch.chdir(tmp_path)

    step = harness_step("harness", None)

    assert step.name == "ai init"
    assert step.args[-5:] == ["ai", "init", "--location", str(tmp_path / "harness"), "--overwrite"]

    url = "https://github.com/dlt-hub/dlthub-ai-harness.git"
    assert harness_step(url, "devel").args[-7:] == [
        "ai",
        "init",
        "--location",
        url,
        "--branch",
        "devel",
        "--overwrite",
    ]


@pytest.mark.parametrize(
    "step, returncode, writes_workspace, raised",
    [
        pytest.param(init_step("ws", None), 0, True, None, id="success"),
        pytest.param(init_step("ws", None), 255, False, AgentNotSelectedError, id="autoselect-failed"),
        pytest.param(init_step("ws", None), 255, True, DlthubCommandError, id="failed-after-writing"),
        pytest.param(init_step("ws", "claude"), 255, False, DlthubCommandError, id="named-agent-failed"),
        pytest.param(toolkit_step("one-shot"), 1, True, DlthubCommandError, id="toolkit-failed"),
    ],
)
def test_raise_on_failure(
    tmp_path: Path, step, returncode: int, writes_workspace: bool, raised: type[DlthubCommandError] | None
) -> None:
    if writes_workspace:
        (tmp_path / WORKSPACE_MARKER).parent.mkdir()
        (tmp_path / WORKSPACE_MARKER).touch()

    if raised is None:
        raise_on_failure(step, returncode, "", tmp_path)
        return
    with pytest.raises(raised) as exc_info:
        raise_on_failure(step, returncode, "ERROR: boom", tmp_path)
    assert type(exc_info.value) is raised
    assert exc_info.value.output == "ERROR: boom"
    expected_hint = (
        strings.HINT_FINISH_TOOLKIT_INSTALL.format(toolkit="one-shot") if step.name == "toolkit install" else None
    )
    assert exc_info.value.hint == expected_hint


@pytest.mark.parametrize(
    "agent, skills",
    [
        pytest.param("claude", ".claude/skills", id="claude"),
        pytest.param("codex", ".agents/skills", id="codex"),
        pytest.param("cursor", ".cursor/skills", id="cursor"),
        pytest.param("cortex", ".cortex/skills", id="cortex"),
    ],
)
def test_reads_the_agent_and_the_entry_skill_from_the_toolkits_index(tmp_path: Path, agent: str, skills: str) -> None:
    _write_index(tmp_path, TOOLKITS_INDEX_TEXT.format(agent=agent, skills=skills))

    assert read_installed_agent(tmp_path) == agent
    assert read_installed_entry_skill(tmp_path, "one-shot") == EntrySkill(
        agent=agent, name="deploy-run-sample-pipeline", path=Path(skills) / "deploy-run-sample-pipeline"
    )


def test_finds_an_entry_skill_that_another_toolkit_installed(tmp_path: Path) -> None:
    _write_index(tmp_path, SNOWFLAKE_INDEX_TEXT)

    assert read_installed_entry_skill(tmp_path, "snowflake-platform") == EntrySkill(
        agent="claude", name="prepare-deployment", path=Path(".claude/skills/prepare-deployment")
    )


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("engine_version: 1\ntoolkits:\n  init:\n    agent: claude\n", id="no-one-shot"),
        pytest.param(
            TOOLKITS_INDEX_TEXT.format(agent="claude", skills=".claude/skills").replace(
                "workflow_entry_skill: deploy-run-sample-pipeline", "workflow_entry_skill: renamed"
            ),
            id="entry-skill-not-installed",
        ),
        pytest.param("toolkits: [unclosed", id="malformed"),
    ],
)
def test_reading_an_index_without_the_entry_skill_raises(tmp_path: Path, text: str) -> None:
    _write_index(tmp_path, text)
    with pytest.raises(WorkspaceError):
        read_installed_entry_skill(tmp_path, "one-shot")


def test_read_installed_agent_without_an_agent(tmp_path: Path) -> None:
    _write_index(tmp_path, "engine_version: 1\ntoolkits: {}\n")
    assert read_installed_agent(tmp_path) is None
    with pytest.raises(WorkspaceError):
        read_installed_agent(tmp_path / "missing")


@pytest.mark.parametrize(
    "uv_executable, telemetry_off",
    [
        pytest.param(str(Path("/opt/uv/bin/uv")), True, id="uv-and-telemetry-off"),
        pytest.param(None, False, id="no-uv"),
    ],
)
def test_build_env(monkeypatch: pytest.MonkeyPatch, uv_executable: str | None, telemetry_off: bool) -> None:
    monkeypatch.setenv("VIRTUAL_ENV", "/parent/.venv")
    monkeypatch.setenv("PATH", os.pathsep.join([str(Path("/usr/bin")), str(Path("/bin"))]))

    env = build_env(uv_executable, telemetry_off=telemetry_off)

    assert "VIRTUAL_ENV" not in env
    assert env["PYTHONUTF8"] == "1"
    paths = env["PATH"].split(os.pathsep)
    # dlthub runs `uv` from PATH
    assert paths[0] == (str(Path(uv_executable).parent) if uv_executable else str(Path("/usr/bin")))
    assert ("RUNTIME__DLTHUB_TELEMETRY" in env) is telemetry_off


def test_run_step_returns_the_exit_code_and_the_output(tmp_path: Path) -> None:
    script = tmp_path / "fake_dlthub.py"
    script.write_text("import sys\nprint('created', sys.argv[1:])\nsys.exit(3)\n", encoding="utf-8")
    step = dlthub.DlthubStep("init", [str(script), "init"])

    returncode, output = run_step([sys.executable], step, tmp_path, dict(os.environ))

    assert returncode == 3
    assert "created ['init']" in output


def test_run_step_raises_when_dlthub_does_not_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dlthub.subprocess, "run", MagicMock(side_effect=OSError("exec failed")))
    with pytest.raises(WorkspaceError):
        run_step(["/missing/python"], toolkit_step("one-shot"), tmp_path, {})


def test_run_step_explains_an_app_control_block(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    blocked = OSError("[WinError 4551] An Application Control policy has blocked this file")
    monkeypatch.setattr(dlthub.subprocess, "run", MagicMock(side_effect=blocked))
    with pytest.raises(WorkspaceError, match="Smart App Control"):
        run_step(["python.exe"], toolkit_step("one-shot"), tmp_path, {})


def test_dlthub_command_runs_dlthub_with_this_python(tmp_path: Path) -> None:
    # `-P` keeps the workspace off `sys.path`, where this file would replace the standard library module
    (tmp_path / "typing.py").write_text("raise RuntimeError('imported from the workspace')\n", encoding="utf-8")
    step = dlthub.DlthubStep("init", ["--version"])

    returncode, output = run_step(get_dlthub_command(), step, tmp_path, build_env(None, telemetry_off=True))

    assert returncode == 0, output
    assert output.startswith("dlthub ")

import argparse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from create_dlthub_workspace import cli, strings, telemetry
from create_dlthub_workspace.cli import _launch_agent, build_parser, main, run
from create_dlthub_workspace.config import PLAYGROUND_WORKSPACE
from create_dlthub_workspace.dlthub import WORKSPACE_MARKER, DlthubStep, EntrySkill
from create_dlthub_workspace.errors import (
    DlthubCommandError,
    UvError,
    WorkspaceDirectoryNotEmptyError,
    WorkspaceError,
)
from create_dlthub_workspace.samples import SAMPLE_SHOP, SNOWFLAKE_JAFFLE_SHOP
from create_dlthub_workspace.scaffold import TargetResolution

ENTRY_SKILL = EntrySkill(
    agent="claude", name="deploy-run-sample-pipeline", path=Path(".claude/skills/deploy-run-sample-pipeline")
)
SNOWFLAKE_ENTRY_SKILL = EntrySkill(
    agent="cortex", name="prepare-deployment", path=Path(".cortex/skills/prepare-deployment")
)
SETUP_ERROR = "dlthub login blew up"
AUTOSELECT_ERROR = "ERROR: Multiple AI coding agents detected: claude, cursor. Use --agent to specify one."


@dataclass
class Flow:
    """The side effects of `run` as mocks, and the outcomes of the `dlthub init` calls."""

    project_dir: Path
    mocks: dict[str, MagicMock]
    init_outcomes: list[tuple[int, str, bool]] = field(default_factory=list)
    """(exit code, output, writes the workspace) of the next `dlthub init` calls. Empty means success."""
    steps: list[DlthubStep] = field(default_factory=list)

    def __getitem__(self, name: str) -> MagicMock:
        return self.mocks[name]

    def init_args(self) -> list[list[str]]:
        return [step.args for step in self.steps if step.name == "init"]

    def handoff_prompt(self) -> str:
        return strings.CMD_DEPLOY_RUN_HANDOFF_PROMPT.format(
            skill=ENTRY_SKILL.name, skill_path=self.project_dir / ENTRY_SKILL.path
        )

    def resolve_prompt(self) -> str:
        return strings.CMD_RESOLVE_HANDOFF_PROMPT.format(
            skill=ENTRY_SKILL.name, skill_path=self.project_dir / ENTRY_SKILL.path, error=SETUP_ERROR
        )


_MOCKED = (
    "resolve_workspace_target",
    "find_uv",
    "confirm",
    "choose_agent",
    "stdin_is_interactive",
    "execute_uv_install",
    "get_dlthub_command",
    "copy_sample_code",
    "apply_sample_settings",
    "apply_runtime_base_urls",
    "apply_dlthub_client_source",
    "run_uv_sync",
    "run_workspace_dlthub",
    "read_installed_agent",
    "read_installed_entry_skill",
    "copy_to_clipboard",
    "_agent_launchable",
    "_launch_agent",
    "print_banner",
    "print_created_tree",
    "print_next_steps",
    "err_console",
)


@pytest.fixture
def flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Flow:
    project_dir = tmp_path / "test_workspace"
    mocks = {name: MagicMock(name=name) for name in _MOCKED}
    for name, mock in mocks.items():
        monkeypatch.setattr(cli, name, mock)
    result = Flow(project_dir=project_dir, mocks=mocks)

    def fake_run_step(dlthub: list[str], step: DlthubStep, cwd: Path, env: dict[str, str], *, verbose: bool = False):
        result.steps.append(step)
        if step.name != "init":
            return 0, ""
        returncode, output, writes = result.init_outcomes.pop(0) if result.init_outcomes else (0, "", True)
        if writes:
            (cwd / WORKSPACE_MARKER).parent.mkdir(parents=True, exist_ok=True)
            (cwd / WORKSPACE_MARKER).touch()
        return returncode, output

    monkeypatch.setattr(cli, "run_step", fake_run_step)
    mocks["resolve_workspace_target"].return_value = TargetResolution(project_dir, None)
    mocks["find_uv"].return_value = "/usr/local/bin/uv"
    mocks["confirm"].return_value = True
    mocks["choose_agent"].return_value = "codex"
    mocks["stdin_is_interactive"].return_value = True
    mocks["execute_uv_install"].return_value = "/usr/local/bin/uv"
    mocks["get_dlthub_command"].return_value = ["/venv/bin/python"]
    mocks["read_installed_agent"].return_value = "claude"
    mocks["read_installed_entry_skill"].return_value = ENTRY_SKILL
    mocks["copy_to_clipboard"].return_value = True
    mocks["_agent_launchable"].return_value = True
    mocks["_launch_agent"].return_value = False
    return result


def _args(**overrides: Any) -> argparse.Namespace:
    args = build_parser().parse_args([])
    for name, value in overrides.items():
        setattr(args, name, value)
    return args


def test_parser_defaults_and_hidden_testing_shortcuts() -> None:
    args = build_parser().parse_args([])
    assert args.project_dir is None
    assert args.agent is None
    assert not args.setup_only and not args.scaffold_only
    help_text = build_parser().format_help()
    assert "--setup-only" not in help_text and "--scaffold-only" not in help_text
    shortcuts = build_parser().parse_args(["ws", "--setup-only", "--scaffold-only"])
    assert shortcuts.setup_only and shortcuts.scaffold_only


def test_parser_takes_only_known_agents(capsys) -> None:
    assert build_parser().parse_args(["ws", "--agent", "codex"]).agent == "codex"
    with pytest.raises(SystemExit):
        build_parser().parse_args(["ws", "--agent", "windsurf"])


@pytest.mark.parametrize(
    "options, reason",
    [
        pytest.param(["--agent", "codex"], "cortex, claude", id="agent-without-the-toolkit"),
        pytest.param(["--dlthub-client-source", "/src/cli"], "--dlthub-client-source", id="client-source"),
    ],
)
def test_snowflake_rejects_options_before_it_creates_anything(
    monkeypatch: pytest.MonkeyPatch, capsys, options: list[str], reason: str
) -> None:
    run_mock = MagicMock()
    monkeypatch.setattr(cli, "run", run_mock)

    with pytest.raises(SystemExit) as exc_info:
        main(["ws", "--snowflake", *options])

    assert exc_info.value.code == 2
    assert reason in capsys.readouterr().err
    run_mock.assert_not_called()
    # without --snowflake the same options are fine
    assert main(["ws", *options, "--no-telemetry"]) == 0


@pytest.mark.parametrize(
    "raised, expected",
    [
        pytest.param(None, 0, id="success"),
        pytest.param(WorkspaceError("boom"), 1, id="workspace-error"),
        pytest.param(KeyboardInterrupt(), 130, id="cancelled"),
        pytest.param(RuntimeError("kaboom"), 1, id="unexpected-error"),
        pytest.param(WorkspaceDirectoryNotEmptyError(Path("/tmp/occupied")), 2, id="dir-not-empty"),
        pytest.param(DlthubCommandError("init", 255, "ERROR: boom"), 255, id="dlthub-command"),
    ],
)
def test_main_exit_codes(monkeypatch: pytest.MonkeyPatch, raised: BaseException | None, expected: int) -> None:
    monkeypatch.setattr(cli, "run", MagicMock(side_effect=raised))
    assert main(["my_workspace", "--no-telemetry"]) == expected


def test_main_records_the_failed_dlthub_step(monkeypatch: pytest.MonkeyPatch, render) -> None:
    error = DlthubCommandError("toolkit install", 1, "ERROR: harness unreachable", hint="finish it by hand")
    monkeypatch.setattr(cli, "run", MagicMock(side_effect=error))
    track_run = MagicMock()
    monkeypatch.setattr(telemetry, "track_run", track_run)

    returncode, output = render(lambda: main(["my_workspace"]))

    assert returncode == 1
    assert telemetry._properties["failed_step"] == "toolkit install"
    track_run.assert_called_once_with("failed", error_code="DlthubCommandError")
    assert "dlthub toolkit install failed (exit 1)" in output
    assert "ERROR: harness unreachable" in output
    assert "finish it by hand" in output


def test_lets_dlt_pick_the_agent_then_installs_the_toolkit_and_hands_off(flow: Flow) -> None:
    run(_args())

    assert flow.init_args() == [
        ["--non-interactive", "-y", "init", "--name", "test-workspace", "--dependencies", "pyproject", "--agent"]
    ]
    assert [step.name for step in flow.steps] == ["init", "toolkit install"]
    assert flow.steps[-1].args[-4:] == ["ai", "toolkit", "install", SAMPLE_SHOP.toolkit]
    flow["choose_agent"].assert_not_called()
    flow["copy_sample_code"].assert_called_once_with(flow.project_dir, scaffold=SAMPLE_SHOP.scaffold)
    flow["apply_sample_settings"].assert_called_once_with(flow.project_dir, SAMPLE_SHOP)
    flow["run_uv_sync"].assert_called_once()
    assert flow["print_next_steps"].call_args.kwargs["agent_prompt"] == flow.handoff_prompt()
    assert telemetry._properties["agent"] == "claude"
    assert "dlt_version" in telemetry._properties


def test_snowflake_installs_its_toolkit_and_hands_off_without_login(flow: Flow) -> None:
    flow["read_installed_agent"].return_value = "cortex"
    flow["read_installed_entry_skill"].return_value = SNOWFLAKE_ENTRY_SKILL

    run(_args(snowflake=True))

    assert flow.steps[-1].args[-1] == "snowflake-platform"
    flow["copy_sample_code"].assert_called_once_with(flow.project_dir, scaffold="snowflake_workspace")
    flow["apply_sample_settings"].assert_called_once_with(flow.project_dir, SNOWFLAKE_JAFFLE_SHOP)
    flow["read_installed_entry_skill"].assert_called_once_with(flow.project_dir, "snowflake-platform")
    flow["run_uv_sync"].assert_called_once()
    flow["run_workspace_dlthub"].assert_not_called()

    prompt = flow["_launch_agent"].call_args.kwargs["prompt"]
    assert "Has your admin installed the dltHub app in Snowflake and set up the `prod` environment?" in prompt
    assert "- Yes: use the `prepare-deployment` skill" in prompt
    assert "the user is the Snowflake admin: use the `admin-init-context-runner` skill" in prompt
    assert f"The skills are located in {flow.project_dir / '.cortex' / 'skills'}." in prompt


def test_explicit_agent_is_passed_to_dlthub_init(flow: Flow) -> None:
    run(_args(agent="codex"))

    assert flow.init_args()[0][-2:] == ["--agent", "codex"]
    flow["choose_agent"].assert_not_called()


def test_failed_autoselect_asks_for_the_agent_and_runs_init_again(flow: Flow, render) -> None:
    flow.init_outcomes.append((255, AUTOSELECT_ERROR, False))

    _, output = render(lambda: run(_args()))

    flow["choose_agent"].assert_called_once_with(SAMPLE_SHOP)
    assert [args[-1] for args in flow.init_args()] == ["--agent", "codex"]
    assert strings.MSG_AGENT_NOT_SELECTED in output
    assert AUTOSELECT_ERROR in output


@pytest.mark.parametrize(
    "snowflake, agents",
    [
        pytest.param(False, ["claude", "codex", "cursor", "cortex"], id="default"),
        pytest.param(True, ["cortex", "claude"], id="snowflake"),
    ],
)
def test_failed_autoselect_without_a_terminal_fails_with_dlts_reason(
    flow: Flow, snowflake: bool, agents: list[str]
) -> None:
    flow["stdin_is_interactive"].return_value = False
    flow.init_outcomes.append((255, AUTOSELECT_ERROR, False))

    with pytest.raises(WorkspaceError) as exc_info:
        run(_args(snowflake=snowflake))

    message = str(exc_info.value)
    assert AUTOSELECT_ERROR in message
    assert [line.split()[-1] for line in message.splitlines() if "→ --agent" in line] == agents
    assert len(flow.init_args()) == 1
    flow["copy_sample_code"].assert_not_called()


@pytest.mark.parametrize(
    "snowflake, agent",
    [
        pytest.param(False, "claude", id="default"),
        pytest.param(True, "cortex", id="snowflake"),
    ],
)
def test_failed_autoselect_under_setup_only_uses_the_recommended_agent(flow: Flow, snowflake: bool, agent: str) -> None:
    flow.init_outcomes.append((255, AUTOSELECT_ERROR, False))
    flow["read_installed_agent"].return_value = agent

    run(_args(setup_only=True, snowflake=snowflake))

    flow["choose_agent"].assert_not_called()
    assert flow.init_args()[-1][-2:] == ["--agent", agent]


@pytest.mark.parametrize(
    "agent, writes",
    [
        pytest.param(None, True, id="autoselect-after-writing"),
        pytest.param("claude", False, id="explicit-agent"),
    ],
)
def test_other_init_failures_stop_without_asking(flow: Flow, agent: str | None, writes: bool) -> None:
    flow.init_outcomes.append((255, "ERROR: boom", writes))

    with pytest.raises(DlthubCommandError) as exc_info:
        run(_args(agent=agent))

    assert exc_info.value.step == "init"
    assert exc_info.value.output == "ERROR: boom"
    flow["choose_agent"].assert_not_called()
    assert len(flow.init_args()) == 1


@pytest.mark.parametrize(
    "snowflake, agent, toolkit",
    [
        pytest.param(False, "windsurf", "one-shot", id="default"),
        pytest.param(True, "codex", "snowflake-platform", id="snowflake"),
    ],
)
def test_stops_when_dlt_sets_up_an_agent_without_the_toolkit(
    flow: Flow, snowflake: bool, agent: str, toolkit: str
) -> None:
    flow["read_installed_agent"].return_value = agent

    with pytest.raises(WorkspaceError) as exc_info:
        run(_args(snowflake=snowflake))

    assert agent in str(exc_info.value)
    assert toolkit in str(exc_info.value)
    assert [step.name for step in flow.steps] == ["init"]
    flow["copy_sample_code"].assert_not_called()


def test_installs_the_toolkits_from_the_given_harness(flow: Flow, tmp_path: Path) -> None:
    harness = tmp_path / "harness"
    harness.mkdir()

    run(_args(harness_location=str(harness), harness_branch="devel"))

    assert [step.name for step in flow.steps] == ["init", "ai init", "toolkit install"]
    assert flow.steps[1].args[-6:] == ["init", "--location", str(harness), "--branch", "devel", "--overwrite"]
    assert "--location" not in flow.steps[2].args


def test_failed_toolkit_install_says_how_to_finish(flow: Flow, monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_toolkit(dlthub: str, step: DlthubStep, cwd: Path, env: dict[str, str], *, verbose: bool = False):
        if step.name == "init":
            (cwd / WORKSPACE_MARKER).parent.mkdir(parents=True, exist_ok=True)
            (cwd / WORKSPACE_MARKER).touch()
            return 0, ""
        return 1, "ERROR: harness unreachable"

    monkeypatch.setattr(cli, "run_step", failing_toolkit)

    with pytest.raises(DlthubCommandError) as exc_info:
        run(_args())

    assert exc_info.value.step == "toolkit install"
    assert exc_info.value.hint == strings.HINT_FINISH_TOOLKIT_INSTALL.format(toolkit=SAMPLE_SHOP.toolkit)
    flow["copy_sample_code"].assert_not_called()


def test_applies_non_prod_settings_only_when_given(flow: Flow) -> None:
    run(_args())
    flow["apply_runtime_base_urls"].assert_not_called()
    flow["apply_dlthub_client_source"].assert_not_called()

    second_dir = flow.project_dir.with_name("second")
    flow["resolve_workspace_target"].return_value = TargetResolution(second_dir, None)
    run(_args(api_base_url="https://api.dlthub.dev", dlthub_client_source="/src/cli"))
    flow["apply_runtime_base_urls"].assert_called_once_with(
        second_dir, api_base_url="https://api.dlthub.dev", auth_base_url=None
    )
    flow["apply_dlthub_client_source"].assert_called_once_with(second_dir, "/src/cli")


def test_launched_agent_replaces_the_next_steps_panel(flow: Flow) -> None:
    flow["_launch_agent"].return_value = True

    run(_args())

    flow["_launch_agent"].assert_called_once_with(flow.project_dir, "claude", prompt=flow.handoff_prompt())
    flow["copy_to_clipboard"].assert_not_called()
    flow["print_next_steps"].assert_not_called()


def test_declining_launch_copies_and_prints_the_handoff_prompt(flow: Flow) -> None:
    flow["confirm"].return_value = False

    run(_args())

    flow["_launch_agent"].assert_not_called()
    flow["copy_to_clipboard"].assert_called_once_with(flow.handoff_prompt())
    kwargs = flow["print_next_steps"].call_args.kwargs
    assert kwargs["agent_prompt"] == flow.handoff_prompt()
    assert kwargs["headline"] == strings.TITLE_ALL_SET


def test_unlaunchable_agent_skips_the_prompt_and_prints_the_handoff(flow: Flow) -> None:
    flow["_agent_launchable"].return_value = False

    run(_args())

    flow["confirm"].assert_not_called()
    flow["_launch_agent"].assert_not_called()
    assert flow["print_next_steps"].call_args.kwargs["agent_prompt"] == flow.handoff_prompt()


def test_login_failure_still_hands_off_with_resolve_prompt(flow: Flow) -> None:
    flow["run_workspace_dlthub"].side_effect = UvError(SETUP_ERROR)

    run(_args())

    assert flow["_launch_agent"].call_args.kwargs["prompt"] == flow.resolve_prompt()
    kwargs = flow["print_next_steps"].call_args.kwargs
    assert kwargs["agent_prompt"] == flow.resolve_prompt()
    assert kwargs["headline"] == strings.TITLE_ALMOST_THERE


def test_non_interactive_run_prints_the_handoff_prompt(flow: Flow, render) -> None:
    flow["stdin_is_interactive"].return_value = False
    flow["run_workspace_dlthub"].side_effect = UvError(SETUP_ERROR)

    _, output = render(lambda: run(_args()))

    flow["_launch_agent"].assert_not_called()
    flow["print_next_steps"].assert_not_called()
    flow["copy_to_clipboard"].assert_not_called()
    assert flow.resolve_prompt() in output


def test_setup_only_skips_login_and_handoff(flow: Flow) -> None:
    run(_args(setup_only=True))

    flow["run_workspace_dlthub"].assert_not_called()
    flow["run_uv_sync"].assert_called_once()
    assert flow["print_next_steps"].call_args.kwargs.get("agent_prompt") is None


def test_uv_declined_still_creates_the_workspace(flow: Flow) -> None:
    flow["find_uv"].return_value = None
    flow["confirm"].return_value = False

    run(_args())

    flow["execute_uv_install"].assert_not_called()
    flow["run_uv_sync"].assert_not_called()
    flow["copy_sample_code"].assert_called_once()
    kwargs = flow["print_next_steps"].call_args.kwargs
    assert kwargs.get("agent_prompt") is None
    assert kwargs["needs_uv_install"] and kwargs["needs_deps"]


def test_without_a_terminal_a_missing_uv_is_installed_without_asking(flow: Flow, render) -> None:
    flow["stdin_is_interactive"].return_value = False
    flow["find_uv"].return_value = None

    _, output = render(lambda: run(_args(agent="claude")))

    flow["confirm"].assert_not_called()
    flow["execute_uv_install"].assert_called_once()
    flow["run_uv_sync"].assert_called_once()
    assert strings.MSG_INSTALLING_UV in output


def test_scaffold_only_skips_the_dependency_install(flow: Flow) -> None:
    run(_args(scaffold_only=True))

    flow["run_uv_sync"].assert_not_called()
    flow["copy_sample_code"].assert_called_once()
    kwargs = flow["print_next_steps"].call_args.kwargs
    assert kwargs.get("agent_prompt") is None
    assert kwargs["needs_deps"]
    assert not kwargs.get("needs_uv_install", False)


@pytest.mark.parametrize(
    "interactive, flags",
    [
        # on a terminal the login URL and the workspace picker must be visible
        pytest.param(True, [], id="attached-to-the-terminal"),
        # without one, a prompt fails instead of waiting for input that nobody sees
        pytest.param(False, ["--non-interactive"], id="non-interactive"),
    ],
)
def test_login_then_connects_playground(flow: Flow, interactive: bool, flags: list[str]) -> None:
    flow["stdin_is_interactive"].return_value = interactive

    run(_args())

    login, connect = flow["run_workspace_dlthub"].call_args_list
    assert login.args[2] == [*flags, "login"]
    # the account always has a playground workspace, so it connects without --create
    assert connect.args[2] == [*flags, "workspace", "connect", PLAYGROUND_WORKSPACE]
    # login shows its URL or device code also to a calling agent, a failed connect goes into the hand-off
    assert login.kwargs["verbose"] is True
    assert connect.kwargs["verbose"] is interactive


def test_relocation_notice_printed_only_when_relocated(flow: Flow, render) -> None:
    _, output = render(lambda: run(_args()))
    assert "isn't empty" not in output

    relocated = flow.project_dir.parent / "playground"
    flow["resolve_workspace_target"].return_value = TargetResolution(relocated, flow.project_dir.parent)
    _, output = render(lambda: run(_args()))
    assert "isn't empty" in output


@pytest.mark.parametrize(
    "flags, notices",
    [
        pytest.param({"setup_only": True}, 1, id="setup-only"),
        pytest.param({"scaffold_only": True}, 1, id="scaffold-only"),
        pytest.param({"setup_only": True, "scaffold_only": True}, 1, id="both"),
        pytest.param({}, 0, id="none"),
    ],
)
def test_testing_shortcuts_print_one_notice(flow: Flow, flags: dict[str, bool], notices: int) -> None:
    run(_args(**flags))
    assert flow["err_console"].print.call_count == notices


@pytest.mark.parametrize("agent", ["claude", "codex", "cortex"])
def test_launch_agent_runs_the_cli_seeded_with_the_prompt(monkeypatch: pytest.MonkeyPatch, agent: str) -> None:
    run_cmd = MagicMock()
    monkeypatch.setattr(cli.shutil, "which", lambda name: f"/usr/local/bin/{name}")
    monkeypatch.setattr(cli.subprocess, "run", run_cmd)

    assert _launch_agent(Path("/tmp/ws"), agent, prompt="do the thing")
    run_cmd.assert_called_once_with([f"/usr/local/bin/{agent}", "do the thing"], cwd=Path("/tmp/ws"), check=False)


@pytest.mark.parametrize(
    "launcher, prompt",
    [
        pytest.param("claude.exe", "ask:\n\n- Yes\n- No", id="exe"),
        pytest.param("claude.CMD", "ask: - Yes - No", id="cmd-launcher"),
    ],
)
def test_launch_agent_keeps_the_whole_prompt_for_a_cmd_launcher(
    monkeypatch: pytest.MonkeyPatch, launcher: str, prompt: str
) -> None:
    run_cmd = MagicMock()
    monkeypatch.setattr(cli.shutil, "which", lambda _: launcher)
    monkeypatch.setattr(cli.subprocess, "run", run_cmd)

    assert _launch_agent(Path("/tmp/ws"), "claude", prompt="ask:\n\n- Yes\n- No")
    assert run_cmd.call_args.args[0] == [launcher, prompt]


@pytest.mark.parametrize(
    "agent, which, run_error",
    [
        pytest.param("claude", None, None, id="cli-not-on-path"),
        pytest.param("cursor", "/usr/local/bin/cursor", None, id="no-launch-command"),
        pytest.param("claude", "/usr/local/bin/claude", OSError("exec failed"), id="spawn-fails"),
    ],
)
def test_launch_agent_reports_when_it_cannot_launch(
    monkeypatch: pytest.MonkeyPatch, agent: str, which: str | None, run_error: Exception | None
) -> None:
    monkeypatch.setattr(cli.shutil, "which", lambda _: which)
    monkeypatch.setattr(cli.subprocess, "run", MagicMock(side_effect=run_error))

    assert not _launch_agent(Path("/tmp/ws"), agent, prompt="x")

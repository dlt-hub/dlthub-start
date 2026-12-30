import os
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from create_dlthub_workspace import display, strings
from create_dlthub_workspace.config import VERSION
from create_dlthub_workspace.display import (
    _cd_target,
    copy_to_clipboard,
    print_agent_not_selected,
    print_banner,
    print_command_failed,
    print_error,
    print_next_steps,
)
from create_dlthub_workspace.errors import DlthubCommandError
from create_dlthub_workspace.samples import SAMPLE_SHOP, SNOWFLAKE_JAFFLE_SHOP, Sample
from create_dlthub_workspace.scaffold import SCAFFOLDS_DIR

# entries of the created tree that `dlthub init` writes, not the sample code
_CREATED_BY_DLTHUB_INIT = {"pyproject.toml", ".dlt"}


def _flat(text: str) -> str:
    """Panel text without borders and with collapsed whitespace."""
    return " ".join(text.replace("│", " ").replace("|", " ").split())


def test_next_steps_list_the_sample_pipeline_commands(render) -> None:
    _, output = render(lambda: print_next_steps(Path("/tmp/my_workspace"), sample=SAMPLE_SHOP))
    assert "uv run dlthub run load_sample_shop" in output
    # an instruction-only step with no command
    assert "Edit pipeline.py" in output

    _, output = render(lambda: print_next_steps(Path("/tmp/my_workspace"), sample=SNOWFLAKE_JAFFLE_SHOP))
    assert "uv run dlthub local run load_jaffle_shop" in output
    assert "load_sample_shop" not in output


def test_agent_prompt_shows_only_the_handoff_prompt(render) -> None:
    ws = Path("/tmp/ws")
    skill = ws / ".claude/skills/deploy-run-sample-pipeline"
    prompt = strings.CMD_DEPLOY_RUN_HANDOFF_PROMPT.format(skill="deploy-run-sample-pipeline", skill_path=skill)

    _, output = render(lambda: print_next_steps(ws, sample=SAMPLE_SHOP, agent_prompt=prompt, prompt_copied=True))
    output = _flat(output)

    assert "uv run dlthub run load_sample_shop" not in output
    assert strings.STEPS_LABEL_HANDOFF.format(project_dir=ws) in output
    assert str(skill) in output
    assert "Already copied to your clipboard" in output


def test_cd_step_is_relative_under_cwd_and_omitted_for_cwd(render) -> None:
    project_dir = Path.cwd() / "hello-world"
    _, output = render(lambda: print_next_steps(project_dir, sample=SAMPLE_SHOP))
    assert "cd hello-world" in output
    assert f"cd {project_dir}" not in output

    _, output = render(lambda: print_next_steps(Path.cwd(), sample=SAMPLE_SHOP))
    assert "cd " not in output
    assert "uv run dlthub run load_sample_shop" in output


@pytest.mark.parametrize(
    "target, expected",
    [
        pytest.param(Path.cwd() / "hello-world", "hello-world", id="under-cwd"),
        pytest.param(Path.cwd() / "nested" / "hello-world", os.path.join("nested", "hello-world"), id="nested"),
        pytest.param(
            Path.cwd().parent / "outside-xyz" / "hello-world",
            str(Path.cwd().parent / "outside-xyz" / "hello-world"),
            id="outside-cwd",
        ),
    ],
)
def test_cd_target(target: Path, expected: str) -> None:
    assert _cd_target(target) == expected


@pytest.mark.parametrize(
    "needs_uv_install, shows_uv_install",
    [
        pytest.param(True, True, id="uv-missing"),
        pytest.param(False, False, id="uv-installed"),
    ],
)
def test_finish_setup_steps(render, needs_uv_install: bool, shows_uv_install: bool) -> None:
    _, output = render(
        lambda: print_next_steps(
            Path("/tmp/my_workspace"), sample=SAMPLE_SHOP, needs_uv_install=needs_uv_install, needs_deps=True
        )
    )
    assert ("curl -LsSf https://astral.sh/uv/install.sh" in output) is shows_uv_install
    assert "uv sync" in output
    assert "uv run dlthub run load_sample_shop" in output


def test_print_error_indents_the_message_and_keeps_brackets(render) -> None:
    _, output = render(
        lambda: print_error(strings.MSG_SETUP_FAILED, "[red herring] exit code 1: uv run dlthub login\n\nsome stderr")
    )
    assert strings.MSG_SETUP_FAILED in output
    assert "  [red herring] exit code 1: uv run dlthub login" in output
    assert "  some stderr" in output


def test_print_command_failed_shows_the_output_and_the_hint(render) -> None:
    error = DlthubCommandError("toolkit install", 1, "ERROR: [harness] unreachable", hint="finish it by hand")
    _, output = render(lambda: print_command_failed(error))
    assert "dlthub toolkit install failed (exit 1)" in output
    assert "  ERROR: [harness] unreachable" in output
    assert "finish it by hand" in output


def test_print_agent_not_selected_shows_dlts_reason(render) -> None:
    _, output = render(lambda: print_agent_not_selected("ERROR: Multiple AI coding agents detected: claude, cursor."))
    assert strings.MSG_AGENT_NOT_SELECTED in output
    assert "ERROR: Multiple AI coding agents detected: claude, cursor." in output


@pytest.mark.parametrize("sample", [SAMPLE_SHOP, SNOWFLAKE_JAFFLE_SHOP], ids=lambda sample: sample.scaffold)
def test_created_tree_lists_the_sample_code_and_what_dlthub_init_writes(sample: Sample) -> None:
    for entry in sample.created_tree:
        name = entry.rstrip("/")
        assert name in _CREATED_BY_DLTHUB_INIT or (SCAFFOLDS_DIR / sample.scaffold / name).exists(), entry


def test_banner_shows_the_version_and_beta_tag(render) -> None:
    _, output = render(print_banner)
    assert f"v{VERSION}" in output
    assert "(beta)" in output


def test_copy_to_clipboard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(display.subprocess, "run", MagicMock())
    monkeypatch.setattr(display.shutil, "which", lambda _: "/usr/bin/pbcopy")
    assert copy_to_clipboard("hello")

    monkeypatch.setattr(display.shutil, "which", lambda _: None)
    assert not copy_to_clipboard("hello")


def test_print_error_renders_no_ansi_when_captured_without_colors(render) -> None:
    _, output = render(lambda: print_error("✗ headline", "message"))
    assert not re.search(r"\x1b\[", output)

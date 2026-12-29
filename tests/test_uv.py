import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from create_dlthub_workspace import strings, uv
from create_dlthub_workspace.errors import UvError
from create_dlthub_workspace.uv import (
    DLTHUB_PYTHON_ARGS,
    execute_uv_install,
    find_uv,
    get_app_control_hint,
    run_uv_sync,
    run_workspace_dlthub,
)


@pytest.fixture
def subprocess_run(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(uv.subprocess, "run", mock)
    return mock


def test_run_uv_sync_drops_the_parent_python_environment(
    monkeypatch: pytest.MonkeyPatch, subprocess_run: MagicMock
) -> None:
    monkeypatch.setenv("VIRTUAL_ENV", "/parent/.venv")
    monkeypatch.setenv("CONDA_PREFIX", "/parent/conda")
    monkeypatch.setenv("PYTHONPATH", "src")
    monkeypatch.setenv("UV_CACHE_DIR", "/tmp/uv-cache")

    run_uv_sync("/usr/local/bin/uv", project_dir=Path("/tmp/workspace"))

    env = subprocess_run.call_args.kwargs["env"]
    assert not {"VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONPATH"} & set(env)
    assert env["UV_CACHE_DIR"] == "/tmp/uv-cache"


def test_run_workspace_dlthub_uses_the_python_of_the_workspace(subprocess_run: MagicMock) -> None:
    run_workspace_dlthub("/usr/local/bin/uv", Path("/tmp/workspace"), ["login"])

    # not `uv run dlthub`, which starts the launcher that Smart App Control can block
    assert subprocess_run.call_args.args[0] == ["/usr/local/bin/uv", "run", "python", *DLTHUB_PYTHON_ARGS, "login"]
    assert subprocess_run.call_args.kwargs["cwd"] == Path("/tmp/workspace")


def test_a_failed_workspace_dlthub_names_the_command_to_repeat(subprocess_run: MagicMock) -> None:
    subprocess_run.side_effect = subprocess.CalledProcessError(returncode=1, cmd=["uv"], stderr=b"not logged in")

    with pytest.raises(UvError) as exc_info:
        run_workspace_dlthub("/usr/local/bin/uv", Path("/tmp/workspace"), ["login"])

    assert str(exc_info.value) == "Command failed with exit code 1: uv run dlthub login\n\nnot logged in"


# what `uv sync` prints when it is not attached to a terminal, trimmed
UV_SYNC_OUTPUT = """Using CPython 3.13.18
Creating virtual environment at: .venv
Resolved 158 packages in 3.79s
Downloading marimo (48.5MiB)
Downloading pyarrow (28.6MiB)
 Downloaded marimo
 Downloaded pyarrow
Prepared 105 packages in 38.19s
Installed 154 packages in 7.92s
 + anyio==4.16.0
"""


@pytest.mark.parametrize("returncode", [pytest.param(0, id="success"), pytest.param(2, id="failure")])
def test_run_uv_sync_reports_its_status(monkeypatch: pytest.MonkeyPatch, returncode: int) -> None:
    popen = MagicMock()
    popen.return_value.stdout.__enter__.return_value = iter(UV_SYNC_OUTPUT.splitlines(keepends=True))
    popen.return_value.wait.return_value = returncode
    monkeypatch.setattr(uv.subprocess, "Popen", popen)
    statuses: list[str] = []

    if returncode:
        with pytest.raises(UvError) as exc_info:
            run_uv_sync("/usr/local/bin/uv", Path("/tmp/workspace"), on_status=statuses.append)
        assert "exit code 2" in str(exc_info.value)
        assert "Resolved 158 packages" in str(exc_info.value)
    else:
        run_uv_sync("/usr/local/bin/uv", Path("/tmp/workspace"), on_status=statuses.append)

    assert statuses == [
        "Using CPython 3.13.18",
        "Creating virtual environment at: .venv",
        "Resolved 158 packages in 3.79s",
        "downloading marimo (48.5MiB)",
        "downloading marimo (48.5MiB), pyarrow (28.6MiB)",
        "downloading pyarrow (28.6MiB)",
        "preparing packages",
        "Prepared 105 packages in 38.19s",
        "Installed 154 packages in 7.92s",
    ]
    assert popen.call_args.kwargs["stderr"] is subprocess.STDOUT


@pytest.mark.parametrize(
    "output, blocked",
    [
        pytest.param("[WinError 4551] An Application Control policy has blocked this file", True, id="python"),
        # the text depends on the language of Windows, the code does not
        pytest.param("error: Failed to spawn: `python`\n  cause: blockiert (os error 4551)", True, id="uv-localized"),
        pytest.param("error: Failed to spawn: `python`\n  cause: not found (os error 2)", False, id="other-error"),
        pytest.param("", False, id="no-output"),
    ],
)
def test_get_app_control_hint(output: str, blocked: bool) -> None:
    assert get_app_control_hint(output) == (strings.HINT_APP_CONTROL if blocked else None)


def test_run_uv_sync_raises_with_the_captured_output(subprocess_run: MagicMock) -> None:
    subprocess_run.side_effect = subprocess.CalledProcessError(
        returncode=1, cmd=["uv", "sync"], stderr=b"resolution failed: package not found"
    )

    with pytest.raises(UvError) as exc_info:
        run_uv_sync("/usr/local/bin/uv", project_dir=Path("/tmp/workspace"))

    assert "exit code 1" in str(exc_info.value)
    assert "resolution failed" in str(exc_info.value)


def test_find_uv_prefers_the_uv_that_runs_us(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UV", "/opt/uv/bin/uv")
    monkeypatch.setattr(uv.shutil, "which", lambda _: "/usr/local/bin/uv")
    assert find_uv() == "/opt/uv/bin/uv"


def test_find_uv_looks_on_path_then_in_install_locations(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("UV", raising=False)
    monkeypatch.setattr(uv.shutil, "which", lambda _: "/usr/local/bin/uv")
    assert find_uv() == "/usr/local/bin/uv"

    monkeypatch.setattr(uv.shutil, "which", lambda _: None)
    candidate = tmp_path / "uv"
    monkeypatch.setattr(uv, "_common_uv_paths", lambda: (tmp_path / "missing", candidate))
    assert find_uv() is None
    candidate.touch()
    assert find_uv() == str(candidate)


@pytest.mark.parametrize(
    "found, raises",
    [pytest.param("/usr/local/bin/uv", False, id="found"), pytest.param(None, True, id="still-missing")],
)
def test_execute_uv_install(monkeypatch: pytest.MonkeyPatch, found: str | None, raises: bool) -> None:
    install_uv = MagicMock()
    monkeypatch.setattr(uv, "install_uv", install_uv)
    monkeypatch.setattr(uv, "find_uv", lambda: found)

    if raises:
        with pytest.raises(UvError):
            execute_uv_install()
    else:
        assert execute_uv_install() == found
    install_uv.assert_called_once()

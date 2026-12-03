import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from create_dlthub_workspace import uv
from create_dlthub_workspace.errors import UvError
from create_dlthub_workspace.uv import execute_uv_install, find_uv, run_uv_command, run_uv_sync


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


def test_run_uv_command_runs_in_the_project_directory(subprocess_run: MagicMock) -> None:
    run_uv_command("/usr/local/bin/uv", project_dir=Path("/tmp/workspace"), args=["run", "dlthub", "--version"])

    assert subprocess_run.call_args.args[0] == ["/usr/local/bin/uv", "run", "dlthub", "--version"]
    assert subprocess_run.call_args.kwargs["cwd"] == Path("/tmp/workspace")


@pytest.mark.parametrize("returncode", [pytest.param(0, id="success"), pytest.param(1, id="failure")])
def test_run_uv_command_streams_each_line(monkeypatch: pytest.MonkeyPatch, returncode: int) -> None:
    popen = MagicMock()
    popen.return_value.stdout.__enter__.return_value = iter(["loading source\n", "1000 rows\n"])
    popen.return_value.wait.return_value = returncode
    monkeypatch.setattr(uv.subprocess, "Popen", popen)
    lines: list[str] = []

    def stream() -> None:
        run_uv_command(
            "/usr/local/bin/uv",
            project_dir=Path("/tmp/workspace"),
            args=["run", "dlthub", "run", "--follow", "load_sample_shop"],
            stream=True,
            on_line=lines.append,
        )

    if returncode:
        with pytest.raises(UvError):
            stream()
    else:
        stream()
    assert lines == ["loading source", "1000 rows"]
    # the child runs without color so the caller can recolor uniformly
    assert popen.call_args.kwargs["env"]["NO_COLOR"] == "1"
    assert popen.call_args.kwargs["stderr"] is subprocess.STDOUT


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

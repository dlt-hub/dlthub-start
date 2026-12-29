"""uv detection, installation, and execution helpers."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path

from . import strings
from .errors import UvError

UV_UNIX_INSTALLER = "https://astral.sh/uv/install.sh"
UV_WINDOWS_INSTALLER = "https://astral.sh/uv/install.ps1"

# Python arguments that run the `dlthub` command without its launcher: on Windows that is an unsigned
# `dlthub.exe`, which Smart App Control can block.
DLTHUB_PYTHON_ARGS = (
    "-P",
    "-c",
    "import sys; from importlib.metadata import entry_points; sys.argv[0] = 'dlthub'; "
    "sys.exit(next(iter(entry_points(group='console_scripts', name='dlthub'))).load()())",
)
# Windows error code of a file that Smart App Control or another App Control policy blocks.
_APP_CONTROL_ERROR = re.compile(r"\b(?:os error|WinError) 4551\b|Application Control policy has blocked")


def find_uv() -> str | None:
    """Find uv on PATH or in the default standalone installer locations."""
    # uv sets `UV` to its own executable for the commands it runs, `uvx` included
    found = os.environ.get("UV") or shutil.which("uv")
    if found:
        return found

    for candidate in _common_uv_paths():
        if candidate.exists():
            return str(candidate)
    return None


def execute_uv_install(*, verbose: bool = False) -> str:
    """Install uv and return its path. Raises if it is not on PATH afterward."""
    install_uv(verbose=verbose)
    uv = find_uv()
    if uv:
        return uv

    raise UvError(strings.ERROR_UV_NOT_ON_PATH)


def install_uv(*, verbose: bool = False) -> None:
    """Install uv with Astral's official standalone installer."""
    system = platform.system().lower()
    if system == "windows":
        _run_windows_installer(verbose=verbose)
    else:
        _run_unix_installer(verbose=verbose)


def run_uv_sync(
    uv_executable: str,
    project_dir: Path,
    *,
    verbose: bool = False,
    on_status: Callable[[str], None] | None = None,
) -> None:
    """Run `uv sync` in the generated workspace. `on_status` gets what uv is doing, unless `verbose` shows its output."""
    command = [uv_executable, "sync"]
    if verbose or on_status is None:
        _run(command, cwd=project_dir, isolated_project=True, verbose=verbose)
        return
    _run_streamed(command, cwd=project_dir, on_line=_sync_status_reporter(on_status))


def run_workspace_dlthub(uv_executable: str, project_dir: Path, args: list[str], *, verbose: bool = False) -> None:
    """Run a `dlthub` command with the Python of the generated workspace."""
    _run(
        [uv_executable, "run", "python", *DLTHUB_PYTHON_ARGS, *args],
        cwd=project_dir,
        isolated_project=True,
        verbose=verbose,
        shown_as=["uv", "run", "dlthub", *args],
    )


def _run_unix_installer(*, verbose: bool = False) -> None:
    try:
        with urllib.request.urlopen(UV_UNIX_INSTALLER, timeout=30) as response:
            script = response.read()
    except OSError as exc:
        raise UvError(strings.ERROR_UV_INSTALLER_FETCH.format(reason=exc)) from exc

    _run(["sh"], input_bytes=script, verbose=verbose)


def _run_windows_installer(*, verbose: bool = False) -> None:
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        raise UvError(strings.ERROR_UV_NEEDS_POWERSHELL)

    try:
        with urllib.request.urlopen(UV_WINDOWS_INSTALLER, timeout=30) as response:
            script = response.read()
    except OSError as exc:
        raise UvError(strings.ERROR_UV_INSTALLER_FETCH.format(reason=exc)) from exc

    _run(
        [powershell, "-ExecutionPolicy", "ByPass", "-Command", "-"],
        input_bytes=script,
        verbose=verbose,
    )


def _run(
    command: list[str],
    *,
    cwd: Path | None = None,
    input_bytes: bytes | None = None,
    isolated_project: bool = False,
    verbose: bool = False,
    shown_as: list[str] | None = None,
) -> None:
    # an attached child writes to the same terminal, after what is buffered here
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        subprocess.run(
            command,
            cwd=cwd,
            env=isolated_project_env() if isolated_project else None,
            input=input_bytes,
            check=True,
            capture_output=not verbose,
        )
    except FileNotFoundError as exc:
        raise UvError(strings.ERROR_UV_COMMAND_NOT_FOUND.format(cmd=command[0])) from exc
    except subprocess.CalledProcessError as exc:
        captured = "" if verbose else format_captured(exc.stderr, exc.stdout)
        raise UvError(_failure_message(shown_as or command, exc.returncode, captured)) from exc


def _run_streamed(
    command: list[str],
    *,
    cwd: Path | None = None,
    on_line: Callable[[str], None],
) -> None:
    env = isolated_project_env()
    env["NO_COLOR"] = "1"
    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except FileNotFoundError as exc:
        raise UvError(strings.ERROR_UV_COMMAND_NOT_FOUND.format(cmd=command[0])) from exc

    assert process.stdout is not None
    lines: list[str] = []
    with process.stdout as pipe:
        for line in pipe:
            lines.append(line.rstrip("\n"))
            on_line(lines[-1])
    returncode = process.wait()
    if returncode != 0:
        raise UvError(_failure_message(command, returncode, "\n".join(lines).strip()))


def _sync_status_reporter(on_status: Callable[[str], None]) -> Callable[[str], None]:
    downloads: dict[str, str] = {}

    def on_line(line: str) -> None:
        action, _, rest = line.strip().partition(" ")
        if action in ("Downloading", "Downloaded"):
            name, _, size = rest.partition(" ")
            if action == "Downloading":
                downloads[name] = f"{name} {size}".strip()
            else:
                downloads.pop(name, None)
            on_status(f"downloading {', '.join(downloads.values())}" if downloads else "preparing packages")
        # uv lists every installed package at the end
        elif action not in ("", "+", "-", "~"):
            on_status(line.strip())

    return on_line


def _failure_message(command: list[str], returncode: int, output: str) -> str:
    message = strings.ERROR_UV_COMMAND_FAILED.format(returncode=returncode, cmd=" ".join(command))
    return "\n\n".join(part for part in (message, output, get_app_control_hint(output)) if part)


def get_app_control_hint(output: str) -> str | None:
    """What to do when `output` says that Windows blocked a program."""
    return strings.HINT_APP_CONTROL if _APP_CONTROL_ERROR.search(output) else None


def format_captured(stderr: bytes | None, stdout: bytes | None) -> str:
    parts: list[str] = []
    for stream in (stderr, stdout):
        if not stream:
            continue
        decoded = stream.decode("utf-8", errors="replace").rstrip()
        if decoded:
            parts.append(decoded)
    return "\n\n".join(parts)


def _common_uv_paths() -> tuple[Path, ...]:
    home = Path.home()
    if os.name == "nt":
        return (
            home / ".local" / "bin" / "uv.exe",
            home / ".cargo" / "bin" / "uv.exe",
        )
    return (
        home / ".local" / "bin" / "uv",
        home / ".cargo" / "bin" / "uv",
    )


def isolated_project_env() -> dict[str, str]:
    env = os.environ.copy()
    for name in ("VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONPATH"):
        env.pop(name, None)
    return env

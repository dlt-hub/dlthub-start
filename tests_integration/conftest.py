import os
import subprocess
from pathlib import Path

import pytest

from create_dlthub_workspace.uv import find_uv

# the variables that tell dlt it runs inside a coding agent session
AGENT_SESSION_VARIABLES = (
    "CLAUDECODE",
    "CURSOR_AGENT",
    "CODEX_CI",
    "CODEX_THREAD_ID",
    "CODEX_SANDBOX",
    "CORTEX_CODE_CLIENT_SURFACE",
)


HARNESS_LOCATION = os.environ.get("DLTHUB_START_HARNESS_LOCATION", "")
"""A dltHub AI harness, for example a checkout, to install the toolkits from instead of the released one."""


@pytest.fixture(scope="session")
def harness_args() -> list[str]:
    """`dlthub-start` arguments that install the toolkits from `DLTHUB_START_HARNESS_LOCATION`."""
    return ["--harness-location", HARNESS_LOCATION] if HARNESS_LOCATION else []


@pytest.fixture(scope="session")
def uv() -> str:
    found = find_uv()
    if found is None:
        pytest.skip("uv is not installed")
    return found


@pytest.fixture(scope="session")
def uv_dirs(uv: str) -> dict[str, str]:
    """The cache and the Python installs of uv, kept when the tests move the home directory."""

    def ask(*args: str) -> str:
        return subprocess.run([uv, *args], check=True, capture_output=True, text=True).stdout.strip()

    return {"UV_CACHE_DIR": ask("cache", "dir"), "UV_PYTHON_INSTALL_DIR": ask("python", "dir")}


@pytest.fixture(autouse=True)
def scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, uv_dirs: dict[str, str]) -> Path:
    """A home without coding agents, so dlt and the harness never write to the user's `~/.dlt`."""
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("SNOWFLAKE_HOME", str(home / ".snowflake"))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    for name, value in uv_dirs.items():
        monkeypatch.setenv(name, value)
    return home


@pytest.fixture
def no_agent_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs as if outside any coding agent session, so dlt finds no agent to pick."""
    for name in AGENT_SESSION_VARIABLES:
        monkeypatch.delenv(name, raising=False)

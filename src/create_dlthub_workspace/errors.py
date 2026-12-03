"""CLI-specific exceptions."""

from __future__ import annotations

from pathlib import Path


class WorkspaceError(Exception):
    """Base exception for expected user-facing failures."""


class ScaffoldError(WorkspaceError):
    """Raised when the workspace files cannot be read or written."""


class WorkspaceDirectoryNotEmptyError(ScaffoldError):
    """Raised when the target directory exists and is not empty.

    Carries the offending path so the CLI can render a dedicated, friendly
    response instead of the generic error line.
    """

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        super().__init__(str(project_dir))


class UvError(WorkspaceError):
    """Raised when uv detection, installation, or execution fails."""


class DlthubCommandError(WorkspaceError):
    """Raised when a `dlthub` command exits non-zero."""

    def __init__(self, step: str, returncode: int, output: str = "", hint: str | None = None) -> None:
        self.step = step
        self.returncode = returncode
        self.output = output
        self.hint = hint
        super().__init__(f"dlthub {step} failed with exit code {returncode}")


class AgentNotSelectedError(DlthubCommandError):
    """Raised when `dlthub init` could not pick the coding agent. It wrote nothing."""

"""Pick the workspace directory and copy the bundled sample code into it."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from . import strings
from .config import PLAYGROUND_WORKSPACE
from .errors import ScaffoldError, WorkspaceDirectoryNotEmptyError

SCAFFOLDS_DIR = Path(__file__).parent / "scaffolds"

_MAX_SUFFIX = 1000

# Editor/OS/tool cruft + a bare .git: present-but-ignorable, so a dir holding only
# these still inits in place. Kept disjoint from the sample code by a test.
BENIGN_ENTRIES = frozenset(
    {
        ".git",
        ".idea",
        ".vscode",
        ".DS_Store",
        "Thumbs.db",
        "__pycache__",
        ".ruff_cache",
        ".mypy_cache",
        ".pytest_cache",
    }
)


@dataclass(frozen=True)
class TargetResolution:
    """The chosen target dir, plus ``relocated_from`` when we had to fall back (else None)."""

    project_dir: Path
    relocated_from: Path | None


def _is_available(path: Path) -> bool:
    """True if ``path`` is absent, an empty dir, or holds only ``BENIGN_ENTRIES``."""
    if not path.exists():
        return True
    if not path.is_dir():
        return False
    try:
        return all(entry.name in BENIGN_ENTRIES for entry in path.iterdir())
    except OSError as exc:
        raise ScaffoldError(strings.ERROR_READ_FAILED.format(path=path, reason=exc)) from exc


def first_available_dir(base: Path) -> Path:
    """``base`` if free, else the first free ``base-1``, ``base-2``, … sibling. No writes."""
    if _is_available(base):
        return base
    for n in range(1, _MAX_SUFFIX + 1):
        candidate = base.with_name(f"{base.name}-{n}")
        if _is_available(candidate):
            return candidate
    raise WorkspaceDirectoryNotEmptyError(base)


def resolve_workspace_target(requested_arg: str | None) -> TargetResolution:
    """Pick a free target dir, never refusing an occupied one. No filesystem writes."""
    if requested_arg is not None:
        base = Path(requested_arg).expanduser().resolve()
        chosen = first_available_dir(base)
        return TargetResolution(chosen, base if chosen != base else None)

    cwd = Path.cwd().resolve()
    if _is_available(cwd):
        return TargetResolution(cwd, None)
    chosen = first_available_dir(cwd / PLAYGROUND_WORKSPACE)
    return TargetResolution(chosen, cwd)


def validate_target_dir(project_dir: Path) -> None:
    """Raise if ``project_dir`` isn't usable. Defensive guard against a resolve→init race."""
    if not _is_available(project_dir):
        raise WorkspaceDirectoryNotEmptyError(project_dir)


def validate_scaffold_name(scaffold: str) -> None:
    """Refuse to copy from a scaffold that isn't bundled. No filesystem writes."""
    source = SCAFFOLDS_DIR / scaffold
    if not source.is_dir():
        available = ", ".join(sorted(p.name for p in SCAFFOLDS_DIR.iterdir() if p.is_dir()))
        raise ScaffoldError(
            strings.ERROR_UNKNOWN_SCAFFOLD.format(
                scaffold=scaffold,
                available=available or strings.HINT_NONE,
            )
        )


def copy_sample_code(project_dir: Path, *, scaffold: str) -> None:
    """Copies the sample code of the bundled `scaffold` into the workspace that `dlthub init` created."""
    validate_scaffold_name(scaffold)
    try:
        shutil.copytree(SCAFFOLDS_DIR / scaffold, project_dir, ignore=_ignore_runtime, dirs_exist_ok=True)
    except OSError as exc:
        raise ScaffoldError(strings.ERROR_WRITE_FAILED.format(path=project_dir, reason=exc)) from exc


def _ignore_runtime(src: str, names: list[str]) -> set[str]:
    """Skip dev-time artifacts that may sit alongside the sample code."""
    return {
        name
        for name in names
        if name in {"__pycache__", ".venv", ".pytest_cache", ".ruff_cache", ".mypy_cache"} or name.endswith(".pyc")
    }

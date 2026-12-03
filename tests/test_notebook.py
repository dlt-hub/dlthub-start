import json
import py_compile
from pathlib import Path

from packaging.requirements import Requirement

from create_dlthub_workspace.config import SAMPLE_DEPENDENCIES, SAMPLE_GITIGNORE_ADDITIONS
from create_dlthub_workspace.scaffold import SCAFFOLDS_DIR

WORKSPACE = SCAFFOLDS_DIR / "minimal_workspace"
NOTEBOOK = WORKSPACE / "notebooks" / "onboarding_success"
SNAPSHOT = NOTEBOOK / "__marimo__" / "session" / "onboarding_success.py.json"


def _pinned_marimo() -> str:
    marimo = next(Requirement(spec) for spec in SAMPLE_DEPENDENCIES if Requirement(spec).name == "marimo")
    (specifier,) = marimo.specifier
    assert specifier.operator == "=="
    return specifier.version


def test_snapshot_replays_on_the_pinned_marimo() -> None:
    snapshot = SNAPSHOT.read_text(encoding="utf-8")
    # a mismatch silently disables the cache on deploy, because its key includes the version
    assert json.loads(snapshot)["metadata"]["marimo_version"] == _pinned_marimo()
    # a cached anywidget ESM becomes a data: URL the frontend refuses to load
    assert "data:text/javascript" not in snapshot


def test_snapshot_is_not_ignored_on_deploy() -> None:
    assert f"!{SNAPSHOT.parent.parent.relative_to(WORKSPACE).as_posix()}/" in SAMPLE_GITIGNORE_ADDITIONS


def test_deployment_deploys_the_notebook() -> None:
    assert "onboarding_success" in (WORKSPACE / "__deployment__.py").read_text(encoding="utf-8")


def test_shipped_python_files_compile(tmp_path: Path) -> None:
    files = [*NOTEBOOK.rglob("*.py"), *(WORKSPACE / ".scripts").glob("*.py"), *WORKSPACE.glob("*.py")]
    assert files
    for index, path in enumerate(files):
        # compiled into tmp_path so the sample stays free of __pycache__
        py_compile.compile(str(path), cfile=str(tmp_path / f"{index}.pyc"), doraise=True)

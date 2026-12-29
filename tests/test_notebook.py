import json
import py_compile
from pathlib import Path

from packaging.requirements import Requirement

from create_dlthub_workspace.config import SAMPLE_DEPENDENCIES, SAMPLE_GITIGNORE_ADDITIONS, SAMPLE_JOB_GROUP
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


def test_snapshot_has_every_cell_of_the_notebook() -> None:
    notebook = (NOTEBOOK / "onboarding_success.py").read_text(encoding="utf-8")
    cells = notebook.count("\n@app.cell") + notebook.count("\nwith app.setup:")
    # another number of cells silently disables the cache on deploy
    assert len(json.loads(SNAPSHOT.read_text(encoding="utf-8"))["cells"]) == cells


def test_snapshot_is_not_ignored_on_deploy() -> None:
    assert f"!{SNAPSHOT.parent.parent.relative_to(WORKSPACE).as_posix()}/" in SAMPLE_GITIGNORE_ADDITIONS


def test_deployment_deploys_the_notebook() -> None:
    assert "onboarding_success" in (WORKSPACE / "__deployment__.py").read_text(encoding="utf-8")


def test_the_jobs_require_the_job_dependencies() -> None:
    require = f'{{"dependency_groups": ["{SAMPLE_JOB_GROUP}"]}}'
    assert f"require={require}" in (WORKSPACE / "pipeline.py").read_text(encoding="utf-8")
    # in the setup cell: marimo reports other module-level code as an error and drops it on save
    setup = (NOTEBOOK / "onboarding_success.py").read_text(encoding="utf-8").partition("with app.setup:\n")[2]
    assert f"    __require__ = {require}\n" in setup.partition("\n@app.cell")[0]


def test_shipped_python_files_compile(tmp_path: Path) -> None:
    files = [*NOTEBOOK.rglob("*.py"), *(WORKSPACE / ".scripts").glob("*.py"), *WORKSPACE.glob("*.py")]
    assert files
    for index, path in enumerate(files):
        # compiled into tmp_path so the sample stays free of __pycache__
        py_compile.compile(str(path), cfile=str(tmp_path / f"{index}.pyc"), doraise=True)

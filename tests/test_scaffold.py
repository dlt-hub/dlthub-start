from pathlib import Path

import pytest

from create_dlthub_workspace.config import PLAYGROUND_WORKSPACE
from create_dlthub_workspace.errors import ScaffoldError
from create_dlthub_workspace.scaffold import (
    BENIGN_ENTRIES,
    SCAFFOLDS_DIR,
    _ignore_runtime,
    copy_sample_code,
    first_available_dir,
    resolve_workspace_target,
    validate_scaffold_name,
    validate_target_dir,
)

SAMPLE = SCAFFOLDS_DIR / "minimal_workspace"


def _occupy(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "f.txt").write_text("x", encoding="utf-8")
    return path


def test_sample_ships_code_and_no_workspace_files() -> None:
    for name in ("pipeline.py", "__deployment__.py", "README.md", "notebooks", ".scripts"):
        assert (SAMPLE / name).exists(), name
    # `dlthub init` and the AI harness create these when the workspace is created
    for name in ("pyproject.toml", "uv.lock", ".python-version", ".gitignore", ".dlt", "_agents"):
        assert not (SAMPLE / name).exists(), name


def test_copy_sample_code_adds_to_the_workspace_without_runtime_artifacts(tmp_path: Path) -> None:
    project_dir = tmp_path / "ws"
    (project_dir / ".dlt").mkdir(parents=True)
    (project_dir / ".dlt" / "config.toml").write_text("[runtime]\n", encoding="utf-8")
    (project_dir / "pyproject.toml").write_text("[project]\n", encoding="utf-8")

    copy_sample_code(project_dir, scaffold="minimal_workspace")

    for name in ("pipeline.py", "__deployment__.py", ".scripts/serve_headless.py", "notebooks/onboarding_success"):
        assert (project_dir / name).exists(), name
    assert (project_dir / "notebooks/onboarding_success/__marimo__/session/onboarding_success.py.json").exists()
    assert (project_dir / ".dlt" / "config.toml").read_text(encoding="utf-8") == "[runtime]\n"
    assert not list(project_dir.rglob("__pycache__"))
    assert not list(project_dir.rglob("*.pyc"))


def test_copy_sample_code_raises_for_unknown_scaffold(tmp_path: Path) -> None:
    with pytest.raises(ScaffoldError):
        copy_sample_code(tmp_path, scaffold="does-not-exist")


def test_validate_scaffold_name() -> None:
    validate_scaffold_name("minimal_workspace")
    with pytest.raises(ScaffoldError):
        validate_scaffold_name("does-not-exist")


def test_benign_entries_are_disjoint_from_the_sample_code() -> None:
    # a benign name that the sample also ships would be clobbered on in-place init
    shipped = {p.name for p in SAMPLE.iterdir()} - _ignore_runtime(str(SAMPLE), [p.name for p in SAMPLE.iterdir()])
    assert BENIGN_ENTRIES.isdisjoint(shipped)


@pytest.mark.parametrize(
    "setup, available",
    [
        pytest.param(lambda d: None, True, id="missing"),
        pytest.param(lambda d: d.mkdir(), True, id="empty"),
        pytest.param(
            lambda d: [d.mkdir(), (d / ".git").mkdir(), (d / ".idea").mkdir(), (d / ".DS_Store").touch()],
            True,
            id="only-benign",
        ),
        pytest.param(lambda d: _occupy(d), False, id="occupied"),
        pytest.param(lambda d: [d.mkdir(), (d / ".git").mkdir(), (d / "main.py").touch()], False, id="benign-and-real"),
        pytest.param(lambda d: d.write_text("hi", encoding="utf-8"), False, id="file-on-path"),
    ],
)
def test_validate_target_dir(tmp_path: Path, setup, available: bool) -> None:
    target = tmp_path / "ws"
    setup(target)
    if available:
        validate_target_dir(target)
    else:
        with pytest.raises(ScaffoldError):
            validate_target_dir(target)


def test_validate_target_dir_raises_when_unreadable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "locked"
    target.mkdir()

    def denied(self: Path):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "iterdir", denied)
    with pytest.raises(ScaffoldError):
        validate_target_dir(target)


def test_first_available_dir_suffixes_past_occupied_names(tmp_path: Path) -> None:
    base = tmp_path / "ws"
    assert first_available_dir(base) == base
    base.mkdir()
    assert first_available_dir(base) == base
    _occupy(base)
    _occupy(base.with_name("ws-1"))
    assert first_available_dir(base) == base.with_name("ws-2")


def test_explicit_target_is_used_as_is_or_suffixed(tmp_path: Path) -> None:
    requested = tmp_path / "myproj"
    resolution = resolve_workspace_target(str(requested))
    assert resolution.project_dir == requested.resolve()
    assert resolution.relocated_from is None

    _occupy(requested)
    resolution = resolve_workspace_target(str(requested))
    assert resolution.project_dir == requested.with_name("myproj-1").resolve()
    assert resolution.relocated_from == requested.resolve()


@pytest.mark.parametrize(
    "setup, expected",
    [
        pytest.param(lambda cwd: None, ".", id="empty-in-place"),
        pytest.param(lambda cwd: (cwd / ".git").mkdir(), ".", id="benign-in-place"),
        pytest.param(lambda cwd: (cwd / "existing.txt").touch(), PLAYGROUND_WORKSPACE, id="busy-nests-playground"),
        pytest.param(
            lambda cwd: [(cwd / "existing.txt").touch(), _occupy(cwd / PLAYGROUND_WORKSPACE)],
            f"{PLAYGROUND_WORKSPACE}-1",
            id="busy-suffixes-playground",
        ),
    ],
)
def test_no_target_uses_cwd_or_a_playground_subdirectory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setup, expected: str
) -> None:
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    setup(cwd)
    monkeypatch.chdir(cwd)

    resolution = resolve_workspace_target(None)

    assert resolution.project_dir == (cwd / expected).resolve()
    assert resolution.relocated_from == (None if expected == "." else cwd.resolve())

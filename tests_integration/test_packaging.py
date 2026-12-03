import subprocess
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "create_dlthub_workspace/"
SAMPLE = f"{PACKAGE}scaffolds/minimal_workspace/"


def test_wheel_ships_the_code_and_the_sample_only(uv: str, tmp_path: Path) -> None:
    subprocess.run([uv, "build", "--wheel", "--out-dir", str(tmp_path)], cwd=REPO_ROOT, check=True, capture_output=True)
    with zipfile.ZipFile(next(tmp_path.glob("*.whl"))) as archive:
        shipped = [name for name in archive.namelist() if name.startswith(PACKAGE)]

    assert f"{PACKAGE}dlthub.py" in shipped
    assert f"{SAMPLE}pipeline.py" in shipped
    assert f"{SAMPLE}.scripts/_workspace.py" in shipped
    assert f"{SAMPLE}notebooks/onboarding_success/__marimo__/session/onboarding_success.py.json" in shipped
    assert [name for name in shipped if not name.endswith(".py") and not name.startswith(SAMPLE)] == []
    # `dlthub init` and the AI harness create these when the workspace is created
    for generated in ("pyproject.toml", "uv.lock", ".python-version", ".gitignore", ".dlt/", "_agents/"):
        assert not any(name.startswith(f"{SAMPLE}{generated}") for name in shipped), generated
    assert not any("__pycache__" in name for name in shipped)

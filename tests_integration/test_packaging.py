import subprocess
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "create_dlthub_workspace/"
SAMPLE = f"{PACKAGE}scaffolds/minimal_workspace/"
SNOWFLAKE_SAMPLE = f"{PACKAGE}scaffolds/snowflake_workspace/"


def test_wheel_ships_the_code_and_the_samples_only(uv: str, tmp_path: Path) -> None:
    subprocess.run([uv, "build", "--wheel", "--out-dir", str(tmp_path)], cwd=REPO_ROOT, check=True, capture_output=True)
    with zipfile.ZipFile(next(tmp_path.glob("*.whl"))) as archive:
        shipped = [name for name in archive.namelist() if name.startswith(PACKAGE)]

    assert f"{PACKAGE}dlthub.py" in shipped
    assert f"{SAMPLE}pipeline.py" in shipped
    assert f"{SAMPLE}.scripts/_workspace.py" in shipped
    assert f"{SAMPLE}notebooks/onboarding_success/__marimo__/session/onboarding_success.py.json" in shipped
    assert f"{SNOWFLAKE_SAMPLE}pipelines.py" in shipped
    assert f"{SNOWFLAKE_SAMPLE}transformations/jaffle_shop_cdm.py" in shipped
    samples = (SAMPLE, SNOWFLAKE_SAMPLE)
    assert [name for name in shipped if not name.endswith(".py") and not name.startswith(samples)] == []
    # `dlthub init` and the AI harness create these when the workspace is created
    for generated in ("pyproject.toml", "uv.lock", ".python-version", ".gitignore", ".dlthub/", "_agents/"):
        for sample in samples:
            assert not any(name.startswith(f"{sample}{generated}") for name in shipped), generated
    # the profiles of the Snowflake sample, which `dlthub init` does not write
    assert sorted(name for name in shipped if "/.dlt/" in name) == [
        f"{SNOWFLAKE_SAMPLE}.dlt/dev.config.toml",
        f"{SNOWFLAKE_SAMPLE}.dlt/prod.config.toml",
    ]
    assert not any("__pycache__" in name for name in shipped)

import tomllib
from pathlib import Path
from typing import Any

import pytest

from create_dlthub_workspace import project_metadata
from create_dlthub_workspace.errors import ScaffoldError
from create_dlthub_workspace.project_metadata import (
    GITIGNORE_MARKER,
    apply_dlthub_client_source,
    apply_runtime_base_urls,
    apply_sample_settings,
    normalize_project_name,
)
from create_dlthub_workspace.samples import SAMPLE_SHOP, SNOWFLAKE_JAFFLE_SHOP, Sample

# what `dlthub init` of dlt 1.33.0 writes
INIT_PYPROJECT = """[project]
name = "ws"
version = "0.0.1"
description = "A dlthub workspace"
requires-python = ">=3.13, <3.15"
dependencies = [
    "dlt[hub]==1.33.0",
    "duckdb>=0.9,<2",
    "ibis-framework>=12.0.0",
    "pyarrow>=16.0.0",
    "marimo>=0.14.5",
    "s3fs>=2022.4.0",
]
"""
INIT_CONFIG = """# put your configuration values here

[runtime]
log_level="WARNING"  # the system log level of dlt

[normalize.parquet_normalizer]
add_dlt_load_id = true

[workspace.settings]
name = "ws"
"""
HUB_DLTHUB = "dlthub<0.34,>=0.33.0a1"
"""What the `hub` extra of the fake dlt metadata requires of `dlthub`."""
INIT_GITIGNORE = "# dlt-specific ignores\nsecrets.toml\n# marimo notebook state\n__marimo__/\n"


@pytest.fixture(autouse=True)
def dlt_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    hub = [f"{HUB_DLTHUB}; extra == 'hub'", "dlthub-client<1,>=0.33.0a0; (python_version > '3.10') and extra == 'hub'"]
    monkeypatch.setattr(project_metadata, "requires", lambda _: ["orjson>=3.10", *hub])


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / ".dlt").mkdir()
    (tmp_path / "pyproject.toml").write_text(INIT_PYPROJECT, encoding="utf-8")
    (tmp_path / ".dlt" / "config.toml").write_text(INIT_CONFIG, encoding="utf-8")
    (tmp_path / ".gitignore").write_text(INIT_GITIGNORE, encoding="utf-8")
    return tmp_path


def _toml(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "name, expected",
    [
        pytest.param("My Workspace", "my-workspace", id="spaces"),
        pytest.param("github_ingest_workspace", "github-ingest-workspace", id="underscores"),
        pytest.param("___", "dlthub-workspace", id="nothing-left"),
    ],
)
def test_normalize_project_name(name: str, expected: str) -> None:
    assert normalize_project_name(name) == expected


def test_apply_sample_settings_adds_what_the_sample_needs(workspace: Path) -> None:
    apply_sample_settings(workspace, SAMPLE_SHOP)

    pyproject = _toml(workspace / "pyproject.toml")
    dependencies = pyproject["project"]["dependencies"]
    # the marimo of `dlthub init` is replaced in place by the pin of the notebook snapshot
    assert dependencies[:5] == [
        "dlt[hub]==1.33.0",
        "duckdb>=0.9,<2",
        "ibis-framework>=12.0.0",
        "pyarrow>=16.0.0",
        "marimo==0.25.1",
    ]
    # the other sample dependencies and the dlthub-client that it leaves out for Cortex Code are added
    added = [spec for spec in SAMPLE_SHOP.dependencies if not spec.startswith("marimo")]
    assert dependencies[5:] == [*added, *SAMPLE_SHOP.missing_dependencies]
    assert sorted(pyproject["dependency-groups"]["playground"]) == sorted(SAMPLE_SHOP.dependency_groups["playground"])
    assert pyproject["tool"]["uv"]["constraint-dependencies"] == list(SAMPLE_SHOP.uv_constraints)
    assert pyproject["tool"]["marimo"]["runtime"]["serve_cached_sessions_in_apps"] is True

    config = _toml(workspace / ".dlt" / "config.toml")
    assert config["runtime"] == {"log_level": "WARNING", **SAMPLE_SHOP.runtime_config}
    assert config["workspace"]["settings"]["name"] == "ws"
    assert "# put your configuration values here" in (workspace / ".dlt" / "config.toml").read_text(encoding="utf-8")

    gitignore = (workspace / ".gitignore").read_text(encoding="utf-8")
    assert gitignore.startswith(INIT_GITIGNORE)
    assert gitignore.endswith("\n".join(["", GITIGNORE_MARKER, *SAMPLE_SHOP.gitignore_additions, ""]))


def test_apply_sample_settings_keeps_the_dlthub_client_that_dlthub_init_pins(workspace: Path) -> None:
    pyproject_path = workspace / "pyproject.toml"
    pyproject_path.write_text(
        INIT_PYPROJECT.replace('    "duckdb>=0.9,<2",', '    "dlthub-client==0.33.1",\n    "duckdb>=0.9,<2",'),
        encoding="utf-8",
    )

    apply_sample_settings(workspace, SAMPLE_SHOP)

    dependencies = _toml(pyproject_path)["project"]["dependencies"]
    assert [d for d in dependencies if d.startswith("dlthub-client")] == ["dlthub-client==0.33.1"]


def test_apply_sample_settings_moves_the_job_dependencies_with_their_pins(workspace: Path) -> None:
    pyproject_path = workspace / "pyproject.toml"
    pyproject_path.write_text(INIT_PYPROJECT.replace("s3fs>=2022.4.0", "s3fs>=2026.1"), encoding="utf-8")

    apply_sample_settings(workspace, SAMPLE_SHOP)

    pyproject = _toml(pyproject_path)
    assert not [d for d in pyproject["project"]["dependencies"] if d.startswith(("s3fs", "deltalake"))]
    assert pyproject["dependency-groups"]["playground"] == ["s3fs>=2026.1", "deltalake>=0.25.1"]


@pytest.mark.parametrize(
    "dlt_requirements, expected_dlt, expected_dlthub",
    [
        # the `hub` extra goes with its dlthub-client, and the dlthub that it installs stays
        pytest.param(["dlt[hub]==1.33.0", "dlthub-client==0.33.1"], "dlt==1.33.0", HUB_DLTHUB, id="hub-extra"),
        pytest.param(
            ["dlt[hub]==1.34.0", "dlthub==0.34.0", "dlthub-client==0.33.2"],
            "dlt==1.34.0",
            "dlthub==0.34.0",
            id="pinned-dlthub",
        ),
        pytest.param(["dlt==1.34.0", "dlthub==0.34.0"], "dlt==1.34.0", "dlthub==0.34.0", id="cortex"),
    ],
)
def test_snowflake_settings_replace_the_platform_dependencies(
    workspace: Path, dlt_requirements: list[str], expected_dlt: str, expected_dlthub: str
) -> None:
    pyproject_path = workspace / "pyproject.toml"
    lines = "\n".join(f'    "{spec}",' for spec in [*dlt_requirements, "fastmcp>=3.1.0"])
    pyproject_path.write_text(INIT_PYPROJECT.replace('    "dlt[hub]==1.33.0",', lines), encoding="utf-8")

    apply_sample_settings(workspace, SNOWFLAKE_JAFFLE_SHOP)

    pyproject = _toml(pyproject_path)
    # dlthub-client, s3fs, marimo and ibis-framework left the main dependencies
    assert sorted(pyproject["project"]["dependencies"]) == sorted(
        [expected_dlt, expected_dlthub, "dlthub-snowflake", "duckdb>=0.9,<2", "pyarrow>=16.0.0"]
    )
    assert pyproject["project"]["requires-python"] == ">=3.12, <3.15"
    # only what `dlthub init` wrote moves to the groups, with its pins
    assert pyproject["dependency-groups"]["dev"] == ["fastmcp>=3.1.0"]
    assert sorted(pyproject["dependency-groups"]["interactive"]) == ["ibis-framework>=12.0.0", "marimo>=0.14.5"]
    # the settings of the other sample stay out
    assert "tool" not in pyproject
    assert (workspace / ".dlt" / "config.toml").read_text(encoding="utf-8") == INIT_CONFIG
    assert (workspace / ".gitignore").read_text(encoding="utf-8") == INIT_GITIGNORE


def test_snowflake_settings_keep_a_lower_requires_python(workspace: Path) -> None:
    pyproject_path = workspace / "pyproject.toml"
    pyproject_path.write_text(INIT_PYPROJECT.replace(">=3.13, <3.15", ">=3.11, <3.15"), encoding="utf-8")

    apply_sample_settings(workspace, SNOWFLAKE_JAFFLE_SHOP)

    assert _toml(pyproject_path)["project"]["requires-python"] == ">=3.11, <3.15"


@pytest.mark.parametrize("sample", [SAMPLE_SHOP, SNOWFLAKE_JAFFLE_SHOP], ids=lambda sample: sample.scaffold)
def test_apply_sample_settings_twice_changes_nothing(workspace: Path, sample: Sample) -> None:
    apply_sample_settings(workspace, sample)
    files = [workspace / "pyproject.toml", workspace / ".dlt" / "config.toml", workspace / ".gitignore"]
    first = [path.read_text(encoding="utf-8") for path in files]

    apply_sample_settings(workspace, sample)

    assert [path.read_text(encoding="utf-8") for path in files] == first


def test_apply_sample_settings_keeps_existing_tool_tables(workspace: Path) -> None:
    pyproject_path = workspace / "pyproject.toml"
    pyproject_path.write_text(
        INIT_PYPROJECT + '\n[tool.uv.sources]\ndlt = { path = "/src/dlt", editable = true }\n', encoding="utf-8"
    )

    apply_sample_settings(workspace, SAMPLE_SHOP)

    uv = _toml(pyproject_path)["tool"]["uv"]
    assert uv["sources"]["dlt"] == {"path": "/src/dlt", "editable": True}
    assert uv["constraint-dependencies"] == list(SAMPLE_SHOP.uv_constraints)
    assert "[tool]\n" not in pyproject_path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "pyproject",
    [
        pytest.param("this is not valid toml [[[", id="malformed"),
        pytest.param("[tool.uv]\npackage = false\n", id="no-project-table"),
    ],
)
def test_apply_sample_settings_raises_on_unusable_pyproject(workspace: Path, pyproject: str) -> None:
    (workspace / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    with pytest.raises(ScaffoldError):
        apply_sample_settings(workspace, SAMPLE_SHOP)


def test_apply_runtime_base_urls_pins_the_given_urls(workspace: Path) -> None:
    apply_runtime_base_urls(workspace)
    assert (workspace / ".dlt" / "config.toml").read_text(encoding="utf-8") == INIT_CONFIG

    apply_runtime_base_urls(workspace, api_base_url="https://api.dlthub.test", auth_base_url="https://auth.dlthub.test")

    runtime = _toml(workspace / ".dlt" / "config.toml")["runtime"]
    assert runtime == {
        "log_level": "WARNING",
        "api_base_url": "https://api.dlthub.test",
        "auth_base_url": "https://auth.dlthub.test",
    }


def test_apply_dlthub_client_source_adds_the_dependency_and_an_editable_source(
    workspace: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    client_src = tmp_path_factory.mktemp("clients") / "cli"
    client_src.mkdir()
    (client_src / "pyproject.toml").write_text('[project]\nname = "dlthub-client"\n', encoding="utf-8")

    apply_dlthub_client_source(workspace, str(client_src))
    apply_dlthub_client_source(workspace, str(client_src))

    pyproject = _toml(workspace / "pyproject.toml")
    assert pyproject["project"]["dependencies"].count("dlthub-client") == 1
    assert pyproject["tool"]["uv"]["sources"]["dlthub-client"] == {"path": str(client_src.resolve()), "editable": True}


def test_apply_dlthub_client_source_raises_when_the_source_is_missing(workspace: Path, tmp_path: Path) -> None:
    with pytest.raises(ScaffoldError):
        apply_dlthub_client_source(workspace, str(tmp_path / "does-not-exist"))

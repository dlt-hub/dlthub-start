"""Add what the sample code needs to the workspace files that `dlthub init` creates."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import tomlkit
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from tomlkit.items import Array, Table
from tomlkit.toml_document import TOMLDocument

from . import strings
from .config import (
    SAMPLE_DEPENDENCIES,
    SAMPLE_GITIGNORE_ADDITIONS,
    SAMPLE_JOB_DEPENDENCIES,
    SAMPLE_JOB_GROUP,
    SAMPLE_MISSING_DEPENDENCIES,
    SAMPLE_RUNTIME_CONFIG,
    SAMPLE_UV_CONSTRAINTS,
)
from .errors import ScaffoldError

GITIGNORE_MARKER = "# added by dlthub-start"


def normalize_project_name(name: str) -> str:
    """Normalize a directory name into a valid Python distribution name."""
    normalized = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    return normalized or "dlthub-workspace"


def apply_sample_settings(project_dir: Path) -> None:
    """Adds the dependencies, settings and ignore rules of the sample code to the workspace."""
    pyproject_path = project_dir / "pyproject.toml"
    pyproject = _load_toml(pyproject_path)
    project = pyproject.get("project")
    if not isinstance(project, Table):
        raise ScaffoldError(strings.ERROR_NO_PROJECT_TABLE.format(path=pyproject_path))
    dependencies = _get_array(project, "dependencies")
    _merge_requirements(dependencies, SAMPLE_DEPENDENCIES)
    _add_missing_requirements(dependencies, SAMPLE_MISSING_DEPENDENCIES)
    job_group = _get_array(_get_table(pyproject, "dependency-groups"), SAMPLE_JOB_GROUP)
    _move_requirements(dependencies, job_group, SAMPLE_JOB_DEPENDENCIES)
    _add_missing_requirements(job_group, SAMPLE_JOB_DEPENDENCIES)
    tool = _get_table(pyproject, "tool", super_table=True)
    _merge_requirements(_get_array(_get_table(tool, "uv"), "constraint-dependencies"), SAMPLE_UV_CONSTRAINTS)
    # replays the pre-built outputs of the notebook while its session snapshot is current
    marimo = _get_table(_get_table(tool, "marimo", super_table=True), "runtime")
    marimo["serve_cached_sessions_in_apps"] = True
    _write_toml(pyproject_path, pyproject)

    _set_runtime_config(project_dir, SAMPLE_RUNTIME_CONFIG)
    _append_gitignore(project_dir / ".gitignore", SAMPLE_GITIGNORE_ADDITIONS)


def apply_runtime_base_urls(
    project_dir: Path,
    *,
    api_base_url: str | None = None,
    auth_base_url: str | None = None,
) -> None:
    """Pins the given base URLs under `[runtime]` in the workspace's `.dlt/config.toml`.

    `auth_base_url` is only needed for stacks that split auth onto its own host (local).
    """
    settings = {
        key: value for key, value in (("api_base_url", api_base_url), ("auth_base_url", auth_base_url)) if value
    }
    if settings:
        _set_runtime_config(project_dir, settings)


def apply_dlthub_client_source(project_dir: Path, source: str) -> None:
    """Points the workspace's `dlthub-client` at a local checkout via `[tool.uv.sources]`.

    Added as a direct dependency too: uv only honors a source for a direct dependency.
    """
    source_path = Path(source).expanduser().resolve()
    if not (source_path / "pyproject.toml").exists():
        raise ScaffoldError(strings.ERROR_CLIENT_SOURCE_NOT_FOUND.format(path=source_path))
    pyproject_path = project_dir / "pyproject.toml"
    pyproject = _load_toml(pyproject_path)
    dependencies = _get_array(_get_table(pyproject, "project"), "dependencies")
    if "dlthub-client" not in {_requirement_name(item) for item in dependencies}:
        dependencies.append("dlthub-client")
    sources = _get_table(_get_table(_get_table(pyproject, "tool", super_table=True), "uv"), "sources")
    entry = tomlkit.inline_table()
    entry.update({"path": str(source_path), "editable": True})
    sources["dlthub-client"] = entry
    _write_toml(pyproject_path, pyproject)


def _merge_requirements(requirements: Array, specs: Iterable[str]) -> None:
    """Puts `specs` into `requirements`, in place of those of the same packages."""
    for spec in specs:
        name = _requirement_name(spec)
        same = [index for index, item in enumerate(requirements) if _requirement_name(item) == name]
        if not same:
            requirements.append(spec)
            continue
        for index in reversed(same[1:]):
            del requirements[index]
        requirements[same[0]] = spec


def _move_requirements(source: Array, target: Array, specs: Iterable[str]) -> None:
    """Moves the requirements of the packages in `specs` as they are, so the pins of `dlthub init` stay."""
    names = {_requirement_name(spec) for spec in specs}
    for index in reversed(range(len(source))):
        if _requirement_name(source[index]) in names:
            target.append(str(source[index]))
            del source[index]


def _add_missing_requirements(requirements: Array, specs: Iterable[str]) -> None:
    present = {_requirement_name(item) for item in requirements}
    for spec in specs:
        if _requirement_name(spec) not in present:
            requirements.append(spec)


def _requirement_name(spec: Any) -> str | None:
    try:
        return canonicalize_name(Requirement(str(spec)).name)
    except InvalidRequirement:
        return None


def _set_runtime_config(project_dir: Path, settings: Mapping[str, Any]) -> None:
    config_path = project_dir / ".dlt" / "config.toml"
    config = _load_toml(config_path)
    runtime = _get_table(config, "runtime")
    for key, value in settings.items():
        runtime[key] = value
    _write_toml(config_path, config)


def _append_gitignore(gitignore_path: Path, patterns: Iterable[str]) -> None:
    try:
        existing = gitignore_path.read_text(encoding="utf-8") if gitignore_path.exists() else ""
    except OSError as exc:
        raise ScaffoldError(strings.ERROR_READ_FAILED.format(path=gitignore_path, reason=exc)) from exc
    present = {line.strip() for line in existing.splitlines()}
    missing = [pattern for pattern in patterns if pattern not in present]
    if not missing:
        return
    separator = "" if not existing or existing.endswith("\n") else "\n"
    block = "\n".join([GITIGNORE_MARKER, *missing])
    try:
        gitignore_path.write_text(f"{existing}{separator}\n{block}\n", encoding="utf-8")
    except OSError as exc:
        raise ScaffoldError(strings.ERROR_WRITE_FAILED.format(path=gitignore_path, reason=exc)) from exc


def _get_table(container: TOMLDocument | Table, key: str, *, super_table: bool = False) -> Table:
    table = container.get(key)
    if table is None:
        table = tomlkit.table(is_super_table=super_table)
        container[key] = table
    if not isinstance(table, Table):
        raise ScaffoldError(strings.ERROR_UNEXPECTED_TOML.format(key=key))
    return table


def _get_array(table: Table, key: str) -> Array:
    array = table.get(key)
    if array is None:
        array = tomlkit.array()
        table[key] = array
    if not isinstance(array, Array):
        raise ScaffoldError(strings.ERROR_UNEXPECTED_TOML.format(key=key))
    return array


def _load_toml(path: Path) -> TOMLDocument:
    try:
        return tomlkit.parse(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ScaffoldError(strings.ERROR_READ_FAILED.format(path=path, reason=exc)) from exc
    except tomlkit.exceptions.ParseError as exc:
        raise ScaffoldError(strings.ERROR_PARSE_TOML.format(path=path, reason=exc)) from exc


def _write_toml(path: Path, document: TOMLDocument) -> None:
    try:
        path.write_text(tomlkit.dumps(document), encoding="utf-8")
    except OSError as exc:
        raise ScaffoldError(strings.ERROR_WRITE_FAILED.format(path=path, reason=exc)) from exc

"""Add what the sample code needs to the workspace files that `dlthub init` creates."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from importlib.metadata import requires
from pathlib import Path
from typing import Any

import tomlkit
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version
from tomlkit.items import Array, Table
from tomlkit.toml_document import TOMLDocument

from . import strings
from .errors import ScaffoldError
from .samples import Sample

GITIGNORE_MARKER = "# added by dlthub-start"


def normalize_project_name(name: str) -> str:
    """Normalize a directory name into a valid Python distribution name."""
    normalized = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    return normalized or "dlthub-workspace"


def apply_sample_settings(project_dir: Path, sample: Sample) -> None:
    """Adds the dependencies, settings and ignore rules of `sample` to the workspace."""
    pyproject_path = project_dir / "pyproject.toml"
    pyproject = _load_toml(pyproject_path)
    project = pyproject.get("project")
    if not isinstance(project, Table):
        raise ScaffoldError(strings.ERROR_NO_PROJECT_TABLE.format(path=pyproject_path))
    if sample.min_python is not None:
        _lower_requires_python(project, sample.min_python)
    dependencies = _get_array(project, "dependencies")
    if not sample.keeps_hub_extra:
        _remove_hub_extra(dependencies)
    _remove_requirements(dependencies, sample.removed_dependencies)
    _merge_requirements(dependencies, sample.dependencies)
    _add_missing_requirements(dependencies, sample.missing_dependencies)
    for name, specs in sample.dependency_groups.items():
        group = _get_array(_get_table(pyproject, "dependency-groups"), name)
        _move_requirements(dependencies, group, specs)
        _add_missing_requirements(group, specs)
    for name, packages in sample.moved_dependencies.items():
        _move_requirements(dependencies, _get_array(_get_table(pyproject, "dependency-groups"), name), packages)
    if sample.uv_constraints:
        uv = _get_table(_get_table(pyproject, "tool", super_table=True), "uv")
        _merge_requirements(_get_array(uv, "constraint-dependencies"), sample.uv_constraints)
    if sample.serve_cached_notebooks:
        marimo = _get_table(_get_table(pyproject, "tool", super_table=True), "marimo", super_table=True)
        _get_table(marimo, "runtime")["serve_cached_sessions_in_apps"] = True
    _write_toml(pyproject_path, pyproject)

    if sample.runtime_config:
        _set_runtime_config(project_dir, sample.runtime_config)
    _append_gitignore(project_dir / ".gitignore", sample.gitignore_additions)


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


def _lower_requires_python(project: Table, min_python: str) -> None:
    specifiers = SpecifierSet(str(project.get("requires-python", "")))
    lower = [spec for spec in specifiers if spec.operator == ">="]
    if any(Version(spec.version) > Version(min_python) for spec in lower):
        others = sorted(str(spec) for spec in specifiers if spec not in lower)
        project["requires-python"] = ", ".join([f">={min_python}", *others])


def _remove_hub_extra(requirements: Array) -> None:
    """Removes the `hub` extra of `dlt`, and keeps the `dlthub` package that it installs."""
    for index, item in enumerate(requirements):
        if _requirement_name(item) != "dlt":
            continue
        requirement = Requirement(str(item))
        if "hub" in requirement.extras:
            requirement.extras.remove("hub")
            requirements[index] = str(requirement)
            _add_missing_requirements(requirements, _get_extra_requirements("dlt", "hub", only="dlthub"))
        return


def _get_extra_requirements(package: str, extra: str, *, only: str) -> list[str]:
    """What `extra` of the installed `package` requires of the package `only`, without the marker."""
    found = []
    for spec in requires(package) or []:
        requirement = Requirement(spec)
        if canonicalize_name(requirement.name) != only or requirement.marker is None:
            continue
        if requirement.marker.evaluate({"extra": extra}):
            requirement.marker = None
            found.append(str(requirement))
    return found


def _remove_requirements(requirements: Array, names: Iterable[str]) -> None:
    removed = set(names)
    for index in reversed(range(len(requirements))):
        if _requirement_name(requirements[index]) in removed:
            del requirements[index]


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

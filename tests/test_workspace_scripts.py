import ast
import importlib
import re
import runpy
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, Iterator
from unittest.mock import MagicMock

import dlthub_sdk
import pytest
from dlthub_sdk import JobRunStatus, TriggerStatus

from create_dlthub_workspace.scaffold import SCAFFOLDS_DIR

SCRIPTS = SCAFFOLDS_DIR / "minimal_workspace" / ".scripts"


@pytest.fixture
def scripts(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """The workspace scripts as modules, imported the way `uv run .scripts/<script>.py` finds them."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    # keeps the sample free of __pycache__
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    names = [path.stem for path in SCRIPTS.glob("*.py")]
    yield SimpleNamespace(**{name: importlib.import_module(name) for name in names})
    for name in names:
        sys.modules.pop(name, None)


def _run_as_script(script: Path, argv: list[str], monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as exc_info:
        runpy.run_path(str(script), run_name="__main__")
    return str(exc_info.value.code)


@pytest.mark.parametrize("script", ["show_notebook.py", "serve_headless.py"])
def test_scripts_require_a_job_ref(script: str, monkeypatch: pytest.MonkeyPatch) -> None:
    browser = MagicMock()
    monkeypatch.setattr("webbrowser.open", browser)
    assert "usage" in _run_as_script(SCRIPTS / script, [script], monkeypatch).lower()
    browser.assert_not_called()


def test_scripts_reference_a_deployed_job() -> None:
    deployment = (SCAFFOLDS_DIR / "minimal_workspace" / "__deployment__.py").read_text(encoding="utf-8")
    for script in SCRIPTS.glob("*.py"):
        for name in set(re.findall(r"(?<![\w.])jobs\.([a-z_]+)", script.read_text(encoding="utf-8"))):
            assert name in deployment, f"{script.name} references jobs.{name}, which __deployment__.py does not deploy"


def _imports(tree: ast.Module) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
            yield from (f"{node.module}.{alias.name}" for alias in node.names)


def test_scripts_use_no_private_apis() -> None:
    for script in SCRIPTS.glob("*.py"):
        for name in _imports(ast.parse(script.read_text(encoding="utf-8"))):
            # `_workspace` is the helper next to the scripts
            if name.startswith("_workspace"):
                continue
            private = name.startswith("dlt_runtime") or any(part.startswith("_") for part in name.split("."))
            assert not private, f"{script.name} imports the private {name}"


def _fake_workspace(trigger_result: Any, statuses: list[JobRunStatus], job_url: str | None = "https://app/job") -> Any:
    runs = iter(
        SimpleNamespace(status=status, finished=status in {JobRunStatus.COMPLETED, JobRunStatus.FAILED})
        for status in statuses
    )
    return SimpleNamespace(
        jobs=SimpleNamespace(
            trigger=MagicMock(return_value=(trigger_result,)),
            get_by_ref=MagicMock(return_value=SimpleNamespace(job_url=job_url)),
        ),
        job_runs=SimpleNamespace(get=MagicMock(side_effect=lambda id: next(runs))),
        dashboard_url="https://app.dlthub.com/w/ws-1",
    )


def _triggered(status: TriggerStatus = TriggerStatus.TRIGGERED, reasons: tuple[str, ...] = ()) -> Any:
    return SimpleNamespace(
        status=status, started=status == TriggerStatus.TRIGGERED, job_run_id="run-1", reasons=reasons
    )


def test_serve_waits_until_the_notebook_runs(scripts: SimpleNamespace) -> None:
    workspace = _fake_workspace(_triggered(), [JobRunStatus.PENDING, JobRunStatus.STARTING, JobRunStatus.RUNNING])
    sleeps: list[float] = []

    url = scripts.serve_headless.serve(workspace, "jobs.onboarding_success", sleep=sleeps.append)

    assert url == "https://app/job"
    workspace.jobs.trigger.assert_called_once_with(refs=["jobs.onboarding_success"])
    assert sleeps == [1.0, 1.5]


def test_serve_returns_the_url_of_a_running_notebook(scripts: SimpleNamespace, capsys) -> None:
    workspace = _fake_workspace(_triggered(TriggerStatus.SKIPPED_CONCURRENCY_LIMIT), [])

    assert scripts.serve_headless.serve(workspace, "jobs.onboarding_success") == "https://app/job"
    assert "already running" in capsys.readouterr().out


@pytest.mark.parametrize(
    "result, statuses, job_url, message",
    [
        pytest.param(
            _triggered(TriggerStatus.SKIPPED_MINUTES_LIMIT, ("no credits left",)),
            [],
            "https://app/job",
            "no credits left",
            id="skipped",
        ),
        pytest.param(
            _triggered(), [JobRunStatus.FAILED], "https://app/job", "ended with status failed", id="run-failed"
        ),
        pytest.param(_triggered(), [JobRunStatus.STARTING], "https://app/job", "did not start", id="timeout"),
        pytest.param(_triggered(), [JobRunStatus.RUNNING], None, "has no URL", id="no-url"),
    ],
)
def test_serve_exits_when_the_notebook_does_not_serve(
    scripts: SimpleNamespace, result: Any, statuses: list[JobRunStatus], job_url: str | None, message: str
) -> None:
    workspace = _fake_workspace(result, statuses, job_url)
    with pytest.raises(SystemExit) as exc_info:
        scripts.serve_headless.serve(workspace, "jobs.onboarding_success", timeout=0, sleep=lambda _: None)
    assert message in str(exc_info.value.code)


def test_serve_says_to_deploy_an_unknown_job(scripts: SimpleNamespace) -> None:
    workspace = _fake_workspace(_triggered(), [])
    workspace.jobs.trigger.side_effect = dlthub_sdk.NotFound(MagicMock(), "jobs.onboarding_success")
    with pytest.raises(SystemExit) as exc_info:
        scripts.serve_headless.serve(workspace, "jobs.onboarding_success")
    assert "dlthub deploy" in str(exc_info.value.code)


def test_notebook_url_hides_the_header(scripts: SimpleNamespace) -> None:
    workspace = _fake_workspace(_triggered(), [])
    assert (
        scripts.show_notebook.notebook_url(workspace, "jobs.onboarding_success")
        == "https://app.dlthub.com/w/ws-1/notebooks/jobs.onboarding_success/show?hide_header=true"
    )


@pytest.fixture
def connect(scripts: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """`dlthub_sdk.connect` of the workspace helper, with the settings of a logged-in, connected workspace."""
    helper: ModuleType = scripts._workspace
    config = SimpleNamespace(api_key=None, auth_token="jwt", api_base_url="https://api.dlthub.dev")
    monkeypatch.setattr(helper, "run_context_active", lambda: SimpleNamespace(runtime_config=config))
    monkeypatch.setattr(helper, "get_remote_workspace_id", lambda: "ws-1")
    mock = MagicMock()
    monkeypatch.setattr(helper.dlthub_sdk, "connect", mock)
    monkeypatch.delenv("DLT_RUNTIME_INSECURE", raising=False)
    return mock


def test_connect_workspace_uses_the_workspace_settings(
    scripts: SimpleNamespace, connect: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = scripts._workspace.connect_workspace()

    connect.assert_called_once_with(token="jwt", base_url="https://api.dlthub.dev", verify_ssl=True)
    connect.return_value.workspaces.get.assert_called_once_with(id="ws-1")
    assert workspace is connect.return_value.workspaces.get.return_value

    monkeypatch.setenv("DLT_RUNTIME_INSECURE", "true")
    scripts._workspace.connect_workspace()
    assert connect.call_args.kwargs["verify_ssl"] is False


@pytest.mark.parametrize(
    "attribute, value, message",
    [
        pytest.param(
            "run_context_active",
            lambda: SimpleNamespace(runtime_config=SimpleNamespace()),
            "dlthub login",
            id="no-token",
        ),
        pytest.param("get_remote_workspace_id", lambda: None, "workspace connect", id="no-workspace"),
    ],
)
def test_connect_workspace_says_how_to_log_in_and_connect(
    scripts: SimpleNamespace,
    connect: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
    attribute: str,
    value: Any,
    message: str,
) -> None:
    monkeypatch.setattr(scripts._workspace, attribute, value)
    with pytest.raises(SystemExit) as exc_info:
        scripts._workspace.connect_workspace()
    assert message in str(exc_info.value.code)
    connect.assert_not_called()

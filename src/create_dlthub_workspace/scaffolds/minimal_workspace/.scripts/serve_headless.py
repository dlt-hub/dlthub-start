"""Start a deployed interactive notebook on dltHub and print its URL, without opening a browser.

Deploy the workspace first (`uv run dlthub deploy`). Pass the job ref of the notebook,
e.g. `jobs.onboarding_success`. When the notebook already runs, it prints its URL.

Usage (run from the workspace root so the workspace settings resolve):
    uv run .scripts/serve_headless.py jobs.onboarding_success
"""

import sys
import time
from typing import Any, Callable

import dlthub_sdk
from dlthub_sdk import JobRunStatus, TriggerStatus

STARTUP_TIMEOUT_SECONDS = 300.0
_MAX_POLL_SECONDS = 10.0


def serve(
    workspace: Any,
    ref: str,
    *,
    timeout: float = STARTUP_TIMEOUT_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Starts the job `ref` and returns its URL once its run serves."""
    try:
        result = workspace.jobs.trigger(refs=[ref])[0]
    except dlthub_sdk.NotFound:
        sys.exit(f"{ref} is not deployed. Run `uv run dlthub deploy` first.")
    if result.status == TriggerStatus.SKIPPED_CONCURRENCY_LIMIT:
        print(f"{ref} is already running.")
    elif not result.started:
        sys.exit(f"dltHub did not start {ref} ({result.status}): {'; '.join(result.reasons)}")
    else:
        _wait_until_running(workspace, result.job_run_id, timeout=timeout, sleep=sleep)
    url = workspace.jobs.get_by_ref(ref).job_url
    if not url:
        sys.exit(f"{ref} has no URL. Is it an interactive job?")
    return str(url)


def _wait_until_running(workspace: Any, run_id: str, *, timeout: float, sleep: Callable[[float], None]) -> None:
    # `JobRun.wait()` waits for the run to end, while a notebook serves until it is stopped
    deadline = time.monotonic() + timeout
    delay = 1.0
    while True:
        run = workspace.job_runs.get(id=run_id)
        if run.status == JobRunStatus.RUNNING:
            return
        if run.finished:
            sys.exit(f"The run of the notebook ended with status {run.status} before it started serving.")
        if time.monotonic() >= deadline:
            sys.exit(f"The notebook did not start within {int(timeout)} seconds (status {run.status}).")
        sleep(delay)
        delay = min(delay * 1.5, _MAX_POLL_SECONDS)


def main(argv: list[str]) -> None:
    if not argv:
        sys.exit("usage: uv run .scripts/serve_headless.py <job-ref>   e.g. jobs.onboarding_success")
    from _workspace import connect_workspace

    ref = argv[0]
    print(f"Serving {ref} at {serve(connect_workspace(), ref)}")


if __name__ == "__main__":
    main(sys.argv[1:])

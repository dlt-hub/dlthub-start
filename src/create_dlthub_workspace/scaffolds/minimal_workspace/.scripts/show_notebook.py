"""Open a deployed notebook's read-only "show" page in the dltHub web app.

Opens `{workspace page}/notebooks/{job_ref}/show?hide_header=true` of the workspace this
local workspace is connected to. Pass the job ref as the only argument.

Usage (run from the workspace root so the workspace settings resolve):
    uv run .scripts/show_notebook.py jobs.onboarding_success
"""

import sys
import webbrowser
from typing import Any
from urllib.parse import quote


def notebook_url(workspace: Any, ref: str) -> str:
    # unlike the job page of `Job.job_url`, the notebook page can hide its header
    return f"{workspace.dashboard_url}/notebooks/{quote(ref, safe='')}/show?hide_header=true"


def main(argv: list[str]) -> None:
    if not argv:
        sys.exit("usage: uv run .scripts/show_notebook.py <job-ref>   e.g. jobs.onboarding_success")
    from _workspace import connect_workspace

    url = notebook_url(connect_workspace(), argv[0])
    print(f"Opening {url}")
    webbrowser.open(url)


if __name__ == "__main__":
    main(sys.argv[1:])

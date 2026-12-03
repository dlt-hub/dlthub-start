"""Connect the dltHub SDK to the remote workspace of this local workspace.

The credential, the API URL and the workspace id come from the workspace settings, as
the `dlthub` CLI reads them. Run the scripts from the workspace root.
"""

import os
import sys

import dlthub_sdk
from dlthub_dlt_shim import get_remote_workspace_id, run_context_active


def connect_workspace() -> "dlthub_sdk.Workspace[dlthub_sdk.Sync]":
    config = run_context_active().runtime_config
    token = getattr(config, "api_key", None) or getattr(config, "auth_token", None)
    if not token:
        sys.exit("Not logged in to dltHub. Run `uv run dlthub login`.")
    workspace_id = get_remote_workspace_id()
    if not workspace_id:
        sys.exit("This workspace is not connected to dltHub. Run `uv run dlthub workspace connect playground`.")
    base_url = getattr(config, "api_base_url", None)
    runtime = dlthub_sdk.connect(
        token=str(token),
        **({"base_url": base_url} if base_url else {}),
        verify_ssl=os.environ.get("DLT_RUNTIME_INSECURE", "").strip().lower() not in {"1", "true", "yes"},
    )
    try:
        return runtime.workspaces.get(id=str(workspace_id))
    except dlthub_sdk.NotAuthenticated:
        sys.exit("Your dltHub login has expired. Run `uv run dlthub login`.")

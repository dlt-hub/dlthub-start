"""Project-wide constants for the `dlthub-start` CLI."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version

DISTRIBUTION_NAME = "dlthub-start"

try:
    VERSION = version(DISTRIBUTION_NAME)
except PackageNotFoundError:
    VERSION = "0.0.0+unknown"

POSTHOG_HOST = "https://eu.i.posthog.com"

GITHUB_ORG = "dlt-hub"
HARNESS_REPO_NAME = "dlthub-ai-harness"

# dltHub brand palette; rich styles across the CLI reference these.
COLOR_CYAN = "#59C1D5"
COLOR_LIME = "#C6D300"
COLOR_AMBER = "#E0A500"

# The coding agents of the one-shot toolkit, offered by the agent picker when dlt cannot pick one.
AGENTS = ("claude", "codex", "cursor", "cortex")

# The CLI of each agent that dlthub-start can launch; each takes the first prompt as its last argument.
AGENT_LAUNCH_COMMANDS = {
    "claude": ("claude",),
    "codex": ("codex",),
    "cortex": ("cortex",),
}

# Name of the platform workspace the first pipeline run binds the project to.
# A binding only (no destination) — the warehouse still comes from the profile.
# Adjust here to rename it everywhere (CLI command + user-facing messages).
PLAYGROUND_WORKSPACE = "playground"

# Toolkit of the AI harness with the skill that deploys and runs the sample pipeline.
ONE_SHOT_TOOLKIT = "one-shot"

# What the vendored sample code needs on top of the workspace that `dlthub init` creates.
# marimo is pinned to the `marimo_version` of the notebook's session snapshot: the deployed
# notebook replays its pre-built outputs only on that version.
SAMPLE_DEPENDENCIES = (
    "marimo==0.25.1",
    "anywidget>=0.11.0",
    "pandas",
    "numpy",
)
# Added only when `dlthub init` left them out, so its pins stay: it leaves out dlthub-client for Cortex Code,
# while the sample needs it with every agent (the `dlthub` commands of the platform and `dlthub_sdk`).
SAMPLE_MISSING_DEPENDENCIES = ("dlthub-client>=0.33.1",)
# What the `playground` destination needs. The platform installs this dependency group for the jobs that
# name it in `require`, `uv sync` skips it.
SAMPLE_JOB_GROUP = "playground"
SAMPLE_JOB_DEPENDENCIES = ("deltalake>=0.25.1", "s3fs>=2022.4.0")
# deltalake 1.6.1 and loro 1.19.0 ship no Windows wheel.
SAMPLE_UV_CONSTRAINTS = ("deltalake<1.6.1", "loro<1.19.0")
# Retries for the rate limits of the sample REST API.
SAMPLE_RUNTIME_CONFIG: dict[str, int | float] = {
    "request_max_attempts": 10,
    "request_backoff_factor": 1.5,
    "request_timeout": 120,
    "request_max_retry_delay": 60,
}
# `dlthub init` ignores `__marimo__/`, which would leave the snapshot out of the deployment.
SAMPLE_GITIGNORE_ADDITIONS = ("!notebooks/onboarding_success/__marimo__/",)


@dataclass(frozen=True)
class RecommendedPath:
    """The path we recommend new users follow. Also the path `--setup-only` runs."""

    scaffold: str
    install_uv: bool
    agent: str


RECOMMENDED = RecommendedPath(
    scaffold="minimal_workspace",
    install_uv=True,
    agent="claude",
)

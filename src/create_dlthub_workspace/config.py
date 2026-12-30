"""Project-wide constants for the `dlthub-start` CLI."""

from __future__ import annotations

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

# The coding agents that `dlthub init` can set up and their product names.
AGENT_LABELS = {
    "claude": "Claude Code",
    "codex": "Codex",
    "cursor": "Cursor",
    "cortex": "Cortex Code",
}
AGENTS = tuple(AGENT_LABELS)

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

RECOMMENDED_INSTALL_UV = True

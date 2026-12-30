"""The bundled samples and what each of them needs on top of the workspace that `dlthub init` creates."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from . import strings
from .config import AGENTS


@dataclass(frozen=True)
class Sample:
    scaffold: str
    """Folder in `scaffolds/` with the sample code."""
    toolkit: str
    """Toolkit of the AI harness whose entry skill the coding agent starts with."""
    agents: tuple[str, ...]
    """The coding agents that the toolkit supports, in the order of the agent picker."""
    recommended_agent: str
    platform: str
    """Where the jobs run, as the agent picker names it."""
    connects_playground: bool
    """Whether to log in to dltHub and connect the playground workspace."""
    launch_plan: str
    handoff_prompt: str
    next_steps: tuple[tuple[str, str | None], ...]
    created_tree: tuple[str, ...]
    min_python: str | None = None
    """Python that the workspace must support, also when `dlthub init` asks for a newer one."""
    keeps_hub_extra: bool = True
    """Whether `dlt` keeps its `hub` extra, which installs dlthub-client."""
    dependencies: tuple[str, ...] = ()
    """Replace the requirements that `dlthub init` writes for the same packages."""
    missing_dependencies: tuple[str, ...] = ()
    """Added only when `dlthub init` left them out, so its pins stay."""
    removed_dependencies: tuple[str, ...] = ()
    """Names of the packages to remove from what `dlthub init` writes."""
    dependency_groups: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Requirements by dependency group. They leave the main dependencies, and the pins of `dlthub init` stay."""
    moved_dependencies: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Names of the packages to move to a dependency group, when `dlthub init` writes them."""
    uv_constraints: tuple[str, ...] = ()
    runtime_config: Mapping[str, int | float] = field(default_factory=dict)
    serve_cached_notebooks: bool = False
    """Whether marimo replays the pre-built outputs of a notebook while its session snapshot is current."""
    gitignore_additions: tuple[str, ...] = ()


SAMPLE_SHOP = Sample(
    scaffold="minimal_workspace",
    toolkit="one-shot",
    agents=AGENTS,
    recommended_agent="claude",
    platform="dltHub platform",
    connects_playground=True,
    launch_plan=strings.MSG_LAUNCH_PLAN,
    handoff_prompt=strings.CMD_DEPLOY_RUN_HANDOFF_PROMPT,
    next_steps=(
        (strings.STEPS_LABEL_RUN_SAMPLE_SHOP, strings.CMD_DLTHUB_RUN_SAMPLE_SHOP),
        (strings.STEPS_LABEL_VIEW_SAMPLE_SHOP_RUNS, strings.CMD_DLTHUB_JOB_RUNS_SHOW_SAMPLE_SHOP),
        (strings.STEPS_LABEL_EDIT_PIPELINE, None),
    ),
    created_tree=("pyproject.toml", "pipeline.py", "__deployment__.py", "notebooks/", ".dlt/", "README.md"),
    # marimo is pinned to the `marimo_version` of the notebook's session snapshot: the deployed
    # notebook replays its pre-built outputs only on that version.
    dependencies=("marimo==0.25.1", "anywidget>=0.11.0", "pandas", "numpy"),
    # `dlthub init` leaves dlthub-client out for Cortex Code, while the sample needs it with every agent
    # (the `dlthub` commands of the platform and `dlthub_sdk`).
    missing_dependencies=("dlthub-client>=0.33.1",),
    # What the `playground` destination needs. The platform installs this group for the jobs that name it
    # in `require`, `uv sync` skips it.
    dependency_groups={"playground": ("deltalake>=0.25.1", "s3fs>=2022.4.0")},
    # deltalake 1.6.1 and loro 1.19.0 ship no Windows wheel.
    uv_constraints=("deltalake<1.6.1", "loro<1.19.0"),
    # Retries for the rate limits of the sample REST API.
    runtime_config={
        "request_max_attempts": 10,
        "request_backoff_factor": 1.5,
        "request_timeout": 120,
        "request_max_retry_delay": 60,
    },
    serve_cached_notebooks=True,
    # `dlthub init` ignores `__marimo__/`, which would leave the snapshot out of the deployment.
    gitignore_additions=("!notebooks/onboarding_success/__marimo__/",),
)
"""Runs on the dltHub platform. Created by default."""

SNOWFLAKE_JAFFLE_SHOP = Sample(
    scaffold="snowflake_workspace",
    toolkit="snowflake-platform",
    agents=("cortex", "claude"),
    recommended_agent="cortex",
    platform="dltHub on Snowflake",
    connects_playground=False,
    launch_plan=strings.MSG_LAUNCH_PLAN_SNOWFLAKE,
    handoff_prompt=strings.CMD_SNOWFLAKE_HANDOFF_PROMPT,
    next_steps=(
        (strings.STEPS_LABEL_RUN_JAFFLE_SHOP_LOCALLY, strings.CMD_DLTHUB_LOCAL_RUN_JAFFLE_SHOP),
        (strings.STEPS_LABEL_DEPLOY_TO_SNOWFLAKE, None),
    ),
    created_tree=(
        "pyproject.toml",
        "ingestion.py",
        "transformations/",
        "pipelines.py",
        "__deployment__.py",
        ".dlt/",
        "README.md",
    ),
    # the jobs run in an image with Python 3.12
    min_python="3.12",
    # dlthub-snowflake replaces dlthub-client. Each of its releases limits the dlt versions that it works
    # with, so uv picks the one for the dlt that `dlthub init` pins.
    keeps_hub_extra=False,
    missing_dependencies=("dlthub-snowflake",),
    removed_dependencies=("dlthub-client", "s3fs"),
    # `uv sync` installs `dev`, with what the MCP server of the coding agent needs, and skips `interactive`
    moved_dependencies={
        "dev": ("fastmcp",),
        "interactive": ("ibis-framework", "marimo", "mowidgets", "pydbml"),
    },
)
"""Runs in the Snowflake account of the user. Created with `--snowflake`."""

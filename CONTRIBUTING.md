# Contributing to dlthub-start

## Setup

```bash
make dev
uv run dlthub-start --help
```

## Checks

```bash
make fl                 # format + lint-fix
make lint               # ruff + mypy (no writes)
make test               # unit tests
make test-integration   # e2e: the real dlthub init, the AI harness and uv sync (needs network)
make ci                 # everything CI runs
```

## Layout

- `src/create_dlthub_workspace/` — the CLI. `cli.py` runs the steps; `dlthub.py` builds the `dlthub` commands, runs
  them and reads the installed entry skill back from `.dlt/.toolkits`; `project_metadata.py` adds what the sample needs
  to the files that `dlthub init` writes; `scaffold.py` picks the target directory and copies the sample; `uv.py` runs
  uv.
- `src/create_dlthub_workspace/scaffolds/minimal_workspace/` — the default sample: the pipeline, the deployment module,
  the onboarding notebook with its marimo session snapshot, and `.scripts/`, which use the `dlthub_sdk`.
- `src/create_dlthub_workspace/scaffolds/snowflake_workspace/` — the sample of `--snowflake`: the jobs, the star schema
  and the `dev` and `prod` profiles.
- `src/create_dlthub_workspace/samples.py` — the settings of each sample: its toolkit, coding agents, dependencies and
  hand-off prompt.
- `tests/` — fast unit tests. `tests_integration/` — slow end-to-end tests that run the real `dlthub init` of the
  installed dlt, fetch the AI harness and run `uv sync`, each in a scratch home directory.

dlthub-start bundles no workspace files and no skills. `dlthub init` writes `pyproject.toml`, `.gitignore` and `.dlt/`,
and the AI harness the skills, rules and MCP server of the coding agent, so a change to those belongs in dlt or in
[dlt-hub/dlthub-ai-harness](https://github.com/dlt-hub/dlthub-ai-harness), not here. What the sample needs on top of
them lives in `samples.py`.

## The samples

- When you change the notebook and re-export its session snapshot
  (`notebooks/onboarding_success/__marimo__/session/`), move the `marimo==` pin of `SAMPLE_SHOP` to the
  snapshot's `marimo_version`. The deployed notebook replays its pre-built outputs only on that version, and
  `tests/test_notebook.py` checks they match.
- `.scripts/` run inside the workspace with `uv run`. Keep them on the `dlthub_sdk` and the `dlthub` CLI; the one-shot
  skill of the AI harness calls them by name.
- The code of `snowflake_workspace` comes from the example workspace of the dltHub on Snowflake starter. Change it
  there first, then copy it.
- `dlthub-snowflake` supports only the dlt minor versions that it was tested with. When a new dlt minor comes out,
  `--snowflake` fails in `uv sync` until a `dlthub-snowflake` for it is released.

## Testing toolkit changes

The `one-shot` toolkit and the `init` toolkit come from the
[dltHub AI harness](https://github.com/dlt-hub/dlthub-ai-harness). To try changes to them before they are released,
point `dlthub-start` at a checkout:

```bash
make workspace HARNESS_LOCATION=../dlthub-ai-workbench ARGS="--agent claude"
uv run dlthub-start /tmp/ws --agent claude --setup-only --harness-location ../dlthub-ai-workbench
```

After `dlthub init`, it runs `dlthub ai init --location <checkout> --overwrite`, which installs the `init` toolkit
from the checkout and records it in the workspace's `.dlt/.toolkits`, so `dlthub ai toolkit install` and every later
toolkit command in that workspace use the checkout too. A local path is read as it is, with uncommitted changes; a git
URL takes `--harness-branch`. `dlthub init` itself always fetches the released harness first, so it needs network.

The integration tests take the same checkout from an environment variable. The Cortex Code case runs only with it, until
the released harness has the `one-shot` toolkit for Cortex Code:

```bash
DLTHUB_START_HARNESS_LOCATION=$(realpath ../dlthub-ai-workbench) make test-integration
```

## Testing another dlt

`dlthub-start` depends on `dlt>=1.33.0`, the first dlt whose `dlthub init` sets up the coding agent. To run against a
local dlt checkout, install it into a separate environment:

```bash
uv venv /tmp/dlthub-start-venv
uv pip install --python /tmp/dlthub-start-venv/bin/python -e . /path/to/dlt
/tmp/dlthub-start-venv/bin/dlthub-start /tmp/ws --agent claude --setup-only
```

A dlt installed from a path or git is reproduced in the workspace's `[tool.uv.sources]`, so `uv sync` there installs
the same dlt.

## Hidden testing shortcuts

`--setup-only` and `--scaffold-only` cut the guided setup short and are absent from `--help`. Both skip login, the
playground connection and the agent hand-off; when dlt cannot pick the agent, both use `claude`, or `cortex` with
`--snowflake`. `--setup-only` still
installs the dependencies; `--scaffold-only` stops before `uv sync`.

```bash
uv run dlthub-start my-workspace --agent claude --setup-only
```

`make workspace` recreates `examples/my-workspace` (it pre-deletes that directory) and runs the full interactive flow;
pass `WORKSPACE_DIR=examples/my-demo` or `ARGS="--agent codex"` to change it.

### Testing against dev/local runtime stacks

`make workspace` targets prod. To create a throwaway workspace pointed at a non-prod runtime instead:

| Target | Stack | Notes |
|---|---|---|
| `make workspace-dev` | `api.dlthub.dev` | |
| `make workspace-local` | `api.dlthub.test` (+ `auth.dlthub.test`) | skips TLS verify (mkcert CA isn't in Python's bundle) |
| `make workspace-stage` | `api.dlthub.net` | |

They pin the stack's `api_base_url` (and, for local, `auth_base_url`) into the workspace's `.dlt/config.toml` with the
CLI's `--api-base-url` / `--auth-base-url` flags. Set `DLTHUB_CLIENT_SOURCE=/path/to/runtime/clients/cli` to install
`dlthub-client` from a local checkout (editable, via `--dlthub-client-source`) when the API is ahead of the released
client.

When running `dlthub` commands **by hand** in a local workspace, set `DLT_RUNTIME_INSECURE=true` (the mkcert cert isn't
in Python's trust bundle), e.g. `DLT_RUNTIME_INSECURE=true uv run dlthub login`. Browser login against the local stack
also needs the runtime's mock host resolvable — add `127.0.0.1 dev-mock-services` to `/etc/hosts`.

## Telemetry

The CLI sends one anonymous usage event per run to PostHog's capture API, with a plain HTTP request. Users opt out with
`--no-telemetry`, `DLTHUB_START_TELEMETRY=0`, or `DO_NOT_TRACK=1`. A dlt opt-out (`runtime.dlthub_telemetry = false`)
is resolved by dlt from its usual config and environment, and is honored. The first three also set
`RUNTIME__DLTHUB_TELEMETRY=false` for the `dlthub` commands the CLI runs. The device id is dlt's anonymous id.

Each event carries the dlt version, the coding agent and, on a failed `dlthub` command, the step that failed (`init` or
`toolkit install`).

For development and testing, three environment variables override the defaults:

| Variable | Effect |
|---|---|
| `DLTHUB_START_TELEMETRY` | Force telemetry on (`1`/`true`/`yes`/`on`) or off (any other value). |
| `DLTHUB_START_POSTHOG_KEY` | Override the bundled PostHog project key. |
| `DLTHUB_START_POSTHOG_HOST` | Override the PostHog host (default `https://eu.i.posthog.com`). |

Released builds bake the project key into a gitignored `_telemetry_key.py`; a dev checkout has no key, so telemetry
stays disabled until you set `DLTHUB_START_POSTHOG_KEY`. To exercise the full path against a throwaway PostHog project:

```bash
DLTHUB_START_TELEMETRY=1 \
DLTHUB_START_POSTHOG_KEY=phc_your_test_key \
DLTHUB_START_POSTHOG_HOST=https://eu.i.posthog.com \
  uv run dlthub-start my-workspace --agent claude --setup-only
```

For releases, put the real key in a gitignored `.make.env` (`DLTHUB_START_POSTHOG_KEY=phc_…`); the Makefile loads it
into `uv build`, and `make publish` refuses to run without it.

## Releasing

See Releasing in [README.md](README.md). There is no changelog file: write pull request titles as Conventional
Commits, they are the lines of the release notes.

## Commits

Commit messages are one line, as Conventional Commits, without a body or footers. When you squash-merge a pull request,
delete the commit messages that GitHub fills in, so only the title stays. See `.claude/rules/git-github.md`.

## Code style

Write self-explanatory code. Do not add comments that narrate what the code does; reserve comments for the non-obvious
*why*. See `.claude/rules/` and the `comment-style` skill.

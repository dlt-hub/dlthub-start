# dlthub-start (beta)

Create a ready-to-run [dltHub](https://dlthub.com) workspace with a sample pipeline and hand off to your coding agent,
which deploys and runs it on dltHub.

## Quickstart

`uvx` is the recommended way to run the CLI. Run it from inside an empty project directory, so the skills, rules and
MCP server of your coding agent land at the **project root**, where your agent runs:

```bash
mkdir my-workspace && cd my-workspace
uvx dlthub-start@latest
```

No `uv`? Install the CLI with pip (into your current Python environment) and run it directly:

```bash
pip install dlthub-start
dlthub-start
```

## What it runs

1. Checks for `uv` and offers to install it when it is missing.
2. `dlthub init --agent` from the dlt that `dlthub-start` depends on. It creates the workspace files (`pyproject.toml`,
   `.gitignore`, `.dlt/`) and sets up your coding agent. dlt picks the agent: the one whose session runs the command,
   else the one installed for your user. When it finds none, or more than one, `dlthub-start` asks you to choose, or
   fails without a terminal so the calling agent can pass `--agent`. The sample supports Claude Code, Codex, Cursor
   and Cortex Code.
3. `dlthub ai toolkit install one-shot`: the skill that deploys and runs the sample, for the agent that `dlthub init`
   set up.
4. Copies the sample code into the workspace: `pipeline.py` (a REST API pipeline loading a sample online shop),
   `__deployment__.py`, an onboarding notebook and `.scripts/`. Then adds what the sample needs on top of the generated
   files: its dependencies (with `marimo` pinned to the notebook's pre-built outputs), the retries for the rate limits
   of the sample API, and a `.gitignore` rule that deploys the notebook's session snapshot.
5. `uv sync`.
6. `dlthub login` and `dlthub workspace connect playground`.
7. Asks whether to launch your agent in the workspace, seeded with a prompt to deploy and run the sample pipeline:
   `claude`, `codex` or `cortex`, when its CLI is on your PATH. Decline, or use Cursor, and it prints that prompt and
   copies it to your clipboard.
   If login or connecting fails, the prompt asks the agent to fix that first.

The workspace files, the dependencies and the agent setup all come from dlt and the
[dltHub AI harness](https://github.com/dlt-hub/dlthub-ai-harness), so they are always current. `dlthub-start` bundles
only the sample code.

## Usage

```bash
uvx dlthub-start@latest [project-dir] [options]
```

Initializes a workspace **in place** when the target is empty: the current directory by default, or `project-dir` if
given. A non-empty target never fails — the CLI creates the workspace in a free directory instead and tells you where
it landed. With no argument it nests a `playground` subdirectory (then `playground-1`, `playground-2`, …); an explicit
`project-dir` that's occupied falls back to `<project-dir>-1`, `<project-dir>-2`, …. Existing contents are left
untouched. A directory holding only editor/OS files (`.idea`, `.vscode`, `.DS_Store`), tool caches and a bare `.git`
still counts as empty.

| Option | Effect |
| --- | --- |
| `--agent NAME` | Coding agent to set up: `claude`, `codex`, `cursor` or `cortex`. dlt detects it when omitted. |
| `--snowflake` | Private Preview. Create a workspace whose jobs run in your Snowflake account, see [Snowflake](#snowflake). |
| `--verbose`, `-v` | Stream the output of `dlthub` and `uv`. |
| `--no-telemetry` | Disable usage telemetry for this run, also in the `dlthub` commands it runs. |
| `--api-base-url URL`, `--auth-base-url URL` | Point the workspace at a non-prod dltHub runtime. |
| `--dlthub-client-source PATH` | Install `dlthub-client` in the workspace from a local checkout. |
| `--harness-location LOCATION`, `--harness-branch BRANCH` | Install the toolkits from another dltHub AI harness, for example a checkout. |

```bash
uvx dlthub-start@latest                  # interactive setup in the current (empty) directory — recommended
uvx dlthub-start@latest --agent codex    # name the coding agent instead of detecting it
uvx dlthub-start@latest my-workspace     # create and initialize a subdirectory
uvx dlthub-start@latest --snowflake      # jobs that run in your Snowflake account
```

If you pass a target directory, the agent files live one level down, so launch your coding agent from *inside* it.

## Snowflake

`--snowflake` creates a workspace whose jobs run in your Snowflake account instead of on the dltHub platform. dltHub on
Snowflake is in Private Preview: contact dltHub for access. The steps are the same, with these differences:

- The sample loads the public Jaffle Shop API and builds a small star schema. Its `dev` profile uses DuckDB, so the
  jobs run on your machine without credentials: `uv run dlthub local run load_jaffle_shop`.
- The workspace depends on `dlthub-snowflake` instead of `dlthub-client`.
- It installs the `snowflake-platform` toolkit, which supports Cortex Code and Claude Code.
- There is no dltHub login and no playground workspace. The hand-off prompt asks whether your Snowflake admin has
  installed the dltHub app and set up its `prod` environment. If not, the agent starts with the admin setup, else with
  the deployment.

## Running from a coding agent

A coding agent can run `uvx dlthub-start@latest` itself. Without a terminal, `dlthub-start` asks nothing:

- dlt picks the agent whose session runs the command. When it cannot, the run stops and says which `--agent` to pass.
- A missing `uv` is installed with the official installer.
- `dlthub login` opens the browser on this machine, or prints a device code to pass on to you when no browser can
  reach it. `dlthub workspace connect` fails instead of showing its picker.
- The run ends by printing the hand-off prompt for the calling agent to follow, with the error when login or
  connecting failed.

## dlt versions

`dlthub-start` needs dlt 1.33.0 or newer, the first dlt whose `dlthub init` sets up the coding agent. The workspace
depends on the same dlt that `dlthub-start` runs with.

## Generated workspace

```text
.
|-- pyproject.toml          # dlthub init, plus the sample's dependencies
|-- pipeline.py
|-- __deployment__.py
|-- notebooks/
|-- .scripts/
|-- README.md
|-- .dlt/                   # dlthub init
|-- .mcp.json               # your agent's MCP server (per agent)
`-- .claude/                # your agent's skills and rules (.cursor/, .agents/ for codex, .cortex/ and CORTEX.md for cortex)
```

## Next steps

From the workspace root:

```bash
uv run dlthub run load_sample_shop
uv run dlthub job runs show pipeline.load_sample_shop
```

## Troubleshooting

`uvx: command not found`

Install the CLI with `pip install dlthub-start` and run `dlthub-start` instead. The CLI still offers to install `uv`
before installing the workspace dependencies.

`My workspace landed in a playground / -1 subdirectory`

That's expected when the target wasn't empty: rather than refuse, the CLI creates the workspace in a free directory and
prints where it went. Pass an explicit empty target, or run from an empty directory.

`dlt could not pick your coding agent`

dlt found no coding agent, or more than one. Pick one in the prompt, or pass `--agent`.

A `dlthub` step or `uv sync` fails

Re-run with `--verbose` to see their output. If the toolkit install failed, the workspace exists: finish it with
`uv run dlthub ai toolkit install one-shot` inside it.

## Telemetry

`dlthub-start` sends anonymous usage events so we can improve our onboarding and refine the user experience.

No personal data is collected, no workspace is ever sent.

Telemetry is controlled by the following, in order of precedence:

1. the `--no-telemetry` flag,
2. `DLTHUB_START_TELEMETRY=0` (or `false`/`off`),
3. `DO_NOT_TRACK=1`,
4. an existing dlt opt-out (`~/.dlt/config.toml` `[runtime] dlthub_telemetry = false`,
   or `RUNTIME__DLTHUB_TELEMETRY=false`).

The first three also turn dlt's telemetry off in the `dlthub` commands that `dlthub-start` runs, for this run only.

## Development

```bash
make dev      # install dev dependencies
make fl       # format + lint-fix
make test     # unit tests
make ci       # full local CI
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Releasing

You run two `make` targets on your machine. In between, GitHub creates the tag and the release when you merge.

```bash
# on your machine, on a clean devel that matches origin/devel, logged in with gh
make prepare-release              # LEVEL=minor or LEVEL=major for a bigger bump
# review and merge the release pull request on GitHub, then
git fetch --tags && git checkout vX.Y.Z
make publish                      # needs the PostHog key in .make.env, see CONTRIBUTING.md
```

1. `make prepare-release` (your machine) works out the new version with `uv version --bump --dry-run`, checks that
   neither its tag nor its release branch exists and no release pull request is open, and shows the commits since the
   last release, stopping when there are none. After you confirm, it bumps the version with `uv version --bump`, commits
   `chore: bump version to X.Y.Z` on a new branch `chore/release-vX.Y.Z`, pushes it and opens a pull request labelled
   `release`, which starts CI. You stay on the release branch, also when a step fails.
2. You merge the pull request when CI passes. The `release` workflow (GitHub) tags the merge commit `vX.Y.Z` and
   creates the GitHub release.
3. `make publish` (your machine) uploads the tagged version to PyPI.

There is no changelog file. GitHub generates the release notes from the titles of the pull requests merged since the
last release, so write those titles as [Conventional Commits](https://www.conventionalcommits.org/).

---
name: repo-rules
description: Project-wide rules for the dlthub-start repo. ALWAYS read before modifying any file in this codebase.
---

# Repo rules

Read these before editing anything in this repo.

## 1. Only the sample code is bundled

`src/create_dlthub_workspace/scaffolds/` holds the sample code that dlthub-start
copies into the workspace. Nothing else.

- `minimal_workspace/`, the default: `pipeline.py`, `__deployment__.py`,
  `README.md`, the onboarding notebook (with its marimo session snapshot) and
  `.scripts/`.
- `snowflake_workspace/`, for `--snowflake`: `ingestion.py`, `transformations/`,
  `pipelines.py`, `__deployment__.py`, `README.md`, and the profiles of the
  sample, `.dlt/dev.config.toml` and `.dlt/prod.config.toml`.

The workspace files (`pyproject.toml`, `.gitignore`, `.dlt/config.toml` and the
rest of `.dlt/`) come from `dlthub init` of the installed dlt, and the skills,
rules and MCP server of the coding agent come from the AI harness
(`dlthub init --agent`, then `dlthub ai toolkit install <toolkit>`). Never add
those files to a scaffold. A change to them belongs in dlt or in
`dlt-hub/dlthub-ai-harness`.

What a sample needs on top of the generated workspace (toolkit, dependencies,
the marimo pin, uv constraints, runtime settings, ignore rules) lives in its
`Sample` in `samples.py` and is applied by `apply_sample_settings` in
`project_metadata.py`.

## 2. Use public dlt and dlthub APIs

Drive dlt through the `dlthub` CLI and the workspace scripts through the
`dlthub_sdk`. Don't import private modules (`dlt._workspace`, `dlt_runtime`,
`dlthub_sdk._*`); when a CLI step fails in a known way, handle the failure
instead of calling the internal function. `tests/test_workspace_scripts.py`
guards the scripts.

## 3. The marimo pin follows the notebook snapshot

The onboarding notebook replays its pre-built outputs only on the marimo version
recorded in its session snapshot. When you re-export the snapshot, move the
`marimo==` pin of `SAMPLE_SHOP` with it; `tests/test_notebook.py` checks
that they match.

## 4. Commits and pull requests

See `.claude/rules/git-github.md`. Commit messages are one line, without a body.

## 5. Releasing

See `.claude/rules/releasing.md`. There is no changelog file.

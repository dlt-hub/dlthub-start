# Git and GitHub

For every `git` and `gh` command, commit message and pull request in this repo. These rules come from the dlt repo and
override the defaults of the coding agent.

## Commit messages

```
{type}: short imperative subject
{type}({scope}): short imperative subject
```

- **One line only.** No body, not even for a big change: explain it in the pull request description
- Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`. The scope is optional: `cli`, `dlthub`, `sample`,
  `scripts`, `telemetry`
- The subject starts in lowercase, is imperative and has no period at the end
- No footers: no `Co-Authored-By`, no "Generated with ...". No emojis
- No references to the task or the caller ("as discussed", "per review feedback")
- Too big for one line? Split the commit

```bash
git commit -m "fix(cli): hand the whole prompt to an agent that starts through a .cmd launcher"
```

Check it with `git log -1 --format=%B`: it prints one line.

## When to commit and push

- Commit only when the user asks. A finished task or "looks good" is not a request to commit
- Push only when the user asks
- Force-push only a feature branch, only when the user asked for a rebase, and only with `--force-with-lease`
- Never amend a pushed commit without being asked, and never skip hooks
- Never stage secrets: `.env`, `.make.env`, `*secrets.toml`, credentials

## Branches

- Branch from `devel`: `{type}/short-description`, lowercase with dashes
- Never commit to `devel`

## Pull requests

- They target `devel`. Never merge one
- The title follows [releasing.md](releasing.md): it becomes a line of the release notes
- Keep the description short and use the sections of `.github/PULL_REQUEST_TEMPLATE.md`. Say why the change is needed
  and what the user sees. Leave out how the code works, performance numbers and the review history
- When the code changes, rewrite the lines that are no longer true. Do not append
- `dlthub-start` is public: never name or link private repositories, issues or accounts
- The squash commit is the pull request title and nothing else. GitHub fills in the messages of all commits: tell the
  user to delete them

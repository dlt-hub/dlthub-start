---
paths:
  - "**/*.py"
---

# Docstring rules

- DO NOT state the obvious, do not document your thought process

Google style docstrings throughout. `dlthub-start` is a CLI without a public Python API, so the short form is the default. See also the `comment-style` skill.

## Short form (default)
Description only, no Args/Returns. One line saying what the function does or returns.

```python
def init_step(name: str, agent: str | None) -> DlthubStep:
    """`dlthub init` that sets up `agent`, or the coding agent that dlt detects when `None`."""
```

## Full form
Only when the signature and one line don't tell the caller enough. Full Google style with Args, Returns, Raises. Describe WHAT the function does and its output, never HOW it works internally.

```python
def run_uv_sync(uv_executable: str, project_dir: Path, *, verbose: bool = False) -> None:
    """Installs the workspace dependencies with `uv sync`.

    Args:
        uv_executable (str): The uv executable to run.
        project_dir (Path): The workspace that holds the dependency file.
        verbose (bool): Show uv's output live instead of capturing it.

    Raises:
        UvError: If uv cannot start or `uv sync` fails. The message carries uv's output.
    """
```

- Args use `name (Type):` format
- Args descriptions are short -- one line unless truly complex
- Use `Yields:` for generators, `Returns:` for regular functions
- `Raises:` only for exceptions the caller should handle
- `Example:` section is optional, add only when usage is non-obvious

## Field and constant docstrings
Inline triple-quoted string on the NEXT line after the field or module constant.

```python
@dataclass(frozen=True)
class EntrySkill:
    path: Path
    """Folder of the skill, relative to the workspace."""

ONE_SHOT_TOOLKIT = "one-shot"
"""Toolkit of the AI harness with the skill that deploys and runs the sample pipeline."""
```

- Only document fields where the name + type aren't self-explanatory
- Keep to one line when possible

## Inline formatting
Docstrings are rendered as Markdown by most editors. Use only these:
- Single backticks for parameter names, values, types, paths, commands: `name`, `True`, `None`, `uv sync`
- **bold** for emphasis on key terms
- `Note:` or `Warning:` prefixes for callouts in prose

Do NOT use:
- Double backticks ``like this`` (reStructuredText literal)
- `:param:`, `:type:`, `:returns:`, `:rtype:` (Sphinx field list)
- `.. directive::` blocks (reST directives)

## Anti-patterns -- NEVER do these
- Do not explain HOW the code works, only WHAT it does and its output
- Do not state the obvious (`"""Returns the name"""` on `get_name`)
- Do not add docstrings to code you did not change
- Do not use restructured text/sphinx formatting (see Inline formatting above)

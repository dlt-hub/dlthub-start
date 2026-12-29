"""Command-line entrypoint for the `dlthub-start` CLI."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from . import strings, telemetry
from .config import (
    AGENT_LABELS,
    AGENT_LAUNCH_COMMANDS,
    AGENTS,
    DISTRIBUTION_NAME,
    PLAYGROUND_WORKSPACE,
    RECOMMENDED_INSTALL_UV,
)
from .display import (
    console,
    copy_to_clipboard,
    err_console,
    print_agent_not_selected,
    print_banner,
    print_command_failed,
    print_created_tree,
    print_dir_not_empty,
    print_error,
    print_launch_plan,
    print_next_steps,
    print_verbatim,
    substep,
    substep_detail,
)
from .dlthub import (
    DlthubStep,
    EntrySkill,
    build_env,
    get_dlthub_command,
    get_dlt_version,
    harness_step,
    init_step,
    raise_on_failure,
    read_installed_agent,
    read_installed_entry_skill,
    run_step,
    toolkit_step,
)
from .errors import AgentNotSelectedError, DlthubCommandError, UvError, WorkspaceDirectoryNotEmptyError, WorkspaceError
from .project_metadata import (
    apply_dlthub_client_source,
    apply_runtime_base_urls,
    apply_sample_settings,
    normalize_project_name,
)
from .prompts import choose_agent, confirm, stdin_is_interactive
from .samples import SAMPLE_SHOP, SNOWFLAKE_JAFFLE_SHOP, Sample
from .scaffold import copy_sample_code, resolve_workspace_target, validate_scaffold_name, validate_target_dir
from .uv import execute_uv_install, find_uv, run_uv_sync, run_workspace_dlthub


def _ensure_utf8_io_on_windows() -> None:
    """Force UTF-8 on stdio when running on Windows.

    The banner uses full-block characters (`█`, U+2588) that can't be encoded
    by Windows' default cp1252 codec. This bites in two places: legacy
    cmd.exe terminals, and when stdout is piped (subprocess capture, CI
    log collection). Reconfiguring before rich.Console writes anything keeps
    the output portable.
    """
    if sys.platform != "win32":
        return
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=DISTRIBUTION_NAME,
        description=(
            "Create a dltHub workspace with `dlthub init` and hand off to your coding agent — add the "
            "sample pipeline, install, log in, and connect a playground, then the agent deploys and runs it."
        ),
    )
    parser.add_argument(
        "project_dir",
        nargs="?",
        default=None,
        help=(
            "Directory to create the workspace in. Defaults to the current directory, falling back to "
            "a ./playground subdirectory (then ./playground-N) when it isn't empty. An explicit "
            "name that's occupied falls back to <name>-1, <name>-2, …"
        ),
    )
    # takes a required value, unlike in `dlthub init`, so it never swallows the directory
    parser.add_argument(
        "--agent",
        default=None,
        choices=AGENTS,
        help=(
            f"Coding agent to set up ({', '.join(AGENTS)}). dlt detects it when omitted; "
            f"if it can't, you're prompted to choose (default: {SAMPLE_SHOP.recommended_agent})."
        ),
    )
    parser.add_argument(
        "--snowflake",
        action="store_true",
        help=(
            "Private Preview. Create a workspace whose jobs run in your Snowflake account, with the "
            f"{SNOWFLAKE_JAFFLE_SHOP.toolkit} toolkit. Supports --agent {' and '.join(SNOWFLAKE_JAFFLE_SHOP.agents)}."
        ),
    )
    parser.add_argument(
        "--api-base-url",
        metavar="URL",
        default=None,
        help="Point the workspace at a non-prod dltHub runtime by writing api_base_url into .dlt/config.toml (omit for prod).",
    )
    parser.add_argument(
        "--auth-base-url",
        metavar="URL",
        default=None,
        help="Set auth_base_url in .dlt/config.toml for stacks that split auth onto its own host (e.g. local); omit when auth shares the api host (dev/prod).",
    )
    parser.add_argument(
        "--dlthub-client-source",
        metavar="PATH",
        default=None,
        help="Point dlthub-client at a local runtime checkout (editable) for dev/local stacks whose API can outrun the released client; omit for prod (PyPI client).",
    )
    parser.add_argument(
        "--harness-location",
        metavar="LOCATION",
        default=None,
        help=(
            "Advanced. Git URL or local path of the dltHub AI harness to install the toolkits from, for example "
            "a checkout to test toolkit changes (omit for the released harness)."
        ),
    )
    parser.add_argument(
        "--harness-branch",
        metavar="BRANCH",
        default=None,
        help="Advanced. Branch of --harness-location to install the toolkits from.",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Stream output from underlying subprocesses (uv, dlthub).",
    )
    parser.add_argument(
        "--no-telemetry",
        action="store_true",
        help="Disable usage telemetry for this run, also in the dlthub commands it runs.",
    )
    # Dev/CI only; hidden from --help. Both skip login + playground connection.
    # --setup-only installs deps; --scaffold-only skips deps too.
    parser.add_argument(
        "--setup-only",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--scaffold-only",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_io_on_windows()
    parser = build_parser()
    args = parser.parse_args(argv)
    if conflict := _find_option_conflict(args):
        parser.error(conflict)
    telemetry.init(no_telemetry=args.no_telemetry, interactive=stdin_is_interactive())

    try:
        run(args)
    except KeyboardInterrupt:
        telemetry.track_run("cancelled")
        console.print(strings.MSG_CANCELLED)
        return 130
    except WorkspaceDirectoryNotEmptyError as exc:
        telemetry.track_run("failed", error_code=type(exc).__name__)
        print_dir_not_empty(exc.project_dir)
        return 2
    except DlthubCommandError as exc:
        telemetry.add_properties(failed_step=exc.step)
        telemetry.track_run("failed", error_code=type(exc).__name__)
        print_command_failed(exc)
        return exc.returncode if exc.returncode > 0 else 1
    except WorkspaceError as exc:
        telemetry.track_run("failed", error_code=type(exc).__name__)
        print_error(strings.MSG_ERROR_PREFIX, str(exc))
        return 1
    except Exception as exc:
        telemetry.track_run("failed", error_code=type(exc).__name__)
        print_error(strings.MSG_UNEXPECTED_ERROR, str(exc))
        if args.verbose:
            console.print_exception()
        else:
            console.print(strings.MSG_UNEXPECTED_ERROR_HINT)
        return 1
    telemetry.track_run("success")
    return 0


def _select_sample(args: argparse.Namespace) -> Sample:
    return SNOWFLAKE_JAFFLE_SHOP if args.snowflake else SAMPLE_SHOP


def _find_option_conflict(args: argparse.Namespace) -> str | None:
    """Why the options cannot be used together, found before anything is created."""
    sample = _select_sample(args)
    if args.agent is not None and args.agent not in sample.agents:
        return strings.ERROR_SNOWFLAKE_AGENT.format(agent=args.agent, supported=", ".join(sample.agents))
    if args.snowflake and args.dlthub_client_source:
        return strings.ERROR_SNOWFLAKE_CLIENT_SOURCE
    return None


def run(args: argparse.Namespace) -> None:
    interactive = stdin_is_interactive()
    # Banner is decorative — skip it in non-TTY runs where it's just log noise.
    if interactive:
        print_banner()
        console.print()

    telemetry.show_first_run_notice()

    if args.setup_only or args.scaffold_only:
        err_console.print(strings.MSG_TESTING_SHORTCUT_NOTE)

    verbose = args.verbose
    sample = _select_sample(args)
    validate_scaffold_name(sample.scaffold)
    telemetry.add_properties(dlt_version=str(get_dlt_version()))

    resolution = resolve_workspace_target(args.project_dir)
    project_dir = resolution.project_dir
    if resolution.relocated_from is not None:
        console.print(strings.MSG_RELOCATED.format(relocated_from=resolution.relocated_from, project_dir=project_dir))

    uv_executable = find_uv()
    if uv_executable is None:
        # without a terminal the prompt cannot be shown, so its recommended answer applies
        if args.setup_only or not interactive:
            install_uv = RECOMMENDED_INSTALL_UV
            if install_uv:
                console.print(strings.MSG_INSTALLING_UV)
        else:
            install_uv = confirm(strings.PROMPT_INSTALL_UV, recommended=RECOMMENDED_INSTALL_UV)
        if install_uv:
            uv_executable = execute_uv_install(verbose=verbose)

    dlthub = get_dlthub_command()
    env = build_env(uv_executable, telemetry_off=telemetry.is_opted_out(args.no_telemetry))
    package_name = normalize_project_name(project_dir.name)
    _init_workspace(dlthub, project_dir, env, package_name, args, sample, interactive=interactive)
    agent = read_installed_agent(project_dir)
    if agent not in sample.agents:
        raise WorkspaceError(
            strings.ERROR_AGENT_NOT_SUPPORTED.format(
                agent=agent, project_dir=project_dir, toolkit=sample.toolkit, supported=", ".join(sample.agents)
            )
        )

    with substep(
        strings.MSG_ADDING_SAMPLE.format(toolkit=sample.toolkit),
        strings.MSG_SAMPLE_ADDED.format(toolkit=sample.toolkit),
        verbose=verbose,
    ):
        if args.harness_location:
            _run_dlthub(
                dlthub, harness_step(args.harness_location, args.harness_branch), project_dir, env, verbose=verbose
            )
        _run_dlthub(dlthub, toolkit_step(sample.toolkit), project_dir, env, verbose=verbose)
        copy_sample_code(project_dir, scaffold=sample.scaffold)
        apply_sample_settings(project_dir, sample)
        if args.api_base_url or args.auth_base_url:
            apply_runtime_base_urls(project_dir, api_base_url=args.api_base_url, auth_base_url=args.auth_base_url)
        if args.dlthub_client_source:
            apply_dlthub_client_source(project_dir, args.dlthub_client_source)
    if uv_executable is not None and not args.scaffold_only:
        with substep(strings.MSG_INSTALLING_DEPENDENCIES, strings.MSG_WORKSPACE_READY, verbose=verbose) as show_status:
            run_uv_sync(uv_executable, project_dir, verbose=verbose, on_status=show_status)
    entry_skill = read_installed_entry_skill(project_dir, sample.toolkit)
    telemetry.add_properties(agent=agent)
    substep_detail(strings.MSG_CODING_AGENT.format(agent=agent))
    substep_detail(strings.MSG_PACKAGE_NAME.format(package_name=package_name))
    print_created_tree(sample)

    if uv_executable is None:
        console.print(strings.MSG_SKIPPED_UV_AND_SYNC)
        print_next_steps(project_dir, sample=sample, needs_uv_install=True, needs_deps=True)
        return

    if args.scaffold_only:
        console.print(strings.MSG_SKIPPED_SYNC)
        print_next_steps(project_dir, sample=sample, needs_deps=True)
        return

    if args.setup_only:
        console.print()
        print_next_steps(project_dir, sample=sample)
        return

    setup_error: str | None = None
    if sample.connects_playground:
        try:
            _login_and_connect_playground(uv_executable, project_dir, verbose=verbose, interactive=interactive)
        except UvError as exc:
            setup_error = str(exc)
            print_error(strings.MSG_SETUP_FAILED, setup_error)

    if setup_error is None:
        plan, headline, template = sample.launch_plan, strings.TITLE_ALL_SET, sample.handoff_prompt
    else:
        plan, headline = strings.MSG_LAUNCH_PLAN_RESOLVE, strings.TITLE_ALMOST_THERE
        template = strings.CMD_RESOLVE_HANDOFF_PROMPT
    handoff_prompt = _format_handoff(template, entry_skill, setup_error, project_dir=project_dir)
    plan_prompt = _format_handoff(template, entry_skill, strings.HINT_ERROR_SHOWN_ABOVE)

    if interactive and _agent_launchable(agent):
        print_launch_plan(plan.format(agent=agent), project_dir, plan_prompt)
        launch = confirm(
            strings.PROMPT_LAUNCH_AGENT,
            yes_label=strings.PROMPT_LAUNCH_YES.format(agent=agent),
            no_label=strings.PROMPT_LAUNCH_NO,
        )
        if launch and _launch_agent(project_dir, agent, prompt=handoff_prompt):
            return

    console.print()
    if not interactive:
        print_verbatim(handoff_prompt)
        return
    prompt_copied = copy_to_clipboard(handoff_prompt)
    print_next_steps(
        project_dir,
        sample=sample,
        agent_prompt=handoff_prompt,
        headline=headline,
        prompt_copied=prompt_copied,
    )


def _format_handoff(
    template: str, entry_skill: EntrySkill, error: str | None, *, project_dir: Path | None = None
) -> str:
    """The hand-off prompt, with the skills relative to the workspace unless `project_dir` is given."""
    skill_path, skills_path = entry_skill.path.as_posix(), entry_skill.path.parent.as_posix()
    if project_dir is not None:
        skill_path, skills_path = str(project_dir / skill_path), str(project_dir / skills_path)
    return template.format(skill=entry_skill.name, skill_path=skill_path, skills_path=skills_path, error=error)


def _init_workspace(
    dlthub: list[str],
    project_dir: Path,
    env: dict[str, str],
    name: str,
    args: argparse.Namespace,
    sample: Sample,
    *,
    interactive: bool,
) -> None:
    """Runs `dlthub init`, letting dlt pick the coding agent unless `--agent` names it."""
    validate_target_dir(project_dir)
    try:
        project_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise WorkspaceError(strings.ERROR_WRITE_FAILED.format(path=project_dir, reason=exc)) from exc
    try:
        _run_init(dlthub, init_step(name, args.agent), project_dir, env, verbose=args.verbose)
    except AgentNotSelectedError as exc:
        agent = _choose_agent_after_autoselect(exc.output, args, sample, interactive=interactive)
        _run_init(dlthub, init_step(name, agent), project_dir, env, verbose=args.verbose)


def _run_init(dlthub: list[str], step: DlthubStep, project_dir: Path, env: dict[str, str], *, verbose: bool) -> None:
    with substep(strings.MSG_CREATING_WORKSPACE, strings.MSG_WORKSPACE_CREATED, verbose=verbose):
        _run_dlthub(dlthub, step, project_dir, env, verbose=verbose)


def _run_dlthub(dlthub: list[str], step: DlthubStep, project_dir: Path, env: dict[str, str], *, verbose: bool) -> None:
    returncode, output = run_step(dlthub, step, project_dir, env, verbose=verbose)
    raise_on_failure(step, returncode, output, project_dir)


def _choose_agent_after_autoselect(output: str, args: argparse.Namespace, sample: Sample, *, interactive: bool) -> str:
    """The agent to set up when dlt could not pick it."""
    if args.setup_only:
        return sample.recommended_agent
    if not interactive:
        options = "\n".join(
            strings.ERROR_NO_AGENT_OPTION.format(label=AGENT_LABELS[agent], agent=agent) for agent in sample.agents
        )
        raise WorkspaceError(
            strings.ERROR_NO_AGENT_NON_INTERACTIVE.format(
                reason=output.strip() or strings.HINT_ERROR_SHOWN_ABOVE, options=options
            )
        )
    print_agent_not_selected(output.strip())
    return choose_agent(sample)


def _agent_launchable(agent: str) -> bool:
    """True if ``agent`` has a terminal CLI on PATH we can launch."""
    base = AGENT_LAUNCH_COMMANDS.get(agent)
    return base is not None and shutil.which(base[0]) is not None


def _launch_agent(project_dir: Path, agent: str, *, prompt: str) -> bool:
    """Launch ``agent`` in the workspace, seeded with ``prompt``; False if it has no
    terminal CLI on PATH, so the caller falls back to the clipboard panel."""
    base = AGENT_LAUNCH_COMMANDS.get(agent)
    if base is None:
        return False
    executable = shutil.which(base[0])
    if executable is None:
        return False
    if Path(executable).suffix.lower() in (".cmd", ".bat"):
        # cmd.exe drops everything after the first line break of an argument
        prompt = " ".join(prompt.split())
    console.print(strings.MSG_LAUNCHING_AGENT.format(agent=agent, project_dir=project_dir))
    try:
        subprocess.run([executable, *base[1:], prompt], cwd=project_dir, check=False)
    except OSError:
        return False
    return True


def _login_and_connect_playground(uv_executable: str, project_dir: Path, *, verbose: bool, interactive: bool) -> None:
    """Log in and bind the playground workspace, the setup the entry skill assumes is done."""
    # connect can show a picker of workspaces: on a terminal it runs attached to it, elsewhere it
    # fails instead of waiting for input that nobody sees, and its error goes into the hand-off prompt
    attached = verbose or interactive
    flags = [] if attached else ["--non-interactive"]
    with substep(strings.MSG_CONNECTING_DLTHUB, strings.MSG_CONNECTED_DLTHUB, verbose=True):
        # login prints the URL to open, or without a browser the device code that the calling agent passes on
        run_workspace_dlthub(uv_executable, project_dir, [*flags, "login"], verbose=True)
        # The account always has a playground workspace, so connect without --create.
        run_workspace_dlthub(
            uv_executable, project_dir, [*flags, "workspace", "connect", PLAYGROUND_WORKSPACE], verbose=attached
        )


if __name__ == "__main__":
    sys.exit(main())

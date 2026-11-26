"""Command line entry point for diffuse."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import click
from click.shell_completion import get_completion_class

from diffuse import __version__
from diffuse.app import ALL_CONTEXT, DiffApp
from diffuse.gitrepo import GitError, GitRepo, Target, TargetKind
from diffuse.model import AskOptions, AskPanel

DESCRIPTION = "A terminal UI replacement for `git diff`."

EXAMPLES = """\
examples:
  diffuse                        working tree vs index (plus untracked files)
  diffuse HEAD                   HEAD vs the working tree
  diffuse 1a2b3c4                a commit hash vs the working tree
  diffuse main feature           two commits
  diffuse file1 file2            compare two existing files
  diffuse --ask JSON file1 file2 ask which way to sync two files
  diffuse -c 5 file1 file2       compare two files with 5 lines of context
  diffuse HEAD~1 HEAD -- src/    two commits, limited to a path
  diffuse HEAD -- a.py b.py      limit HEAD's diff to these pathspecs

\b
  ask mode:
    diffuse --ask '{
      "panels": [
        {"label": "Host", "button_text": "To store -->", "return_value": "to_store"},
        {"label": "Store", "button_text": "<-- To host", "return_value": "to_host"}
      ]
    }' file1 file2
"""

COMPLETE_VAR = "_DIFFUSE_COMPLETE"


@dataclass(slots=True)
class Options:
    """Parsed command line options."""

    revs: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    staged: bool = False
    find_renames: bool = True
    context: int = 3
    ask: AskOptions | None = None


def _is_file_pair(args: list[str]) -> bool:
    """Whether ``args`` are exactly two paths to existing files."""
    return (
        len(args) == 2
        and not any(arg.startswith("-") for arg in args)
        and all(Path(arg).is_file() for arg in args)
    )


_ASK_KEYS = {"panels"}
_ASK_PANEL_KEYS = {"label", "button_text", "return_value"}


def _parse_ask(value: str) -> AskOptions:
    """Parse the JSON prompt used by app-to-app ask mode."""
    try:
        data = json.loads(value)
    except json.JSONDecodeError as error:
        raise click.BadParameter(f"invalid JSON: {error.msg}", param_hint="--ask") from None

    if not isinstance(data, dict):
        raise click.BadParameter("expected a JSON object", param_hint="--ask")
    if unknown := set(data) - _ASK_KEYS:
        raise click.BadParameter(
            f"unknown key(s): {', '.join(sorted(unknown))}", param_hint="--ask"
        )

    panels = data.get("panels")
    if not isinstance(panels, list) or len(panels) != 2:
        raise click.BadParameter("expected exactly two panels", param_hint="--ask")

    parsed: list[AskPanel] = []
    for index, panel in enumerate(panels):
        if not isinstance(panel, dict):
            raise click.BadParameter(f"panel {index} must be an object", param_hint="--ask")
        if unknown := set(panel) - _ASK_PANEL_KEYS:
            raise click.BadParameter(
                f"panel {index} has unknown key(s): {', '.join(sorted(unknown))}",
                param_hint="--ask",
            )

        values: list[str] = []
        for key in ("label", "button_text", "return_value"):
            item = panel.get(key)
            if not isinstance(item, str) or not item:
                raise click.BadParameter(
                    f"panel {index} needs a non-empty string '{key}'",
                    param_hint="--ask",
                )
            values.append(item)
        parsed.append(AskPanel(*values))

    return AskOptions(panels=(parsed[0], parsed[1]))


def _make_options(
    revs: list[str],
    paths: list[str],
    *,
    staged: bool,
    find_renames: bool,
    context: int,
    ask_json: str | None = None,
) -> Options:
    """Build options, treating two existing files as a file pair."""
    files: list[str] = []
    if _is_file_pair(revs):
        files = revs
        revs = []

    ask = _parse_ask(ask_json) if ask_json is not None else None
    if ask is not None and not files:
        raise click.UsageError("--ask requires exactly two existing files")

    return Options(
        revs=revs,
        paths=paths,
        files=files,
        staged=staged,
        find_renames=find_renames,
        context=context,
        ask=ask,
    )


def _split_paths(argv: list[str]) -> tuple[list[str], list[str]]:
    if "--" in argv:
        index = argv.index("--")
        return argv[:index], argv[index + 1 :]
    return argv, []


def _context_value(value: str) -> int:
    """Parse a context count, where ``a`` means every line in the file."""
    if value.lower() == "a":
        return ALL_CONTEXT
    try:
        number = int(value)
    except ValueError:
        raise ValueError(f"{value!r} is not an integer") from None
    if number < 0:
        raise ValueError("context must not be negative")
    return number


class ContextParam(click.ParamType):
    """A non-negative context count, or ``a`` for the whole file."""

    name = "N"

    def convert(
        self,
        value: Any,
        param: click.Parameter | None,
        ctx: click.Context | None,
    ) -> int:
        if isinstance(value, int):
            return value
        if not isinstance(value, str):
            self.fail(f"{value!r} is not an integer", param, ctx)
        try:
            return _context_value(value)
        except ValueError as error:
            self.fail(str(error), param, ctx)


def _completion_path() -> Path:
    return Path.home() / ".local/share/bash-completion/completions/diffuse"


def _completion_script(command: click.Command) -> str:
    completion_class = get_completion_class("bash")
    if completion_class is None:
        raise RuntimeError("bash completion is not available")
    completion = completion_class(
        cli=command,
        ctx_args={},
        prog_name="diffuse",
        complete_var=COMPLETE_VAR,
    )
    return completion.source()


def _write_completions(ctx: click.Context, param: click.Parameter | None, value: bool) -> None:
    """Write the bash completion script and exit."""
    if not value or ctx.resilient_parsing:
        return

    path = _completion_path()
    try:
        script = _completion_script(ctx.command)
    except (OSError, RuntimeError) as error:
        click.echo(f"diffuse: {error}", err=True)
        ctx.exit(1)
        return

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(script, encoding="utf-8")
    except OSError as error:
        click.echo(f"diffuse: could not write {path}: {error}", err=True)
        ctx.exit(1)
        return

    click.echo(f"wrote completion script to {path}")
    click.echo(f"source it with: source {path}")
    ctx.exit()


def _check_revs(revs: list[str]) -> None:
    if len(revs) > 2:
        raise click.UsageError("at most two revisions may be given")


@click.command(
    name="diffuse",
    help=DESCRIPTION,
    epilog="\b\n" + EXAMPLES,
    context_settings={"help_option_names": ["-h", "--help"]},
)
@click.version_option(__version__, prog_name="diffuse", message="%(prog)s %(version)s")
@click.option(
    "--completions",
    is_flag=True,
    is_eager=True,
    expose_value=False,
    callback=_write_completions,
    help="write the bash completion script and exit",
)
@click.option(
    "--ask",
    "ask_json",
    metavar="JSON",
    help="enable ask mode with a JSON prompt; requires two file paths",
)
@click.option(
    "--staged",
    "--cached",
    "staged",
    is_flag=True,
    help="compare staged changes instead of the working tree",
)
@click.option(
    "-c",
    "--context",
    type=ContextParam(),
    default=3,
    show_default=True,
    metavar="N",
    help="show N lines of context around each change, or 'a' for the whole file",
)
@click.option(
    "-M",
    "--find-renames/--no-renames",
    default=True,
    help="detect renames (default) or disable rename detection",
)
@click.argument("revs", nargs=-1)
@click.pass_context
def cli(
    ctx: click.Context,
    revs: tuple[str, ...],
    staged: bool,
    context: int,
    find_renames: bool,
    ask_json: str | None,
) -> int:
    """A terminal UI replacement for `git diff`."""
    paths: list[str] = ctx.obj if isinstance(ctx.obj, list) else []
    return run(
        _make_options(
            list(revs),
            paths,
            staged=staged,
            find_renames=find_renames,
            context=context,
            ask_json=ask_json,
        )
    )


def parse_args(argv: list[str]) -> Options:
    main_args, paths = _split_paths(list(argv))
    ctx = cli.make_context("diffuse", main_args, obj=paths)
    revs = list(ctx.params["revs"])
    _check_revs(revs)

    return _make_options(
        revs,
        paths,
        staged=ctx.params["staged"],
        find_renames=ctx.params["find_renames"],
        context=ctx.params["context"],
        ask_json=ctx.params["ask_json"],
    )


def resolve_targets(repo: GitRepo, options: Options) -> tuple[Target, Target]:
    """Translate the parsed revisions into the two sides of the diff."""
    if len(options.files) == 2:
        return Target.file(options.files[0]), Target.file(options.files[1])

    if len(options.revs) == 2:
        left = Target.commit(repo.resolve(options.revs[0]))
        right = Target.commit(repo.resolve(options.revs[1]))
        return left, right

    if len(options.revs) == 1:
        base = repo.resolve(options.revs[0])
        right = Target.index() if options.staged else Target.worktree()
        return Target.commit(base), right

    if options.staged:
        return Target.commit(repo.resolve("HEAD")), Target.index()
    return Target.index(), Target.worktree()


def _extract_context(argv: list[str]) -> tuple[list[str], int | None]:
    """Pull ``-c``/``--context`` out of ``argv`` for a plain ``git diff``."""
    stripped: list[str] = []
    context: int | None = None
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-c", "--context") and index + 1 < len(argv):
            context = _context_value(argv[index + 1])
            index += 2
        elif arg.startswith("--context="):
            context = _context_value(arg.split("=", 1)[1])
            index += 1
        elif arg.startswith("-c") and len(arg) > 2:
            context = _context_value(arg[2:])
            index += 1
        else:
            stripped.append(arg)
            index += 1
    return stripped, context


def _passthrough(argv: list[str]) -> int:
    """When stdout is not a TTY, behave like plain ``git diff``."""
    try:
        args, context = _extract_context(argv)
    except ValueError as error:
        click.echo(f"diffuse: {error}", err=True)
        return 2

    if _is_file_pair(args):
        command = ["git", "diff", "--no-index"]
        if context is not None:
            command.append(f"--unified={context}")
        command.extend(["--", *args])
    else:
        command = ["git", "diff"]
        if context is not None:
            command.append(f"--unified={context}")
        command.extend(args)
    try:
        return subprocess.call(command)
    except FileNotFoundError:
        click.echo("diffuse: git not found on PATH", err=True)
        return 127


def run(options: Options) -> int:
    """Run the diff viewer for the given options."""
    _check_revs(options.revs)
    repo = GitRepo(Path.cwd())
    if not options.files and not repo.is_repo():
        click.echo("diffuse: not a git repository", err=True)
        return 128

    try:
        left, right = resolve_targets(repo, options)
        changes = repo.changes(
            left,
            right,
            paths=options.paths,
            find_renames=options.find_renames,
        )
    except GitError as error:
        click.echo(f"diffuse: {error}", err=True)
        return 128

    if options.ask is not None and not (
        left.kind is TargetKind.FILE and right.kind is TargetKind.FILE
    ):
        click.echo("diffuse: --ask requires two files", err=True)
        return 2

    if not changes:
        click.echo("diffuse: no changes", err=True)
        return 0

    result = DiffApp(
        repo,
        changes,
        left,
        right,
        options.context,
        paths=options.paths,
        find_renames=options.find_renames,
        ask=options.ask,
    ).run()
    if result is not None:
        click.echo(result)
    return 0


def _wants_click(args: list[str]) -> bool:
    """Whether non-interactive args should be handled by click."""
    return any(arg in ("-h", "--help", "--version", "--completions") for arg in args)


def _has_ask_flag(args: list[str]) -> bool:
    return any(arg == "--ask" or arg.startswith("--ask=") for arg in args)


def _invoke_click(args: list[str], paths: list[str] | None = None) -> int:
    result = cli.main(
        args=args,
        prog_name="diffuse",
        complete_var=COMPLETE_VAR,
        standalone_mode=False,
        obj=paths,
    )
    return result if isinstance(result, int) else 0


def _invoke_click_checked(args: list[str], paths: list[str] | None = None) -> int:
    try:
        return _invoke_click(args, paths)
    except click.UsageError as error:
        click.echo(f"diffuse: {error.format_message()}", err=True)
        return 2


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    main_args, paths = _split_paths(argv)

    if COMPLETE_VAR in os.environ:
        return _invoke_click(argv)

    if _wants_click(main_args):
        return _invoke_click(main_args)

    if _has_ask_flag(main_args):
        # The UI is drawn on stderr, so stdout remains free for the result.
        if not (sys.stdin.isatty() and sys.stderr.isatty()):
            click.echo("diffuse: --ask requires an interactive terminal", err=True)
            return 2
        return _invoke_click_checked(main_args, paths)

    if not (sys.stdout.isatty() and sys.stdin.isatty()):
        return _passthrough(argv)

    return _invoke_click_checked(main_args, paths)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

# diffuse

A terminal UI replacement for `git diff`, built with
[Textual](https://github.com/textualize/textual) and
[textual-diff-view](https://github.com/batrachianai/textual-diff-view).

`diffuse` resolves revisions with git plumbing and renders each changed file in a
side-by-side or unified diff view.

Source: <https://github.com/8cylinder/diffuse>

## Install

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), git, and gitleaks
8.19 or newer to commit
([install instructions](https://github.com/gitleaks/gitleaks#installing)).

From a checkout:

```sh
git clone git@github.com:8cylinder/diffuse.git
cd diffuse
uv sync              # install dependencies
uv run diffuse       # run from the checkout
```

Install the CLI as a tool:

```sh
make install       # uv tool install --editable --force .
diffuse --version
```

## Usage

```sh
diffuse                        # working tree vs index (includes untracked files)
diffuse HEAD                   # HEAD vs working tree
diffuse 1a2b3c4                # a commit hash vs working tree
diffuse main feature           # two commits
diffuse file1 file2            # compare two files on disk
diffuse --ask JSON a b         # ask which way to sync two files
diffuse --staged               # index vs HEAD
diffuse HEAD~1 HEAD -- src/    # limit to a pathspec
diffuse -- a.py b.py           # limit the diff to specific pathspecs
```

When both positional arguments are existing files, `diffuse` compares those two
files directly (like `git diff --no-index`) instead of treating them as
revisions. This works even outside a git repository.

Working-tree comparisons (`diffuse` and `diffuse HEAD`) also include untracked
files that are not ignored by git. Staged and commit-to-commit diffs do not.

Pass pathspecs after `--` so they are not parsed as revisions. The header
shows the current file and the subtitle shows the two sides, e.g. `local | HEAD`
or `local | 1a2b3c4`.

`diffuse -h` prints the same examples.

### Options

| Option                    | Meaning                                              |
| ------------------------- | ---------------------------------------------------- |
| `--staged`, `--cached`    | Compare the index instead of the working tree        |
| `-c N`, `--context N`     | Show `N` context lines around each change (`a` = all)|
| `-M`, `--find-renames`    | Detect renames (default)                             |
| `--no-renames`            | Disable rename detection                             |
| `--ask JSON`              | Ask which way to sync two files (app integration)    |
| `--completions`           | Write the bash completion script and exit            |
| `-h`, `--help`            | Print help and the examples                          |
| `--version`               | Print the version                                    |

`diffuse` has no configuration file; all options are command-line flags. The
version is read from the package metadata generated from `pyproject.toml`.

When stdout is not a terminal (a pipe or redirect), `diffuse` delegates to
`git diff` so it stays scriptable (a `-c`/`--context` value is translated to
`--unified`). Untracked files are only shown by the interactive viewer. Ask mode
is the exception: it runs the interactive viewer as long as stdin and stderr are
terminals, which lets a parent process capture the result from stdout.

### Ask mode

`--ask` is an integration hook for parent applications rather than a normal
interactive option. It must be used when comparing exactly two files and takes a
JSON object describing the two panels:

```sh
diffuse --ask '{
  "panels": [
    {"label": "Host", "button_text": "To store -->", "return_value": "to_store"},
    {"label": "Store", "button_text": "<-- To host", "return_value": "to_host"}
  ]
}' path/to/file/a path/to/file/b
```

The panel labels and buttons replace the diff's file header. The first panel is
the left side in split view (or the first row in unified view); the second is the
right side. Clicking a button exits immediately and prints its `return_value` to
stdout. The TUI itself is drawn on stderr, so a parent process can capture
stdout. Quitting without choosing prints nothing and exits with status 0.

### Shell completion

```sh
make install-completions
```

This writes the static script `diffuse.bash` to the first non-empty
`BASH_COMPLETION_USER_DIR` entry's `completions` directory, otherwise to
`$XDG_DATA_HOME/bash-completion/completions/diffuse.bash`, otherwise to
`~/.local/share/bash-completion/completions/diffuse.bash`. It prints only the
path to stdout and the `source` command to stderr. `make install` runs this
target automatically. Run the printed `source` command to enable completion in
the current terminal; new shells load it automatically through
bash-completion. A stale unsuffixed `diffuse` file is removed.

### Staging and committing

Press `s` to stage or unstage the highlighted file. Staging is file-level only;
individual hunks cannot be staged. Staged files keep their sidebar entry and
their filename is shown in yellow. After staging, the cursor advances to the
next file so you can stage several in a row.

Press `c` to commit the staged changes. A dialog opens over the current view
with an editable commit message and compact Commit/Cancel buttons. If the `cm`
command is on `PATH`, the dialog shows a spinner while `cm --staged plain`
generates the message, then opens the editor pre-populated. Otherwise the editor
opens blank immediately.

### Keys

| Key              | Action                                          |
| ---------------- | ----------------------------------------------- |
| `n` / `p`        | Next / previous file                            |
| `Alt+n` / `Alt+p` | Next / previous diff chunk                      |
| `j` / `k`        | Scroll the diff down / up (two lines)           |
| `PageUp`/`PageDown` | Page the diff up / down                      |
| `space`          | Toggle split / unified view                     |
| `w`              | Toggle whitespace differences                   |
| `r`              | Toggle word wrap                                |
| `=` / `-`        | Show more / fewer context lines                 |
| `a`              | Toggle all lines vs the default context         |
| `s`              | Stage / unstage the current file                |
| `S`              | Toggle the file sidebar                         |
| `c`              | Commit staged changes                           |
| `t`              | Cycle colour themes                             |
| `q`              | Quit                                            |

## Development

```sh
make sync    # uv sync
make hooks   # install the git hook that blocks secrets
make secrets # scan the repository history for secrets
make check   # ruff format --check, ruff check, ty check, pytest
```

`make hooks` sets `core.hooksPath` to `.githooks`; run it once per clone. The
hook refuses commits when gitleaks is missing or older than 8.19. Commit with
`git commit --no-verify` to bypass it. CI runs `make secrets`, so a bypassed
secret is still caught before it reaches the default branch.

`make secrets` scans the repository history with gitleaks and needs `gitleaks`
on `PATH`.

Tooling: [uv](https://docs.astral.sh/uv/), [click](https://click.palletsprojects.com/),
[ruff](https://docs.astral.sh/ruff/), and [ty](https://github.com/astral-sh/ty).

## License

`textual-diff-view` is licensed under the AGPL-3.0; consult its repository for
the terms that apply to this project if you distribute it.

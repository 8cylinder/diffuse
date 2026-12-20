"""Static bash completion generation and installation."""

from __future__ import annotations

import shlex
import stat
import subprocess
from pathlib import Path

import pytest

from diffuse import completions
from diffuse.cli import cli


def _script(tmp_path: Path) -> Path:
    path = tmp_path / "diffuse.bash"
    path.write_text(
        completions.generate_bash(cli, "diffuse", "0.1.0"),
        encoding="utf-8",
    )
    return path


def _complete(script: Path, words: list[str]) -> list[str]:
    quoted = " ".join(shlex.quote(word) for word in words)
    code = f"""
    source {shlex.quote(str(script))}
    COMP_WORDS=({quoted})
    COMP_CWORD={len(words) - 1}
    COMPREPLY=()
    cur="${{COMP_WORDS[COMP_CWORD]}}"
    prev="${{COMP_WORDS[COMP_CWORD-1]}}"
    _diffuse_complete diffuse "$cur" "$prev"
    printf '%s\\n' "${{COMPREPLY[@]}}"
    """
    result = subprocess.run(
        ["bash", "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return [line for line in result.stdout.splitlines() if line]


def test_bash_completion_user_dir_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    monkeypatch.setenv("BASH_COMPLETION_USER_DIR", f":{first}:{second}")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))

    assert completions.completion_path("diffuse") == (first / "completions" / "diffuse.bash")


def test_xdg_data_home_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BASH_COMPLETION_USER_DIR", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))

    assert completions.completion_path("diffuse") == (
        tmp_path / "xdg" / "bash-completion" / "completions" / "diffuse.bash"
    )


def test_local_share_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BASH_COMPLETION_USER_DIR", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    assert completions.completion_path("diffuse") == (
        tmp_path / ".local" / "share" / "bash-completion" / "completions" / "diffuse.bash"
    )


def test_install_is_atomic_and_removes_legacy_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("BASH_COMPLETION_USER_DIR", str(tmp_path))
    path = tmp_path / "completions" / "diffuse.bash"
    legacy = path.with_name("diffuse")
    path.parent.mkdir(parents=True)
    path.write_text("old\n", encoding="utf-8")
    legacy.write_text("stale\n", encoding="utf-8")

    installed = completions.install_bash_completion(cli, "diffuse", "0.1.0")

    assert installed == path
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    assert "old" not in path.read_text(encoding="utf-8")
    assert not legacy.exists()
    captured = capsys.readouterr()
    assert captured.out == f"{path}\n"
    assert "source " in captured.err


def test_generated_script_is_static_and_valid(tmp_path: Path) -> None:
    path = _script(tmp_path)
    script = path.read_text(encoding="utf-8")

    assert "_DIFFUSE_COMPLETE" not in script
    assert "import " not in script
    assert "_diffuse_complete" in script
    result = subprocess.run(
        ["bash", "-n", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_completes_options_values_and_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "file.txt").write_text("x", encoding="utf-8")
    script = _script(tmp_path)

    options = _complete(script, ["diffuse", "-"])
    assert {"--ask", "--staged", "--cached", "-c", "--context"} <= set(options)
    assert _complete(script, ["diffuse", "--st"]) == ["--staged"]
    assert "--cached" in _complete(script, ["diffuse", "--"])
    assert "file.txt" in _complete(script, ["diffuse", "fi"])


def test_missing_bash_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("BASH_COMPLETION_USER_DIR", str(tmp_path))
    monkeypatch.setattr(completions.shutil, "which", lambda _name: None)

    completions.install_bash_completion(cli, "diffuse", "0.1.0")

    assert "bash was not found" in capsys.readouterr().err

from __future__ import annotations

from pathlib import Path

import pytest
from textual import containers
from textual.widgets import Button, Label, TextArea
from textual_diff_view import DiffView

from diffuse.app import ALL_CONTEXT, DiffApp
from diffuse.commit import CommitScreen
from diffuse.gitrepo import GitRepo, Target
from diffuse.model import AskOptions, AskPanel, ChangeStatus, FileChange
from diffuse.widgets import AskHeader, ContextDiffView, FileItem, FileList, format_change

from .conftest import commit, git, write


def _make_changes(
    repo: Path,
) -> tuple[GitRepo, list[FileChange], Target, Target]:
    write(repo, "README.md", "hello world\n")
    write(repo, "new.py", "print('hi')\n")
    git(repo, "add", "-A")
    git_repo = GitRepo(repo)
    left = Target.commit("HEAD")
    right = Target.index()
    return git_repo, git_repo.changes(left, right), left, right


def _make_big_change(
    repo: Path,
) -> tuple[GitRepo, list[FileChange], Target, Target]:
    lines = [f"line {i}" for i in range(100)]
    write(repo, "big.py", "\n".join(lines) + "\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "big")
    for i in range(20, 70):
        lines[i] = f"CHANGED {i}"
    write(repo, "big.py", "\n".join(lines) + "\n")
    git_repo = GitRepo(repo)
    left = Target.commit("HEAD")
    right = Target.worktree()
    return git_repo, git_repo.changes(left, right), left, right


def _make_two_chunks(
    repo: Path,
) -> tuple[GitRepo, list[FileChange], Target, Target]:
    lines = [f"line {i}" for i in range(120)]
    write(repo, "chunks.py", "\n".join(lines) + "\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "chunks")
    for i in range(10, 40):
        lines[i] = f"CHANGED {i}"
    for i in range(80, 110):
        lines[i] = f"CHANGED {i}"
    write(repo, "chunks.py", "\n".join(lines) + "\n")
    git_repo = GitRepo(repo)
    left = Target.commit("HEAD")
    right = Target.worktree()
    return git_repo, git_repo.changes(left, right), left, right


def _ask_options() -> AskOptions:
    return AskOptions(
        panels=(
            AskPanel("Host", "To store -->", "to_store"),
            AskPanel("Store", "<-- To host", "to_host"),
        )
    )


def _file_pair(
    repo: Path,
) -> tuple[GitRepo, list[FileChange], Target, Target]:
    write(repo, "a.txt", "one\n")
    write(repo, "b.txt", "two\n")
    git_repo = GitRepo(repo)
    left = Target.file("a.txt")
    right = Target.file("b.txt")
    return git_repo, git_repo.changes(left, right), left, right


def test_change_title_shows_both_files_for_rename() -> None:
    renamed = FileChange(ChangeStatus.RENAMED, "old.py", "new.py")
    assert DiffApp._change_title(renamed) == "old.py | new.py"


def test_context_bindings_share_one_footer_entry() -> None:
    bindings = {binding.action: binding for binding in DiffApp.BINDINGS}
    assert bindings["more_context"].key_display == "=/-"
    assert bindings["less_context"].show is False


def test_theme_binding_hidden_from_footer() -> None:
    bindings = {binding.action: binding for binding in DiffApp.BINDINGS}
    assert bindings["cycle_theme"].show is False


def test_chunk_bindings_share_one_footer_entry() -> None:
    bindings = {binding.action: binding for binding in DiffApp.BINDINGS}
    assert bindings["next_chunk"].key_display == "alt+n/p"
    assert bindings["next_chunk"].description == "nxt,prv chunk"
    assert bindings["previous_chunk"].show is False


def test_change_title_shows_single_file_for_modification() -> None:
    modified = FileChange(ChangeStatus.MODIFIED, "a.py", "a.py")
    assert DiffApp._change_title(modified) == "a.py"


def test_format_change_marks_staged_path_yellow() -> None:
    change = FileChange(ChangeStatus.MODIFIED, "a.py", "a.py")
    text = format_change(change, staged=True)
    assert any(
        text.plain[span.start : span.end] == "a.py" and "yellow" in str(span.style)
        for span in text.spans
    )


def test_subtitle_local_vs_head(repo: Path) -> None:
    git_repo = GitRepo(repo)
    head = git_repo.resolve("HEAD")

    assert DiffApp(git_repo, [], Target.commit(head), Target.worktree()).sub_title == (
        "local | HEAD"
    )
    assert DiffApp(git_repo, [], Target.index(), Target.worktree()).sub_title == ("local | HEAD")


def test_subtitle_local_vs_short_hash(repo: Path) -> None:
    git_repo = GitRepo(repo)
    first = git_repo.resolve("HEAD")
    write(repo, "README.md", "second\n")
    commit(repo, "second")

    app = DiffApp(git_repo, [], Target.commit(first), Target.worktree())
    assert app.sub_title == f"local | {first[:7]}"


def test_file_comparison_does_not_repeat_files_in_subtitle(repo: Path) -> None:
    write(repo, "a.txt", "one\n")
    write(repo, "b.txt", "two\n")
    git_repo = GitRepo(repo)

    app = DiffApp(git_repo, [], Target.file("a.txt"), Target.file("b.txt"))
    assert app.sub_title == ""


async def test_app_loads_file_comparison(repo: Path) -> None:
    write(repo, "a.txt", "one\n")
    write(repo, "b.txt", "two\n")
    git_repo = GitRepo(repo)
    left = Target.file("a.txt")
    right = Target.file("b.txt")
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.title == "a.txt | b.txt"
        assert app.format_title(app.title, app.sub_title).plain == "a.txt | b.txt"
        assert app.query(DiffView)


async def test_app_shows_ask_header_in_split_view(repo: Path) -> None:
    git_repo, changes, left, right = _file_pair(repo)
    app = DiffApp(git_repo, changes, left, right, ask=_ask_options())

    async with app.run_test() as pilot:
        await pilot.pause()
        header = app.query_one(AskHeader)
        assert header.split is True
        assert len(header.query(".ask-cell")) == 2
        assert [str(label.content) for label in header.query(Label)] == ["Host", "Store"]
        buttons = list(header.query(Button))
        assert [str(button.label) for button in buttons] == [
            "To store -->",
            "<-- To host",
        ]
        assert all(button.variant == "primary" for button in buttons)
        assert not list(app.query(".title"))


async def test_app_stacks_ask_header_in_unified_view(repo: Path) -> None:
    git_repo, changes, left, right = _file_pair(repo)
    app = DiffApp(git_repo, changes, left, right, ask=_ask_options())

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("space")
        await pilot.pause()
        header = app.query_one(AskHeader)
        assert header.split is False
        rows = list(header.query(".ask-row"))
        assert len(rows) == 2
        assert all(row.region.height == 1 for row in rows)
        assert header.region.height == 3
        assert not list(header.query(".ask-cell"))


@pytest.mark.parametrize(("index", "value"), [(0, "to_store"), (1, "to_host")])
async def test_app_ask_button_exits_with_return_value(repo: Path, index: int, value: str) -> None:
    git_repo, changes, left, right = _file_pair(repo)
    app = DiffApp(git_repo, changes, left, right, ask=_ask_options())

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.click(f"#ask-{index}")
        assert app.return_value == value


async def test_app_shows_ask_header_for_binary_comparison(repo: Path) -> None:
    (repo / "a.bin").write_bytes(b"\x00\x01")
    (repo / "b.bin").write_bytes(b"\x00\x02")
    git_repo = GitRepo(repo)
    left = Target.file("a.bin")
    right = Target.file("b.bin")
    changes = git_repo.changes(left, right)
    app = DiffApp(git_repo, changes, left, right, ask=_ask_options())

    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.query_one(AskHeader)
        assert list(app.query(".placeholder"))


async def test_app_has_no_ask_header_without_ask(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert not list(app.query(AskHeader))
        assert list(app.query(".title"))


async def test_app_hides_sidebar_for_file_comparison(repo: Path) -> None:
    write(repo, "a.txt", "one\n")
    write(repo, "b.txt", "two\n")
    git_repo = GitRepo(repo)
    left = Target.file("a.txt")
    right = Target.file("b.txt")
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        files = app.query_one(FileList)
        assert files.has_class("-hidden")

        await pilot.press("S")
        await pilot.pause()
        assert not files.has_class("-hidden")


async def test_app_disables_commit_for_file_comparison(repo: Path) -> None:
    write(repo, "a.txt", "one\n")
    write(repo, "b.txt", "two\n")
    git_repo = GitRepo(repo)
    left = Target.file("a.txt")
    right = Target.file("b.txt")
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert not any(active.binding.action == "commit" for active in app.active_bindings.values())
        await pilot.press("c")
        await pilot.pause()
        assert not isinstance(app.screen, CommitScreen)


async def test_app_hides_stage_for_file_comparison(repo: Path) -> None:
    write(repo, "a.txt", "one\n")
    write(repo, "b.txt", "two\n")
    git_repo = GitRepo(repo)
    left = Target.file("a.txt")
    right = Target.file("b.txt")
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert not any(
            active.binding.action == "stage_file" for active in app.active_bindings.values()
        )
        await pilot.press("s")
        await pilot.pause()
        assert git_repo.staged_paths() == set()


async def test_app_hides_stage_for_commit_comparison(repo: Path) -> None:
    first = GitRepo(repo).resolve("HEAD")
    write(repo, "README.md", "second\n")
    second = commit(repo, "second")
    git_repo = GitRepo(repo)
    left = Target.commit(first)
    right = Target.commit(second)
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert not any(
            active.binding.action == "stage_file" for active in app.active_bindings.values()
        )


async def test_app_loads_untracked_file(repo: Path) -> None:
    write(repo, "untracked.txt", "new\n")
    git_repo = GitRepo(repo)
    left = Target.index()
    right = Target.worktree()
    changes = git_repo.changes(left, right)
    assert changes[0].status is ChangeStatus.UNTRACKED

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.title == "untracked.txt"
        assert app.query(DiffView)


async def test_app_loads_first_diff(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)
    assert len(changes) == 2

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        files = app.query_one(FileList)
        assert files.index == 0
        assert app.query(DiffView)


async def test_app_title_shows_current_file(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.title == changes[0].display_path
        await pilot.press("n")
        await pilot.pause()
        assert app.title == changes[1].display_path


async def test_app_navigates_between_files(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("n")
        await pilot.pause()
        assert app.query_one(FileList).index == 1
        await pilot.press("p")
        await pilot.pause()
        assert app.query_one(FileList).index == 0


def _equal_lines(view: ContextDiffView) -> int:
    return sum(
        i2 - i1 for group in view.grouped_opcodes for tag, i1, i2, _, _ in group if tag == "equal"
    )


def _sample_lines() -> tuple[str, str]:
    old = "\n".join(f"line{i}" for i in range(20))
    lines = [f"line{i}" for i in range(20)]
    lines[10] = "changed"
    return old, "\n".join(lines)


def test_context_diff_view_respects_context() -> None:
    old, new = _sample_lines()

    def context_lines(context: int) -> int:
        return _equal_lines(ContextDiffView("a", "b", old, new, context=context))

    assert context_lines(0) == 0
    assert context_lines(1) == 2
    assert context_lines(3) == 6
    assert context_lines(ALL_CONTEXT) == 19


def test_context_diff_view_updates_dynamically() -> None:
    old, new = _sample_lines()

    view = ContextDiffView("a", "b", old, new, context=1)
    assert _equal_lines(view) == 2
    view.context = 3
    assert _equal_lines(view) == 6


def test_context_diff_view_can_ignore_whitespace() -> None:
    old = "a\nfoo bar\nb\n"
    new = "a\nfoo  bar\nb\n"

    view = ContextDiffView("a", "b", old, new, context=ALL_CONTEXT)
    tags = [tag for group in view.grouped_opcodes for tag, *_ in group]
    assert "replace" in tags

    view.ignore_whitespace = True
    assert view.grouped_opcodes == []


async def test_app_adjusts_context_with_keys(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right, context=5)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.context == 5
        await pilot.press("=")
        await pilot.pause()
        assert app.context == 6
        await pilot.press("=")
        await pilot.pause()
        assert app.context == 7
        await pilot.press("-")
        await pilot.pause()
        assert app.context == 6
        await pilot.press("a")
        await pilot.pause()
        assert app.context == ALL_CONTEXT
        await pilot.press("a")
        await pilot.pause()
        assert app.context == 5


async def test_app_keeps_bottom_when_adding_context(repo: Path) -> None:
    git_repo, changes, left, right = _make_big_change(repo)

    app = DiffApp(git_repo, changes, left, right, context=3)
    async with app.run_test() as pilot:
        await pilot.pause()
        container = app.query_one("#diff-container", containers.VerticalScroll)
        container.scroll_end(animate=False)
        await pilot.pause()
        assert container.is_vertical_scroll_end
        await pilot.press("=")
        await pilot.pause()
        assert container.is_vertical_scroll_end


async def test_app_keeps_relative_position_when_adding_context(repo: Path) -> None:
    git_repo, changes, left, right = _make_big_change(repo)

    app = DiffApp(git_repo, changes, left, right, context=3)
    async with app.run_test() as pilot:
        await pilot.pause()
        container = app.query_one("#diff-container", containers.VerticalScroll)
        container.scroll_to(y=15, animate=False)
        await pilot.pause()
        before = container.scroll_y / container.max_scroll_y
        await pilot.press("=")
        await pilot.pause()
        after = container.scroll_y / container.max_scroll_y
        assert abs(after - before) < 0.001


async def test_app_scrolls_two_lines_per_j_k(repo: Path) -> None:
    git_repo, changes, left, right = _make_big_change(repo)

    app = DiffApp(git_repo, changes, left, right, context=3)
    async with app.run_test() as pilot:
        await pilot.pause()
        container = app.query_one("#diff-container", containers.VerticalScroll)
        await pilot.press("j")
        await pilot.wait_for_scheduled_animations()
        assert container.scroll_y == 2
        await pilot.press("k")
        await pilot.wait_for_scheduled_animations()
        assert container.scroll_y == 0


async def test_app_pages_diff_instantly(repo: Path) -> None:
    git_repo, changes, left, right = _make_big_change(repo)

    app = DiffApp(git_repo, changes, left, right, context=3)
    async with app.run_test() as pilot:
        await pilot.pause()
        container = app.query_one("#diff-container", containers.VerticalScroll)
        assert container.scroll_y == 0
        await pilot.press("pagedown")
        # No animation: the position updates immediately, without a pause.
        assert container.scroll_y > 0
        await pilot.press("pageup")
        assert container.scroll_y == 0


async def _check_chunk_navigation(app: DiffApp, pilot, *, expected_offsets: list[int]) -> None:
    container = app.query_one("#diff-container", containers.VerticalScroll)
    assert len(expected_offsets) == 2
    assert expected_offsets[1] <= container.max_scroll_y

    await pilot.press("alt+n")
    await pilot.pause()
    assert container.scroll_y == expected_offsets[0]
    await pilot.press("alt+n")
    await pilot.pause()
    assert container.scroll_y == expected_offsets[1]
    await pilot.press("alt+p")
    await pilot.pause()
    assert container.scroll_y == expected_offsets[0]


async def test_app_jumps_between_chunks(repo: Path) -> None:
    git_repo, changes, left, right = _make_two_chunks(repo)
    app = DiffApp(git_repo, changes, left, right, context=3)
    async with app.run_test(size=(80, 20)) as pilot:
        await pilot.pause()
        offsets = app.query_one(ContextDiffView).chunk_offsets()
        await _check_chunk_navigation(app, pilot, expected_offsets=offsets)


async def test_app_jumps_between_chunks_with_all_lines(repo: Path) -> None:
    git_repo, changes, left, right = _make_two_chunks(repo)
    app = DiffApp(git_repo, changes, left, right, context=3)
    async with app.run_test(size=(80, 20)) as pilot:
        await pilot.pause()
        await pilot.press("a")
        await pilot.pause()
        offsets = app.query_one(ContextDiffView).chunk_offsets()
        await _check_chunk_navigation(app, pilot, expected_offsets=offsets)


async def test_app_jumps_between_chunks_in_unified_view(repo: Path) -> None:
    git_repo, changes, left, right = _make_two_chunks(repo)
    app = DiffApp(git_repo, changes, left, right, context=3)
    async with app.run_test(size=(80, 20)) as pilot:
        await pilot.pause()
        await pilot.press("space")
        await pilot.pause()
        offsets = app.query_one(ContextDiffView).chunk_offsets()
        await _check_chunk_navigation(app, pilot, expected_offsets=offsets)


async def test_app_keeps_top_when_showing_all_lines(repo: Path) -> None:
    git_repo, changes, left, right = _make_two_chunks(repo)
    app = DiffApp(git_repo, changes, left, right, context=3)
    async with app.run_test(size=(80, 20)) as pilot:
        await pilot.pause()
        await pilot.press("a")
        await pilot.pause()
        container = app.query_one("#diff-container", containers.VerticalScroll)
        assert container.scroll_y == 0


async def test_app_toggles_split(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.split is True
        await pilot.press("space")
        await pilot.pause()
        assert app.split is False


async def test_app_cycles_theme_even_though_hidden_from_footer(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        original = app.theme
        assert any(
            active.binding.action == "cycle_theme" for active in app.active_bindings.values()
        )
        await pilot.press("t")
        await pilot.pause()
        assert app.theme != original


async def test_app_toggles_whitespace(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.ignore_whitespace is False
        assert app.query_one(ContextDiffView).ignore_whitespace is False
        await pilot.press("w")
        await pilot.pause()
        assert app.ignore_whitespace is True
        assert app.query_one(ContextDiffView).ignore_whitespace is True


async def test_app_toggles_wrap_with_r(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.wrap is False
        await pilot.press("r")
        await pilot.pause()
        assert app.wrap is True


async def test_app_cycles_themes(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        before = app.theme
        await pilot.press("t")
        await pilot.pause()
        assert app.theme != before


async def test_app_toggles_stage_for_current_file(repo: Path) -> None:
    write(repo, "README.md", "changed\n")
    git_repo = GitRepo(repo)
    left = Target.index()
    right = Target.worktree()
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        item = app.query_one(FileList).highlighted_child
        assert isinstance(item, FileItem)
        assert item.staged is False

        await pilot.press("s")
        await pilot.pause()
        assert item.staged is True
        assert git_repo.staged_paths() == {"README.md"}

        await pilot.press("s")
        await pilot.pause()
        assert item.staged is False
        assert git_repo.staged_paths() == set()


async def test_app_advances_to_next_file_after_staging(repo: Path) -> None:
    write(repo, "README.md", "changed\n")
    write(repo, "new.py", "print('hi')\n")
    git_repo = GitRepo(repo)
    left = Target.index()
    right = Target.worktree()
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        files = app.query_one(FileList)
        first = files.highlighted_child
        assert isinstance(first, FileItem)
        assert files.index == 0

        await pilot.press("s")
        await pilot.pause()
        assert first.staged is True
        assert files.index == 1
        second = files.highlighted_child
        assert isinstance(second, FileItem)
        assert second is not first

        await pilot.press("s")
        await pilot.pause()
        assert second.staged is True
        assert files.index == 1

        await pilot.press("p")
        await pilot.pause()
        assert files.index == 0

        await pilot.press("s")
        await pilot.pause()
        assert first.staged is False
        assert files.index == 0


async def test_app_marks_already_staged_files(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert all(
            item.staged for item in app.query_one(FileList).children if isinstance(item, FileItem)
        )


async def test_app_commit_requires_staged_changes(repo: Path) -> None:
    write(repo, "README.md", "changed\n")
    git_repo = GitRepo(repo)
    left = Target.index()
    right = Target.worktree()
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("c")
        await pilot.pause()
        assert not isinstance(app.screen, CommitScreen)


async def test_app_prefills_cm_message(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(repo, "README.md", "changed\n")
    git(repo, "add", "-A")
    git_repo = GitRepo(repo)
    left = Target.commit("HEAD")
    right = Target.index()
    changes = git_repo.changes(left, right)
    monkeypatch.setattr("diffuse.commit.shutil.which", lambda command: "/usr/bin/cm")
    monkeypatch.setattr("diffuse.commit.load_cm_message", lambda repo: "feat: generated")

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("c")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert isinstance(app.screen, CommitScreen)
        assert app.screen.query_one(TextArea).text == "feat: generated"


async def test_commit_dialog_typing_does_not_stage(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("diffuse.commit.shutil.which", lambda command: None)
    write(repo, "README.md", "changed\n")
    git(repo, "add", "-A")
    git_repo = GitRepo(repo)
    left = Target.commit("HEAD")
    right = Target.index()
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("c")
        await pilot.pause()
        assert isinstance(app.screen, CommitScreen)
        await pilot.press("s")
        await pilot.pause()
        assert app.screen.query_one(TextArea).text == "s"
        assert git_repo.staged_paths() == {"README.md"}


async def test_app_commits_and_refreshes(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("diffuse.commit.shutil.which", lambda command: None)
    write(repo, "README.md", "changed\n")
    git_repo = GitRepo(repo)
    left = Target.index()
    right = Target.worktree()
    changes = git_repo.changes(left, right)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("s")
        await pilot.pause()
        await pilot.press("c")
        await pilot.pause()
        assert isinstance(app.screen, CommitScreen)

        app.screen.query_one(TextArea).text = "my commit message"
        await pilot.click("#commit")
        for _ in range(50):
            await pilot.pause(0.01)
            if not isinstance(app.screen, CommitScreen):
                break
        await app.workers.wait_for_complete()
        await pilot.pause()

        assert not isinstance(app.screen, CommitScreen)
        message = git(repo, "log", "-1", "--format=%s").stdout.decode().strip()
        assert message == "my commit message"
        assert app.title == "No changes"
        assert app.query_one(FileList).changes == []


async def test_app_toggles_sidebar(repo: Path) -> None:
    git_repo, changes, left, right = _make_changes(repo)

    app = DiffApp(git_repo, changes, left, right)
    async with app.run_test() as pilot:
        await pilot.pause()
        files = app.query_one(FileList)
        assert not files.has_class("-hidden")
        await pilot.press("S")
        await pilot.pause()
        assert files.has_class("-hidden")

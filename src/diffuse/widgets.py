"""List widget showing the changed files."""

from __future__ import annotations

import difflib
from math import ceil

from rich.text import Text
from textual import containers
from textual.app import ComposeResult
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button, Label, ListItem, ListView, Static
from textual_diff_view import DiffView

from diffuse.model import AskOptions, ChangeStatus, FileChange

ALL_CONTEXT = 1 << 30

_STATUS_STYLE: dict[ChangeStatus, str] = {
    ChangeStatus.ADDED: "bold green",
    ChangeStatus.DELETED: "bold red",
    ChangeStatus.MODIFIED: "bold yellow",
    ChangeStatus.RENAMED: "bold cyan",
    ChangeStatus.COPIED: "bold cyan",
    ChangeStatus.TYPE_CHANGED: "bold magenta",
    ChangeStatus.UNMERGED: "bold red",
    ChangeStatus.UNTRACKED: "bold green",
    ChangeStatus.UNKNOWN: "bold white",
}


def format_change(change: FileChange, *, staged: bool = False) -> Text:
    """Render a change as a coloured status letter plus its path."""
    text = Text()
    style = _STATUS_STYLE.get(change.status, "bold white")
    text.append(f"{change.status.single_letter} ", style=style)
    text.append(change.display_path, style="yellow" if staged else None)
    return text


def change_is_staged(change: FileChange, staged_paths: set[str]) -> bool:
    """Whether either side of ``change`` has staged modifications."""
    return any(path in staged_paths for path in (change.old_path, change.new_path) if path)


class FileItem(ListItem):
    """A single row in the :class:`FileList`."""

    def __init__(self, change: FileChange, *, staged: bool = False) -> None:
        super().__init__(Label(format_change(change, staged=staged)))
        self.change = change
        self.staged = staged

    def set_staged(self, staged: bool) -> None:
        """Mark the file staged or unstaged and refresh its label."""
        self.staged = staged
        self.query_one(Label).update(format_change(self.change, staged=staged))


class FileList(ListView):
    """Scrollable list of the files that differ."""

    def __init__(
        self,
        changes: list[FileChange],
        *,
        staged: set[str] | None = None,
        id: str | None = None,
        name: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(id=id, name=name, classes=classes)
        self.changes = changes
        self.staged_paths = staged or set()

    def on_mount(self) -> None:
        for change in self.changes:
            self.append(FileItem(change, staged=change_is_staged(change, self.staged_paths)))


class AskHeader(Widget):
    """Ask which direction to sync, above a file comparison."""

    DEFAULT_CSS = """
    AskHeader {
        height: auto;
        margin-top: 1;
        border-bottom: dashed $foreground 20%;
    }

    AskHeader .ask-split,
    AskHeader .ask-row {
        width: 1fr;
        height: 1;
        layout: horizontal;
    }

    AskHeader .ask-rows {
        width: 1fr;
        height: auto;
    }

    AskHeader .ask-cell {
        width: 1fr;
        height: 1;
        layout: horizontal;
    }

    AskHeader .ask-label {
        width: auto;
        height: 1;
        padding: 0 2 0 0;
        content-align: left middle;
    }

    AskHeader Button {
        width: auto;
        min-width: 0;
        height: 1;
        padding: 0 1;
        border: none !important;
    }
    """

    split: reactive[bool] = reactive(True, recompose=True)

    class Selected(Message):
        """Posted when one of the ask buttons is pressed."""

        def __init__(self, value: str) -> None:
            super().__init__()
            self.value = value

    def __init__(
        self,
        ask: AskOptions,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self.ask = ask

    def compose(self) -> ComposeResult:
        if self.split:
            with containers.Horizontal(classes="ask-split"):
                for index in range(2):
                    with containers.Horizontal(classes="ask-cell"):
                        yield from self._panel(index)
        else:
            with containers.Vertical(classes="ask-rows"):
                for index in range(2):
                    with containers.Horizontal(classes="ask-row"):
                        yield from self._panel(index)

    def _panel(self, index: int) -> ComposeResult:
        panel = self.ask.panels[index]
        yield Label(panel.label, classes="ask-label", markup=False)
        yield Button(
            panel.button_text,
            id=f"ask-{index}",
            variant="primary",
            compact=True,
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id is None or not event.button.id.startswith("ask-"):
            return
        event.stop()
        index = int(event.button.id.removeprefix("ask-"))
        self.post_message(self.Selected(self.ask.panels[index].return_value))


class ContextDiffView(DiffView):
    """A :class:`DiffView` with a configurable number of context lines."""

    context: reactive[int] = reactive(3, recompose=True)
    ignore_whitespace: reactive[bool] = reactive(False, recompose=True)
    _scroll_anchor: tuple[bool, bool, float, int] | None = None
    _last_finite_context: int = 3

    def __init__(
        self,
        path_original: str,
        path_modified: str,
        code_original: str,
        code_modified: str,
        *,
        context: int = 3,
        ignore_whitespace: bool = False,
        split: bool = True,
        annotations: bool = False,
        auto_split: bool = False,
        wrap: bool = False,
        show_title: bool = True,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(
            path_original,
            path_modified,
            code_original,
            code_modified,
            split=split,
            annotations=annotations,
            auto_split=auto_split,
            wrap=wrap,
            name=name,
            id=id,
            classes=classes,
        )
        self.show_title = show_title
        self._last_finite_context = context if context < ALL_CONTEXT else 3
        self.context = context
        self.ignore_whitespace = ignore_whitespace

    def compose(self) -> ComposeResult:
        if self.show_title:
            yield Static(self.get_title(), classes="title")
        if self.split:
            yield from self.compose_split()
        else:
            yield from self.compose_unified()

    def watch_context(self, context: int) -> None:
        if context < ALL_CONTEXT:
            self._last_finite_context = context
        self._grouped_opcodes = None
        self._scroll_anchor = self._capture_scroll_anchor()

    def watch_ignore_whitespace(self, ignore_whitespace: bool) -> None:
        self._grouped_opcodes = None
        self._highlighted_code_lines = None
        self._scroll_anchor = self._capture_scroll_anchor()

    async def recompose(self) -> None:
        await super().recompose()
        anchor = self._scroll_anchor
        self._scroll_anchor = None
        if anchor is not None:
            self.call_after_refresh(lambda: self._restore_scroll_anchor(anchor))

    def _capture_scroll_anchor(self) -> tuple[bool, bool, float, int] | None:
        container = self._scroll_container()
        if container is None:
            return None
        at_home = container.scroll_y <= 0
        return (
            not at_home and container.is_vertical_scroll_end,
            at_home,
            container.scroll_y,
            container.max_scroll_y,
        )

    def _restore_scroll_anchor(self, anchor: tuple[bool, bool, float, int]) -> None:
        container = self._scroll_container()
        if container is None:
            return
        at_end, at_home, scroll_y, max_scroll = anchor
        if at_end:
            container.scroll_end(animate=False)
        elif at_home:
            container.scroll_home(animate=False)
        elif max_scroll:
            ratio = scroll_y / max_scroll
            container.scroll_to(y=ratio * container.max_scroll_y, animate=False)

    def _scroll_container(self) -> containers.VerticalScroll | None:
        parent = self.parent
        return parent if isinstance(parent, containers.VerticalScroll) else None

    def _grouped_opcodes_for(self, context: int) -> list[list[tuple[str, int, int, int, int]]]:
        text_lines_a = self.code_original.splitlines()
        text_lines_b = self.code_modified.splitlines()
        if self.ignore_whitespace:
            sequence_matcher = difflib.SequenceMatcher(
                None,
                [_without_whitespace(line) for line in text_lines_a],
                [_without_whitespace(line) for line in text_lines_b],
                autojunk=True,
            )
        else:
            sequence_matcher = difflib.SequenceMatcher(
                lambda character: character in {" ", "\t"},
                text_lines_a,
                text_lines_b,
                autojunk=True,
            )
        return list(sequence_matcher.get_grouped_opcodes(context))

    @property
    def grouped_opcodes(self) -> list[list[tuple[str, int, int, int, int]]]:
        if self._grouped_opcodes is None:
            self._grouped_opcodes = self._grouped_opcodes_for(self.context)
        return self._grouped_opcodes

    def chunk_offsets(self) -> list[int]:
        """Scroll offsets of the first changed line in each diff chunk.

        Offsets are relative to the scroll container, so they can be passed
        directly to :meth:`~textual.widget.Widget.scroll_to`. Chunks are based
        on the current context, except in the all-lines view where they use the
        last finite context so that navigation remains useful.
        """
        groups = self._grouped_opcodes_for(self._last_finite_context)
        chunk_starts = {start for group in groups if (start := _first_change(group)) is not None}

        display_groups = self.grouped_opcodes
        group_widgets = list(self.query(".diff-group"))
        if len(group_widgets) != len(display_groups):
            return []

        offsets: list[int] = []
        for group_widget, opcodes in zip(group_widgets, display_groups, strict=True):
            offsets.extend(self._chunk_offsets_in_group(group_widget, opcodes, chunk_starts))
        return offsets

    def _chunk_offsets_in_group(
        self,
        group_widget: Widget,
        opcodes: list[tuple[str, int, int, int, int]],
        chunk_starts: set[tuple[str, int, int, int, int]],
    ) -> list[int]:
        base = self.virtual_region.y + group_widget.virtual_region.y
        rows = self._opcode_rows(group_widget, opcodes)
        offsets: list[int] = []
        row = 0
        for opcode, count in zip(opcodes, rows, strict=True):
            if opcode in chunk_starts:
                offsets.append(base + row)
            row += count
        return offsets

    def _opcode_rows(
        self,
        group_widget: Widget,
        opcodes: list[tuple[str, int, int, int, int]],
    ) -> list[int]:
        """Rows rendered by each opcode, accounting for split and wrap modes."""
        counts = [_opcode_lines(opcode, split=self.split) for opcode in opcodes]
        if not self.wrap:
            return counts

        heights = self._wrapped_line_heights(group_widget)
        if not heights:
            return counts

        rows: list[int] = []
        line = 0
        for count in counts:
            end = line + count
            rows.append(sum(heights[line:end]))
            line = end
        return rows

    def _wrapped_line_heights(self, group_widget: Widget) -> list[int]:
        codes = list(group_widget.query("DiffCode"))
        if not codes:  # pragma: no cover - layout not ready
            return []
        code = codes[0]
        visual = getattr(code, "content", None)
        annotations = getattr(visual, "annotations", None)
        code_lengths = getattr(visual, "code_lengths", None)
        width = code.size.width
        if annotations is None or code_lengths is None or not width:
            return []
        return [
            ceil(length / max(1, width - annotation.cell_length)) if length else 1
            for annotation, length in zip(annotations, code_lengths, strict=True)
        ]


def _without_whitespace(line: str) -> str:
    """A line key that ignores all whitespace, to hide whitespace-only changes."""
    return "".join(line.split())


def _first_change(
    group: list[tuple[str, int, int, int, int]],
) -> tuple[str, int, int, int, int] | None:
    for opcode in group:
        if opcode[0] != "equal":
            return opcode
    return None


def _opcode_lines(opcode: tuple[str, int, int, int, int], *, split: bool) -> int:
    tag, i1, i2, j1, j2 = opcode
    removed = i2 - i1
    added = j2 - j1
    if tag == "equal":
        return removed
    if tag == "delete":
        return removed
    if tag == "insert":
        return added
    return max(removed, added) if split else removed + added

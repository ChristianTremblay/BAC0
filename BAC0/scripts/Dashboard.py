#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# Copyright (C) 2015 by Christian Tremblay, P.Eng <christian.tremblay@servisys.com>
# Licensed under LGPLv3, see file LICENSE in this source tree.
#
"""
Dashboard.py - Terminal dashboard (Textual) running in the same asyncio loop as BAC0.

    await BAC0.dashboard(bacnet, globals())

Boxes: devices, tasks, points of a device, history plot, BAC0 log and command
results, with a Python command line (``await`` allowed) at the bottom. BAC0 keeps
running (polling, COV, tasks) while the boxes refresh. Ctrl+Q leaves the
dashboard and gives the terminal back.

Needs the optional packages textual and plotext: pip install BAC0[tui]
"""

import ast
import asyncio
import inspect
import itertools
import keyword
import logging
import math
import threading
import typing as t
from collections import deque
from contextlib import contextmanager
from datetime import datetime

from ..core.devices.Device import Device
from ..core.devices.Points import BooleanPoint, DateTimePoint, EnumPoint, NumericPoint
from ..core.devices.Trends import _TrendLog
from ..core.utils import display
from ..core.utils.lookfordependency import check_dependencies
from ..core.utils.notes import LogList, STDERR_HANDLER_NAME, STDOUT_HANDLER_NAME
from ..infos import __version__
from ..tasks.TaskManager import Task
from . import DashboardComplete, DashboardHelp

TEXTUAL = check_dependencies(["textual"])
INSTALL_HINT = "The dashboard needs textual and plotext: pip install BAC0[tui]"

HELP = """\
Python commands run here, with await (ex. dev = await BAC0.device('2:5', 5005, bacnet)).
  F1, ? or help()    find a command and put it in the command line (?write: search "write")
  right-click a discovered device (or c): connect to it
  show(dev)          show the points of a device (or click it in Devices)
                     then click a point or a trendLog: its history and properties
                     right-click a point (or w): write a value, or auto
  plot(dev['ZN-T'])  add points to the history plot      unplot() remove them
  ?task              how to run a function every N seconds
  clear()            clear this box       quit()  leave
Tab: complete a name (dev['ZN, bacnet.re).  Up / Down: command history.
Ctrl+Q: leave the dashboard.\
"""

_LEVEL_STYLES = {
    "DEBUG": "dim",
    "INFO": "green",
    "WARNING": "yellow",
    "ERROR": "bold red",
    "CRITICAL": "bold white on red",
}


class _DashboardLogHandler(logging.Handler):
    """Log records to the dashboard Log box (kept in a buffer until it exists)."""

    def __init__(self, level=logging.INFO):
        super().__init__(level)
        self.set_name("dashboard")
        self.app = None
        self.buffer: t.Deque[t.Any] = deque(maxlen=200)
        self._thread = threading.get_ident()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = display.Text()
            line.append(f"{record.levelname:<8}", style=_LEVEL_STYLES.get(record.levelname, ""))
            line.append(record.getMessage())
            if self.app is None or not self.app.is_running:
                self.buffer.append(line)
            elif threading.get_ident() == self._thread:
                self.app.write_log(line)
            else:
                self.app.call_from_thread(self.app.write_log, line)
        except Exception:
            self.handleError(record)


class _ResultsConsole:
    """Stands in for the rich console: what BAC0 prints goes to the Results box."""

    def __init__(self, app):
        self.app = app

    def print(self, *renderables, **kwargs) -> None:
        for renderable in renderables:
            self.app.write_result(renderable)


@contextmanager
def capture_bac0_output(app):
    """
    While the dashboard runs, BAC0 logs go to its Log box (instead of the
    terminal, which Textual owns) and BAC0 tables go to its Results box.
    Handlers are put back afterwards.
    """
    handler = _DashboardLogHandler()
    handler.app = app
    app.log_handler = handler
    removed = []
    for logger in list(LogList.LOGGERS):
        for each in list(logger.handlers):
            if each.get_name() in (STDOUT_HANDLER_NAME, STDERR_HANDLER_NAME):
                logger.removeHandler(each)
                removed.append((logger, each))
        logger.addHandler(handler)
    # Other libraries (bacpypes3...) log through the root logger
    root = logging.getLogger()
    root_handler = _DashboardLogHandler(logging.WARNING)
    root_handler.app = app
    root.addHandler(root_handler)
    try:
        with display.redirect_console(_ResultsConsole(app)), display.redirect_status(app):
            yield handler
    finally:
        root.removeHandler(root_handler)
        for logger in list(LogList.LOGGERS):
            logger.removeHandler(handler)
        for logger, each in removed:
            logger.addHandler(each)
        app.log_handler = None


def _write_effects(point) -> t.Tuple[str, str]:
    """What writing to a point and releasing it do, as in Point._setitem."""
    kind = str(point.properties.type).lower()
    if "value" in kind:
        return "Write at priority 16", "release priority 16 (null)"
    if "output" in kind:
        return "Override at priority 8", "release priority 8 (null)"
    return "Simulate: out of service, then write the value", "back in service"


if TEXTUAL:
    from textual import events
    from textual.actions import SkipAction
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
    from textual.coordinate import Coordinate
    from textual.css.query import NoMatches
    from textual.screen import ModalScreen
    from textual.widgets import (
        Button,
        DataTable,
        Footer,
        Input,
        OptionList,
        ProgressBar,
        RadioButton,
        RadioSet,
        RichLog,
        Static,
    )
    from textual.widgets.option_list import Option

    class HeaderBar(Horizontal):
        """
        One line on top: BAC0 badge, version, this device, and an activity bar
        (animated while a command or a BAC0 operation like a discovery runs).
        """

        DEFAULT_CSS = """
        HeaderBar {
            dock: top;
            height: 1;
            background: $panel;
        }
        HeaderBar #brand { width: auto; background: $accent; color: $text; text-style: bold; padding: 0 1; }
        HeaderBar #version { width: auto; color: $accent; text-style: bold; padding: 0 1; }
        HeaderBar #identity { width: 1fr; color: $text-muted; }
        HeaderBar #activity-label { width: auto; max-width: 60; padding: 0 1; color: $text-muted; }
        HeaderBar #activity { width: auto; }
        HeaderBar #activity Bar { width: 20; }
        HeaderBar #clock { width: auto; padding: 0 1; color: $text-muted; }
        """

        def __init__(self, identity: str, **kwargs):
            super().__init__(**kwargs)
            self.identity = identity

        def compose(self) -> ComposeResult:
            yield Static("BAC0", id="brand")
            yield Static(__version__, id="version")
            yield Static(self.identity, id="identity")
            yield Static("", id="activity-label")
            yield ProgressBar(total=None, show_percentage=False, show_eta=False, id="activity")
            yield Static("", id="clock")

        def show_activity(self, label: t.Optional[str]) -> None:
            """Animated bar with a label while busy; "ready" when label is None."""
            bar = self.query_one("#activity", ProgressBar)
            text = self.query_one("#activity-label", Static)
            if label is None:
                bar.display = False
                text.update(display.Text.assemble(("\u25cf ", "green"), ("ready", "dim")))
            else:
                bar.display = True
                text.update(display.Text(label, overflow="ellipsis", no_wrap=True))

        def tick(self) -> None:
            for clock in self.query("#clock").results(Static):  # none while closing
                clock.update(datetime.now().strftime("%H:%M:%S"))

    class CommandInput(Input):
        """Input with a command history (Up / Down) and Tab completion."""

        BINDINGS = [
            Binding("up", "history(-1)", "Previous", show=False),
            Binding("down", "history(1)", "Next", show=False),
            Binding("tab", "complete(1)", "Complete", show=False),
            Binding("shift+tab", "complete(-1)", "Complete", show=False),
            Binding("escape", "close_completions", "Close", show=False),
        ]

        def __init__(self, namespace: t.Dict[str, t.Any], **kwargs):
            super().__init__(**kwargs)
            self.namespace = namespace
            self.history: t.List[str] = []
            self.position = 0
            self.completion: t.Optional[DashboardComplete.Completion] = None
            self.choice = -1  # in completion.names; -1: only their common start is typed
            self._completed: t.Tuple[str, int] = ("", 0)  # line and cursor left by Tab

        def action_complete(self, step: int) -> None:
            """
            Complete the word at the cursor. With several names: type what they
            have in common and list them, then each Tab gives the next one.
            """
            if not self.value.strip():
                raise SkipAction()  # Tab moves to the next box
            if self.completion and self._completed == (self.value, self.cursor_position):
                self.choice += step
                if self.choice < 0 and step < 0:
                    self.choice = len(self.completion.names) - 1
                self.choice %= len(self.completion.names)
                self._put(self.completion.names[self.choice], self.completion.closing)
                return
            typed = self.value[: self.cursor_position]
            found = DashboardComplete.complete(typed, self.namespace)
            self.completion = None
            self.choice = -1
            if len(found.names) == 1:
                self.completion = found
                self._put(found.names[0], found.closing)
                self.completion = None
            elif found.names:
                self.completion = found
                word = typed[found.start :]
                common = DashboardComplete.common_prefix(found.names)
                self._put(common if word.lower() in common.lower() else word)
            self.show_completions()

        def _put(self, name: str, closing: str = "") -> None:
            """Replace the word being completed."""
            before = self.value[: self.completion.start]
            after = self.value[self.cursor_position :]
            if closing and after.startswith(closing[0]):  # already closed
                closing = ""
            self.value = before + name + closing + after
            self.cursor_position = len(before + name + closing)
            self._completed = (self.value, self.cursor_position)
            self.show_completions()

        def show_completions(self) -> None:
            self.app.query_one(CompletionList).show(self.completion, self.choice)

        def on_input_changed(self) -> None:
            # Any other edit ends the completion (messages are queued: compare
            # with the line as it is now)
            if self.completion and self._completed[0] != self.value:
                self.close_completions()

        def action_close_completions(self) -> None:
            if not self.completion:
                raise SkipAction()
            self.close_completions()

        def close_completions(self) -> None:
            self.completion = None
            self.show_completions()

        def remember(self, command: str) -> None:
            if command and (not self.history or self.history[-1] != command):
                self.history.append(command)
            self.position = len(self.history)

        def action_history(self, step: int) -> None:
            if not self.history:
                return
            self.position = max(0, min(len(self.history), self.position + step))
            self.value = (
                self.history[self.position] if self.position < len(self.history) else ""
            )
            self.cursor_position = len(self.value)

    class CompletionList(Static):
        """Names found by Tab, over the boxes and just above the command line."""

        MAX_NAMES = 60

        def show(self, completion: t.Optional[DashboardComplete.Completion], choice: int) -> None:
            self.display = completion is not None
            if completion is None:
                return
            names = completion.names
            first = max(0, choice - self.MAX_NAMES + 1)
            text = display.Text()
            for index, name in enumerate(names[first : first + self.MAX_NAMES], first):
                text.append(name.replace(" ", "\u00a0"), style="reverse" if index == choice else "")
                text.append("  ")
            more = len(names) - first - self.MAX_NAMES
            if more > 0:
                text.append(f"(+{more})", style="dim")
            self.update(text)

    class HelpScreen(ModalScreen[t.Optional[str]]):
        """
        Interactive help: type to search the commands, Enter returns the
        highlighted one (None with Escape). Nothing is executed here.
        """

        DEFAULT_CSS = """
        HelpScreen { align: center middle; }
        HelpScreen #help-box {
            width: 90%;
            max-width: 130;
            height: 90%;
            border: round $accent;
            border-title-style: bold;
            background: $surface;
        }
        HelpScreen #help-list { height: 1fr; border: none; }
        HelpScreen #help-details { height: auto; min-height: 7; max-height: 60%; padding: 0 1; border-top: solid $primary; }
        """
        BINDINGS = [
            Binding("escape,f1", "dismiss", "Close"),
            Binding("up", "move('cursor_up')", "Previous", show=False),
            Binding("down", "move('cursor_down')", "Next", show=False),
            Binding("pageup", "move('page_up')", "Page up", show=False),
            Binding("pagedown", "move('page_down')", "Page down", show=False),
            # The keys of the app don't work in a modal screen
            Binding("ctrl+q", "app.quit", "Quit"),
        ]

        def __init__(self, text: str = ""):
            super().__init__()
            self.text = text
            self.entries: t.List[DashboardHelp.HelpEntry] = []

        def compose(self) -> ComposeResult:
            with Vertical(id="help-box") as box:
                box.border_title = "Help"
                box.border_subtitle = "Enter: put in the command line   Up / Down: choose   Esc: close"
                yield Input(self.text, placeholder="Search (ex. write, override, discover)", id="help-search")
                yield OptionList(id="help-list")
                yield Static(id="help-details")

        def on_mount(self) -> None:
            self.query_one("#help-search", Input).focus()
            self.show_entries(self.text)

        def show_entries(self, text: str) -> None:
            self.entries = DashboardHelp.search(text)
            width = max((len(e.command) for e in self.entries if len(e.command) <= 50), default=0)
            options: t.List[Option] = []
            topic = None
            for index, entry in enumerate(self.entries):
                if entry.topic != topic:
                    topic = entry.topic
                    options.append(Option(display.Text(topic, style="bold"), disabled=True))
                line = display.Text(no_wrap=True, overflow="ellipsis")
                line.append(f"  {entry.command:<{width}}  ", style="cyan")
                line.append(entry.summary)
                options.append(Option(line, id=str(index)))
            choices = self.query_one("#help-list", OptionList)
            choices.clear_options()
            choices.add_options(options)
            if self.entries:
                choices.highlighted = 1  # 0 is the topic
            else:
                self.query_one("#help-details", Static).update(
                    display.Text("No command found. Try fewer words.", style="yellow")
                )

        def action_move(self, action: str) -> None:
            """Move in the list while the search keeps the focus."""
            getattr(self.query_one("#help-list", OptionList), f"action_{action}")()

        def on_input_changed(self, event: Input.Changed) -> None:
            event.stop()
            self.show_entries(event.value)

        def on_input_submitted(self, event: Input.Submitted) -> None:
            event.stop()  # not a command for the dashboard
            option = self.query_one("#help-list", OptionList).highlighted_option
            if option is not None and option.id is not None:
                self.dismiss(self.entries[int(option.id)].command)

        def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
            event.stop()
            self.dismiss(self.entries[int(event.option.id)].command)

        def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
            event.stop()
            # Messages are queued: the list may have changed since this one
            option = self.query_one("#help-list", OptionList).highlighted_option
            if option is None or option.id is None:
                return
            entry = self.entries[int(option.id)]
            text = display.Text(entry.command, style="bold cyan")
            text.append(f"\n{entry.summary}", style="not bold default")
            if entry.details:
                text.append(f"\n{entry.details}", style="not bold dim default")
            self.query_one("#help-details", Static).update(text)

    class Dialog(ModalScreen):
        """Small window over the boxes: a question, an error line and buttons."""

        DEFAULT_CSS = """
        Dialog { align: center middle; }
        Dialog .dialog-box {
            width: 70;
            max-width: 95%;
            height: auto;
            max-height: 90%;
            border: round $accent;
            border-title-style: bold;
            background: $surface;
            padding: 0 1;
        }
        Dialog .dialog-error { color: $error; height: auto; }
        Dialog .dialog-buttons { height: auto; }
        Dialog Button { margin-right: 2; }
        """
        BINDINGS = [
            Binding("escape", "dismiss", "Close"),
            # The keys of the app don't work in a modal screen
            Binding("ctrl+q", "app.quit", "Quit"),
        ]

        def on_input_submitted(self, event: Input.Submitted) -> None:
            event.stop()  # not a command for the dashboard
            self.submit()

        def submit(self) -> None:
            """Close with the value, or say what is wrong with it."""
            try:
                self.dismiss(self.answer())
            except ValueError as error:
                self.query_one(".dialog-error", Static).update(display.Text(str(error)))

        def answer(self) -> t.Any:
            """What the screen returns; ValueError when it is not valid."""
            raise NotImplementedError

    class ConnectScreen(Dialog):
        """
        Name of the variable for a discovered device. Returns the name, or None
        when cancelled. Nothing is sent here.
        """

        def __init__(self, device_id: str, command: t.Callable[[str], str], check: t.Callable[[str], None]):
            super().__init__()
            self.device_id = device_id
            self.command = command  # name -> command that will run
            self.check = check  # ValueError when the name can't be used

        def compose(self) -> ComposeResult:
            name = f"dev_{self.device_id}"
            with Vertical(id="connect-box", classes="dialog-box") as box:
                box.border_title = f"Connect to device {self.device_id}"
                box.border_subtitle = "Esc: cancel"
                yield Static("Name of the variable in the command line:")
                yield Input(name, id="connect-name")
                yield Static(display.Text(self.command(name), style="dim"), id="connect-command")
                yield Static("", id="connect-error", classes="dialog-error")
                with Horizontal(classes="dialog-buttons"):
                    yield Button("Connect", id="connect", variant="primary")
                    yield Button("Cancel", id="cancel")

        def on_mount(self) -> None:
            self.query_one("#connect-name").focus()

        def on_input_changed(self, event: Input.Changed) -> None:
            event.stop()
            self.query_one("#connect-command", Static).update(
                display.Text(self.command(event.value.strip()), style="dim")
            )

        def on_button_pressed(self, event: Button.Pressed) -> None:
            event.stop()
            if event.button.id == "connect":
                self.submit()
            else:
                self.dismiss(None)

        def answer(self) -> str:
            name = self.query_one("#connect-name", Input).value.strip()
            self.check(name)
            return name

    class WriteScreen(Dialog):
        """
        Value to write to a point, or "auto" to release it. Returns (value,), or
        None when cancelled. Nothing is written here.
        """

        DEFAULT_CSS = """
        WriteScreen #write-states { width: 100%; height: auto; max-height: 12; }
        """

        def __init__(self, point):
            super().__init__()
            self.point = point
            # (text, value to write) of each state; empty: the value is typed
            self.states: t.List[t.Tuple[str, t.Any]] = []
            names = point.properties.units_state
            if isinstance(point, BooleanPoint):
                off, on = names if names and len(names) == 2 else ("OFF", "ON")
                self.states = [(f"inactive: {off}", False), (f"active: {on}", True)]
            elif isinstance(point, EnumPoint):
                self.states = [(f"{i}: {name}", i) for i, name in enumerate(names or [], 1)]

        def _current_state(self) -> t.Any:
            """Value of the state the point is in, as far as BAC0 knows."""
            if self.point.lastValue is None:
                return None
            number = str(self.point.lastValue).split(":")[0].strip()
            return number == "1" if isinstance(self.point, BooleanPoint) else number

        def compose(self) -> ComposeResult:
            write, release = _write_effects(self.point)
            with Vertical(id="write-box", classes="dialog-box") as box:
                box.border_title = "Write to a point"
                box.border_subtitle = "Esc: cancel"
                yield Static(display.point_line(self.point), id="write-point")
                yield Static(display.Text(f"{write}. Auto: {release}.", style="dim"), id="write-effects")
                if self.states:
                    current = str(self._current_state())
                    with RadioSet(id="write-states"):
                        for text, value in self.states:
                            yield RadioButton(display.Text(text), value=str(value) == current)
                else:
                    yield Input(placeholder="Value", id="write-value")
                yield Static("", id="write-error", classes="dialog-error")
                with Horizontal(classes="dialog-buttons"):
                    yield Button("Write", id="write", variant="primary")
                    yield Button("Auto", id="auto")
                    yield Button("Cancel", id="cancel")

        def on_mount(self) -> None:
            self.query_one("#write-states" if self.states else "#write-value").focus()

        def on_button_pressed(self, event: Button.Pressed) -> None:
            event.stop()
            if event.button.id == "write":
                self.submit()
            else:
                self.dismiss(("auto",) if event.button.id == "auto" else None)

        def answer(self) -> t.Tuple[t.Any]:
            return (self.value(),)

        def value(self) -> t.Any:
            if self.states:
                index = self.query_one("#write-states", RadioSet).pressed_index
                if index < 0:
                    raise ValueError("Choose a state")
                return self.states[index][1]
            text = self.query_one("#write-value", Input).value.strip()
            if not text:
                raise ValueError("Type a value")
            if isinstance(self.point, EnumPoint):
                if not text.isdigit():
                    raise ValueError("Type the number of the state")
                return int(text)
            if isinstance(self.point, NumericPoint):
                text = text.replace(",", ".")
                try:
                    valid = math.isfinite(float(text))
                except ValueError:
                    valid = False
                if not valid:
                    raise ValueError("Type a number")
            return text

    class ClickTable(DataTable):
        """
        Table of rows where one click selects (DataTable wants a second one), and
        a right-click calls ask(row).
        """

        def ask(self, row: int) -> None:
            raise NotImplementedError

        def action_ask(self) -> None:
            if self.is_valid_row_index(self.cursor_row):
                self.ask(self.cursor_row)

        def on_click(self, event: events.Click) -> None:
            if event.button == 3:
                event.prevent_default()
                event.stop()
                row = event.style.meta.get("row", -1)
                if self.is_valid_row_index(row):
                    self.move_cursor(row=row, scroll=False)
                    self.ask(row)
                return
            # Runs before the handler of DataTable, which selects the cell clicked
            # when the cursor is already on it
            meta = event.style.meta
            if "row" in meta and "column" in meta:
                clicked = Coordinate(meta["row"], meta["column"])
                if self.is_valid_coordinate(clicked):
                    self.cursor_coordinate = clicked

    class PointsTable(ClickTable):
        """Points of a device: a right-click, or w, asks for a value to write."""

        BINDINGS = [Binding("w", "ask", "Write / auto")]

        def ask(self, row: int) -> None:
            self.app.ask_value(row)

    class DevicesTable(ClickTable):
        """Devices: a right-click, or c, connects to a discovered device."""

        BINDINGS = [Binding("c", "ask", "Connect")]

        def ask(self, row: int) -> None:
            key = self.coordinate_to_cell_key(Coordinate(row, 0)).row_key.value
            self.app.ask_connect(key)

    class PlotBox(Static):
        """History plot of the points given to plot(); redrawn at its size."""

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.points: t.List[t.Any] = []

        def redraw(self) -> None:
            if not self.points:
                self.update(display.Text("plot(dev['ZN-T']) to plot a history", style="dim"))
                return
            width, height = self.content_size
            self.update(display.history_plot(self.points, width, height))

        def on_resize(self) -> None:
            self.redraw()

    class DashboardApp(App):
        """BAC0 dashboard. Create it with BAC0.dashboard(bacnet)."""

        TITLE = "BAC0"
        CSS = """
        Grid {
            grid-size: 2 3;
            grid-columns: 2fr 3fr;
            grid-rows: 1fr 1fr 1fr;
        }
        .box {
            border: round $primary;
            border-title-style: bold;
            height: 100%;
        }
        #devices:focus-within, #points-box:focus-within, #results:focus, #log:focus {
            border: round $accent;
        }
        #points { height: 1fr; display: none; }
        #command { dock: bottom; }
        Screen { layers: default completions; }
        CompletionList {
            layer: completions;
            dock: bottom;
            margin: 0 0 3 0;
            height: auto;
            max-height: 10;
            padding: 0 1;
            border: round $accent;
            background: $surface;
            display: none;
        }
        """
        BINDINGS = [
            Binding("f1", "help", "Help"),
            Binding("ctrl+q", "quit", "Quit"),
            Binding("ctrl+l", "clear_results", "Clear results"),
        ]

        def __init__(
            self,
            bacnet,
            namespace: t.Optional[t.Dict[str, t.Any]] = None,
            refresh: float = 1.0,
            discover: bool = False,
        ):
            super().__init__()
            self.bacnet = bacnet
            self.discover_on_start = discover
            self.discovering = False  # the discovery done when the dashboard opens
            self.refresh_delay = refresh
            self.selected_device = None
            self.selected_point = None
            self._shown_points: t.List[t.Any] = []  # rows of the Points box
            self._point_rows: t.List[t.Tuple[t.Any, ...]] = []  # and their cells
            self._reading_points: t.Set[int] = set()  # id() of the points being read
            self._connecting: t.Set[str] = set()  # instances of the devices being connected
            self.log_handler: t.Optional[_DashboardLogHandler] = None
            # what is running (commands, BAC0 operations): token -> label
            self._activities: t.Dict[int, str] = {}
            self._activity_ids = itertools.count(1)
            self._devices_signature: t.Tuple = ()
            import BAC0

            self.namespace = namespace if namespace is not None else {}
            self.namespace.setdefault("bacnet", bacnet)
            self.namespace.setdefault("BAC0", BAC0)
            self.namespace.setdefault("asyncio", asyncio)
            self.namespace.update(
                show=self.show,
                plot=self.plot,
                unplot=self.unplot,
                clear=self.action_clear_results,
                help=self.help,
                quit=self.exit,
            )

        # --- layout -----------------------------------------------------------

        def compose(self) -> ComposeResult:
            ip = self.bacnet.localIPAddr
            identity = (
                f"{self.bacnet.localObjName} \u00b7 device {self.bacnet.Boid} \u00b7 "
                f"{ip.addrTuple[0]}/{ip.network.prefixlen}:{ip.addrPort}"
            )
            yield HeaderBar(identity, id="header")
            with Grid():
                yield DevicesTable(id="devices", classes="box", cursor_type="row", zebra_stripes=True)
                with Vertical(id="points-box", classes="box"):
                    yield Static(
                        display.Text("show(dev), or select a registered device in Devices", style="dim"),
                        id="points-hint",
                    )
                    yield PointsTable(id="points", cursor_type="row", zebra_stripes=True)
                with VerticalScroll(id="tasks-box", classes="box"):
                    yield Static(id="tasks")
                yield PlotBox(id="plot", classes="box")
                yield RichLog(id="log", classes="box", max_lines=1000, wrap=True, min_width=20)
                yield RichLog(id="results", classes="box", max_lines=2000, wrap=True, min_width=20)
            yield CommandInput(self.namespace, id="command", placeholder=">>> Python command (await allowed), F1 or ? for help")
            yield Footer()
            yield CompletionList(markup=False)

        def on_mount(self) -> None:
            devices = self.query_one("#devices", DataTable)
            devices.border_title = "Devices"
            devices.add_columns("Device ID", "Name", "Address", "Network", "State")
            self.query_one("#points-box").border_title = "Points"
            self.query_one("#points", DataTable).add_columns(*display.POINT_COLUMNS)
            self.query_one("#tasks-box").border_title = "Tasks"
            self.query_one("#plot").border_title = "History"
            self.query_one("#log").border_title = "BAC0 log"
            self.query_one("#results").border_title = "Results"
            self.show_activity()
            self.set_interval(1, self.query_one(HeaderBar).tick)
            self.query_one(HeaderBar).tick()
            if self.log_handler is not None:
                while self.log_handler.buffer:
                    self.write_log(self.log_handler.buffer.popleft())
            self.write_result(display.Text(HELP, style="dim"))
            self.refresh_boxes()
            self.set_interval(self.refresh_delay, self.refresh_boxes)
            self.query_one("#command", CommandInput).focus()
            # Nothing to look for when the dashboard is opened again
            if self.discover_on_start and not self.bacnet.discoveredDevices:
                self.run_worker(self.discover_devices(), group="discovery")

        async def discover_devices(self) -> None:
            """
            Discovery done when the dashboard opens. The activity bar shows its
            steps (display.status), the Devices title and Results tell the rest.
            """
            self.discovering = True
            self.show_devices_title()
            self.write_result(
                display.Text(
                    "Looking for BACnet devices, as bacnet.discover() does. "
                    "You can type commands in the meantime.",
                    style="cyan",
                )
            )
            try:
                while not self.bacnet._initialized:  # BAC0.start() just called in the REPL
                    await asyncio.sleep(0.1)
                await self.bacnet._discover()
            except Exception as error:
                self.write_result(
                    display.Text(f"Discovery failed: {type(error).__name__}: {error}", style="bold red")
                )
                return
            finally:
                self.discovering = False
                if self.is_running:
                    self.refresh_devices()
                    self.show_devices_title()
            count = len(self.bacnet.discoveredDevices or {})
            if count:
                text = display.Text(
                    f"Discovery done: {count} device{'s' if count > 1 else ''} found. "
                    "Right-click one in Devices (or press c) to connect to it.",
                    style="green",
                )
            else:
                text = display.Text(
                    "Discovery done: no device found. Check the IP address and the port of BAC0 "
                    "(top line), then try again with bacnet.discover(). ?discover shows the options.",
                    style="yellow",
                )
            self.write_result(text)

        # --- activity bar (also the sink of display.status) ------------------

        def begin(self, label: str) -> int:
            token = next(self._activity_ids)
            self._activities[token] = label
            self.show_activity()
            return token

        def update(self, token: int, label: str) -> None:
            if token in self._activities:
                self._activities[token] = label
                self.show_activity()

        def end(self, token: int) -> None:
            self._activities.pop(token, None)
            self.show_activity()

        def show_activity(self) -> None:
            if not self.is_running:
                return
            try:
                header = self.query_one(HeaderBar)
            except Exception:  # not composed yet
                return
            if not self._activities:
                header.show_activity(None)
                return
            label = list(self._activities.values())[-1]
            more = len(self._activities) - 1
            header.show_activity(f"{label} (+{more})" if more else label)

        # --- output -----------------------------------------------------------

        def write_log(self, line) -> None:
            self.query_one("#log", RichLog).write(line)

        def write_result(self, renderable) -> None:
            self.query_one("#results", RichLog).write(renderable)

        def action_help(self, text: str = "") -> None:
            """Open the interactive help; the command chosen goes to the command line."""
            if isinstance(self.screen, HelpScreen):
                return
            self.push_screen(HelpScreen(text), self._insert_command)

        def _insert_command(self, command: t.Optional[str]) -> None:
            line = self.query_one("#command", CommandInput)
            line.focus()
            if command is not None:
                line.value = command
                line.cursor_position = len(command)

        def action_clear_results(self) -> None:
            self.query_one("#results", RichLog).clear()

        # --- helpers available in the command line -----------------------------

        def help(self, subject: t.Any = "") -> None:
            """
            Open the interactive help, with a text to search: help('write').
            With a function or an object, show its help in Results: help(bacnet.read)
            """
            if isinstance(subject, str):
                self.action_help(subject)
                return
            if not (inspect.isroutine(subject) or inspect.isclass(subject) or inspect.ismodule(subject)):
                subject = type(subject)
            title = getattr(subject, "__name__", str(subject))
            if not inspect.ismodule(subject):
                try:
                    title += str(inspect.signature(subject))
                except (TypeError, ValueError):  # some builtins have no signature
                    pass
            if inspect.iscoroutinefunction(subject):
                title = f"await {title}"
            text = display.Text(title, style="bold cyan")
            text.append(f"\n{inspect.getdoc(subject) or 'No description'}", style="not bold default")
            self.write_result(text)

        def show(self, device) -> None:
            """Show the points of a device in the Points box."""
            self.selected_device = device
            self.refresh_points()

        def plot(self, *points) -> None:
            """Add points to the History box (the records of a trendLog are read first)."""
            box = self.query_one(PlotBox)
            for point in points:
                # Not "in": == compares the values of points, and can read them
                if not any(point is each for each in box.points):
                    box.points.append(point)
                if isinstance(point, _TrendLog) and id(point) not in self._reading_points:
                    self._reading_points.add(id(point))
                    self.run_worker(self.read_trend(point), group="properties")
            box.redraw()

        def unplot(self, *points) -> None:
            """Remove points from the History box (all of them without argument)."""
            box = self.query_one(PlotBox)
            box.points = [p for p in box.points if points and not any(p is each for each in points)]
            box.redraw()

        def select_point(self, point) -> None:
            """Show the history of a point (alone) and its BACnet properties."""
            self.selected_point = point
            self.unplot()
            self.plot(point)
            if isinstance(point, _TrendLog):  # plot() reads it
                return
            if id(point) not in self._reading_points:
                self._reading_points.add(id(point))
                self.run_worker(self.show_properties(point), group="properties")

        async def read_trend(self, trend) -> None:
            """Read the new records of a trendLog, then plot them."""
            name = f"{trend.properties.device.properties.name}/{trend.properties.name}"
            problem = None
            token = self.begin(f"Reading {name}")
            try:
                if display.device_state(trend.properties.device)[0] in ("offline", "disconnected"):
                    problem = "the device is offline"
                else:
                    await trend.history
            except Exception as error:
                problem = str(error) or type(error).__name__
            finally:
                self._reading_points.discard(id(trend))
                self.end(token)
            box = self.query_one(PlotBox)
            if not any(trend is each for each in box.points):  # removed since
                return
            if problem:
                self.write_result(display.Text(f"Records of {name} not read: {problem}.", style="yellow"))
            self.write_result(display.trendlog_table(trend))
            self.refresh_points()
            box.redraw()

        async def show_properties(self, point) -> None:
            """Read the BACnet properties of a point and show them in Results."""
            name = f"{point.properties.device.properties.name}/{point.properties.name}"
            known = point.properties.bacnet_properties
            problem = None
            token = self.begin(f"Reading the properties of {name}")
            try:
                if display.device_state(point.properties.device)[0] == "offline":
                    problem = "the device is offline"
                else:
                    # readMultiple can return nothing when there is no answer
                    point.properties.bacnet_properties = {}
                    await point.update_bacnet_properties()
                    if not point.properties.bacnet_properties:
                        problem = "no answer"
            except Exception as error:
                # The point wraps the error in an Exception without its type
                cause = error.__context__ or error
                problem = f"{type(cause).__name__}: {cause}".rstrip(": ")
            finally:
                if not point.properties.bacnet_properties:
                    point.properties.bacnet_properties = known
                self._reading_points.discard(id(point))
                self.end(token)
            if self.selected_point is not point:  # another one selected since
                return
            if problem:
                last = " Last properties read:" if known else ""
                self.write_result(
                    display.Text(f"Properties of {name} not read: {problem}.{last}", style="yellow")
                )
            if point.properties.bacnet_properties:
                self.write_result(display.point_properties_table(point))

        def ask_connect(self, key: str) -> None:
            """Ask for a variable name, then connect to a discovered device."""
            for device in self.bacnet.registered_devices:
                if str(device.properties.device_id) == key:
                    names = [name for name, value in self.namespace.items() if value is device and name != "_"]
                    known = f" It is {names[0]} in the command line." if names else ""
                    self.write_result(display.Text(f"Already connected to device {key}.{known}", style="yellow"))
                    return
            if key in self._connecting:
                self.write_result(display.Text(f"Already connecting to device {key}.", style="yellow"))
                return
            address = next(
                (
                    str(each["address"])
                    for each in (self.bacnet.discoveredDevices or {}).values()
                    if str(each["object_instance"][1]) == key
                ),
                None,
            )
            if address is None:
                return
            # With several BAC0 applications, "bacnet" can be another one
            network = "bacnet"
            if self.namespace.get(network) is not self.bacnet:
                network = next((n for n, value in self.namespace.items() if value is self.bacnet), network)

            def command(name: str) -> str:
                return f"{name} = await BAC0.device({address!r}, {key}, {network})"

            def check(name: str) -> None:
                if not name.isidentifier() or keyword.iskeyword(name):
                    raise ValueError("Not a valid name: use letters, digits and _, not a digit first")
                used = self.namespace.get(name)
                # The same device, disconnected since or never reached, can be replaced
                if name in self.namespace and not (
                    isinstance(used, Device) and str(used.properties.device_id) == key
                ):
                    raise ValueError(f"{name} is already used: choose another name")

            def answered(name: t.Optional[str]) -> None:
                if name is not None and key not in self._connecting:
                    self._connecting.add(key)
                    self.run_worker(self.connect_device(key, name, command(name)), group="commands")

            self.push_screen(ConnectScreen(key, command, check), answered)

        async def connect_device(self, key: str, name: str, command: str) -> None:
            """Run the command that connects to a device, then show its points."""
            before = self.namespace.get(name)
            self.query_one("#command", CommandInput).remember(command)
            self.write_result(display.Text(f">>> {command}", style="bold cyan"))
            try:
                await self.run_command(command)
            finally:
                self._connecting.discard(key)
            device = self.namespace.get(name)
            if device is before:  # run_command showed the error
                return
            if any(device is each for each in self.bacnet.registered_devices):
                count = len(device.points)
                self.write_result(
                    display.Text(f"Connected: {name} is {device.properties.name} ({count} points).", style="green")
                )
                self.show(device)
            else:
                self.write_result(
                    display.Text(f"No answer from device {key}: see the BAC0 log. Right-click it to try again.", style="yellow")
                )

        def ask_value(self, row: int) -> None:
            """Ask for a value to write to a point of the Points box, or auto."""
            if row >= len(self._shown_points):
                return
            point = self._shown_points[row]
            problem = None
            if isinstance(point, _TrendLog):
                problem = "it is a trendLog"
            elif display.device_state(point.properties.device)[0] in ("offline", "disconnected"):
                problem = "the device is offline"
            elif isinstance(point, DateTimePoint):
                problem = "BAC0 can't write dates yet"
            if problem:
                self.write_result(
                    display.Text(f"Can't write to {point.properties.name}: {problem}.", style="yellow")
                )
                return

            def answered(answer: t.Optional[t.Tuple[t.Any]]) -> None:
                if answer is not None:
                    self.run_worker(self.write_point(point, answer[0]), group="writes")

            self.push_screen(WriteScreen(point), answered)

        async def write_point(self, point, value) -> None:
            """
            Write, override or simulate, as dev['point'] = value does, or release
            the point ("auto"), then show the value read after that.
            """
            name = f"{point.properties.device.properties.name}/{point.properties.name}"
            kind = str(point.properties.type).lower()
            is_input = not ("value" in kind or "output" in kind)
            release = isinstance(value, str) and value == "auto"
            action = "Auto" if release else f"Write {value}"
            token = self.begin(f"{action}: {name}")
            try:
                if release and "value" in kind:  # _set refuses auto for a value
                    refused = await point.write("null", priority=16)
                else:
                    if is_input and point.properties.simulated[0]:
                        # Write even if BAC0 believes it already simulates this value
                        point.properties.simulated = (True, None)
                    refused = await point._set(value)
                if is_input:  # write() reads the value of the others
                    point._cache["_previous_read"] = (None, None)
                    await point.value
            except Exception as error:
                self.write_result(
                    display.Text(f"{action}: {name}: {str(error) or type(error).__name__}", style="bold red")
                )
                return
            finally:
                self.end(token)
            if refused is not None:
                self.write_result(
                    display.Text(f"{action}: {name}: refused by the device: {refused}", style="bold red")
                )
                return
            write_effect, release_effect = _write_effects(point)
            text = display.Text(f"{action} sent ({release_effect if release else write_effect}). ", style="green")
            text.append("Now ", style="not bold default")
            text.append_text(display.point_line(point))
            self.write_result(text)
            self.refresh_points()

        # --- refresh ------------------------------------------------------------

        def refresh_boxes(self) -> None:
            try:
                self.refresh_devices()
                self.query_one("#tasks", Static).update(display.tasks_table(Task.tasks, title=""))
                self.query_one("#tasks-box").border_title = f"Tasks ({len(Task.tasks)})"
                self.refresh_points()
                self.query_one(PlotBox).redraw()
            except NoMatches:  # the boxes are being removed: the dashboard is closing
                pass

        def _device_rows(self) -> t.List[t.Tuple[str, ...]]:
            rows: t.Dict[str, t.List[t.Any]] = {}
            for each in (self.bacnet.discoveredDevices or {}).values():
                _, instance = each["object_instance"]
                rows[str(instance)] = [
                    str(instance),
                    "",
                    str(each["address"]),
                    display._network_label(each.get("network_number")),
                    display.Text("discovered", style="dim"),
                ]
            for device in self.bacnet.registered_devices:
                key = str(device.properties.device_id)
                state, _, color = display.device_state(device)
                row = rows.setdefault(key, [key, "", str(device.properties.address), "", None])
                row[1] = str(device.properties.name)
                row[4] = display.Text(state, style=color)
            return [tuple(row) for _, row in sorted(rows.items(), key=lambda kv: int(kv[0]))]

        def refresh_devices(self) -> None:
            rows = self._device_rows()
            signature = tuple((row[0], row[1], str(row[4])) for row in rows)
            if signature == self._devices_signature:
                return
            self._devices_signature = signature
            table = self.query_one("#devices", DataTable)
            cursor = table.cursor_row
            table.clear()
            for row in rows:
                table.add_row(*row, key=row[0])
            self.show_devices_title()
            if rows:
                table.move_cursor(row=min(cursor, len(rows) - 1))

        def show_devices_title(self) -> None:
            table = self.query_one("#devices", DataTable)
            searching = " - searching..." if self.discovering else ""
            table.border_title = f"Devices ({table.row_count}){searching}"

        def refresh_points(self) -> None:
            device = self.selected_device
            if device is None:
                return
            self.query_one("#points-hint").display = False
            table = self.query_one("#points", DataTable)
            table.display = True
            self.query_one("#points-box").border_title = f"Points of {device.properties.name}"
            points = [*device.points, *getattr(device, "trendlogs", [])]
            rows = [display.point_row(point) for point in points]
            same = len(points) == len(self._shown_points) and all(
                new is old for new, old in zip(points, self._shown_points)
            )
            if same:
                # Only the cells that changed: keeps the cursor and the scroll
                for row, (new, old) in enumerate(zip(rows, self._point_rows)):
                    for column, (cell, before) in enumerate(zip(new, old)):
                        if cell != before:
                            table.update_cell_at(Coordinate(row, column), cell, update_width=True)
            else:
                table.clear()
                for cells in rows:
                    table.add_row(*cells)
            self._shown_points = points
            self._point_rows = rows

        def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
            if event.data_table.id == "points":
                if event.cursor_row < len(self._shown_points):
                    self.select_point(self._shown_points[event.cursor_row])
                return
            key = event.row_key.value
            for device in self.bacnet.registered_devices:
                if str(device.properties.device_id) == key:
                    self.show(device)
                    return
            self.write_result(
                display.Text(
                    f"Not connected to device {key} yet: right-click it, or press c.",
                    style="yellow",
                )
            )

        # --- command line -------------------------------------------------------

        def on_input_submitted(self, event: Input.Submitted) -> None:
            command = event.value.strip()
            event.input.value = ""
            if not command:
                return
            if command.startswith("?"):  # ?write: search the help
                self.action_help(command[1:].strip())
                return
            event.input.remember(command)
            self.write_result(display.Text(f">>> {command}", style="bold cyan"))
            # A worker, so a long command (ex. await bacnet._discover()) does
            # not stop the boxes from refreshing.
            self.run_worker(self.run_command(command), group="commands")

        async def run_command(self, command: str) -> None:
            token = self.begin(command)
            try:
                await self._run_command(command)
            finally:
                self.end(token)

        async def _run_command(self, command: str) -> None:
            flags = ast.PyCF_ALLOW_TOP_LEVEL_AWAIT
            try:
                try:
                    code = compile(command, "<dashboard>", "eval", flags=flags)
                    is_expression = True
                except SyntaxError:
                    code = compile(command, "<dashboard>", "exec", flags=flags)
                    is_expression = False
                result = eval(code, self.namespace)
                if inspect.isawaitable(result):
                    result = await result
            except Exception as error:
                self.write_result(display.Text(f"{type(error).__name__}: {error}", style="bold red"))
                return
            if is_expression and result is not None:
                self.namespace["_"] = result
                self.write_result(result)
            self.refresh_boxes()


async def dashboard(
    bacnet,
    namespace: t.Optional[t.Dict[str, t.Any]] = None,
    *,
    refresh: float = 1.0,
    discover: bool = True,
) -> None:
    """
    Open the BAC0 dashboard in the terminal until Ctrl+Q (or quit()).

    :param bacnet: the BAC0 application (BAC0.start(...))
    :param namespace: variables available in the command line. Pass globals()
        to use your own variables, and keep what you create there.
    :param refresh: seconds between box refreshes
    :param discover: look for the devices of the network when the dashboard opens
        (like bacnet.discover()), unless BAC0 already discovered some
    """
    if not TEXTUAL:
        raise ImportError(INSTALL_HINT)
    app = DashboardApp(bacnet, namespace, refresh=refresh, discover=discover)
    with capture_bac0_output(app):
        await app.run_async()

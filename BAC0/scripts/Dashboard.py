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
import logging
import threading
import typing as t
from collections import deque
from contextlib import contextmanager
from datetime import datetime

from ..core.utils import display
from ..core.utils.lookfordependency import check_dependencies
from ..core.utils.notes import LogList, STDERR_HANDLER_NAME, STDOUT_HANDLER_NAME
from ..infos import __version__
from ..tasks.TaskManager import Task

TEXTUAL = check_dependencies(["textual"])
INSTALL_HINT = "The dashboard needs textual and plotext: pip install BAC0[tui]"

HELP = """\
Python commands run here, with await (ex. dev = await BAC0.device('2:5', 5005, bacnet)).
  show(dev)          show the points of a device (or select it in Devices)
  plot(dev['ZN-T'])  add points to the history plot      unplot() remove them
  clear()            clear this box       help()  this text       quit()  leave
Up / Down: command history.  Ctrl+Q: leave the dashboard.\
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


if TEXTUAL:
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Grid, Horizontal, VerticalScroll
    from textual.widgets import DataTable, Footer, Input, ProgressBar, RichLog, Static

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
            self.query_one("#clock", Static).update(datetime.now().strftime("%H:%M:%S"))

    class CommandInput(Input):
        """Input with a command history (Up / Down)."""

        BINDINGS = [
            Binding("up", "history(-1)", "Previous", show=False),
            Binding("down", "history(1)", "Next", show=False),
        ]

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.history: t.List[str] = []
            self.position = 0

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
        #command { dock: bottom; }
        """
        BINDINGS = [
            Binding("ctrl+q", "quit", "Quit"),
            Binding("ctrl+l", "clear_results", "Clear results"),
        ]

        def __init__(self, bacnet, namespace: t.Optional[t.Dict[str, t.Any]] = None, refresh: float = 1.0):
            super().__init__()
            self.bacnet = bacnet
            self.refresh_delay = refresh
            self.selected_device = None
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
                yield DataTable(id="devices", classes="box", cursor_type="row", zebra_stripes=True)
                with VerticalScroll(id="points-box", classes="box"):
                    yield Static(id="points")
                with VerticalScroll(id="tasks-box", classes="box"):
                    yield Static(id="tasks")
                yield PlotBox(id="plot", classes="box")
                yield RichLog(id="log", classes="box", max_lines=1000, wrap=True, min_width=20)
                yield RichLog(id="results", classes="box", max_lines=2000, wrap=True, min_width=20)
            yield CommandInput(id="command", placeholder=">>> Python command (await allowed), help() for help")
            yield Footer()

        def on_mount(self) -> None:
            devices = self.query_one("#devices", DataTable)
            devices.border_title = "Devices"
            devices.add_columns("Device ID", "Name", "Address", "Network", "State")
            self.query_one("#points-box").border_title = "Points"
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
            self.help()
            self.refresh_boxes()
            self.set_interval(self.refresh_delay, self.refresh_boxes)
            self.query_one("#command", CommandInput).focus()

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

        def help(self) -> None:
            self.write_result(display.Text(HELP, style="dim"))

        def action_clear_results(self) -> None:
            self.query_one("#results", RichLog).clear()

        # --- helpers available in the command line -----------------------------

        def show(self, device) -> None:
            """Show the points of a device in the Points box."""
            self.selected_device = device
            self.refresh_points()

        def plot(self, *points) -> None:
            """Add points to the History box."""
            box = self.query_one(PlotBox)
            for point in points:
                if point not in box.points:
                    box.points.append(point)
            box.redraw()

        def unplot(self, *points) -> None:
            """Remove points from the History box (all of them without argument)."""
            box = self.query_one(PlotBox)
            box.points = [p for p in box.points if points and p not in points]
            box.redraw()

        # --- refresh ------------------------------------------------------------

        def refresh_boxes(self) -> None:
            self.refresh_devices()
            self.query_one("#tasks", Static).update(display.tasks_table(Task.tasks, title=""))
            self.query_one("#tasks-box").border_title = f"Tasks ({len(Task.tasks)})"
            self.refresh_points()
            self.query_one(PlotBox).redraw()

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
            table.border_title = f"Devices ({len(rows)})"
            if rows:
                table.move_cursor(row=min(cursor, len(rows) - 1))

        def refresh_points(self) -> None:
            box = self.query_one("#points", Static)
            device = self.selected_device
            if device is None:
                box.update(display.Text("show(dev), or select a registered device in Devices", style="dim"))
                return
            self.query_one("#points-box").border_title = f"Points of {device.properties.name}"
            box.update(display.points_table(device.points, title=""))

        def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
            key = event.row_key.value
            for device in self.bacnet.registered_devices:
                if str(device.properties.device_id) == key:
                    self.show(device)
                    return
            self.write_result(
                display.Text(
                    f"Device {key} is not registered: dev = await BAC0.device(address, {key}, bacnet)",
                    style="yellow",
                )
            )

        # --- command line -------------------------------------------------------

        def on_input_submitted(self, event: Input.Submitted) -> None:
            command = event.value.strip()
            event.input.value = ""
            if not command:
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
) -> None:
    """
    Open the BAC0 dashboard in the terminal until Ctrl+Q (or quit()).

    :param bacnet: the BAC0 application (BAC0.start(...))
    :param namespace: variables available in the command line. Pass globals()
        to use your own variables, and keep what you create there.
    :param refresh: seconds between box refreshes
    """
    if not TEXTUAL:
        raise ImportError(INSTALL_HINT)
    app = DashboardApp(bacnet, namespace, refresh=refresh)
    with capture_bac0_output(app):
        await app.run_async()

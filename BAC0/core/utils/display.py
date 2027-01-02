#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# Copyright (C) 2015 by Christian Tremblay, P.Eng <christian.tremblay@servisys.com>
# Licensed under LGPLv3, see file LICENSE in this source tree.
#
"""
display.py - Console presentation of devices and points with rich.

Everything here only reads values already known by BAC0 (last value read, cached
flags). Nothing sends a request on the network.

When rich is not installed, the objects keep their plain ``repr``.
"""

import logging
import os
import re
import typing as t
from contextlib import contextmanager
from datetime import timedelta

from bacpypes3.basetypes import PropertyIdentifier

from .lookfordependency import rich_if_available

RICH, rich = rich_if_available()
if RICH:
    from rich.console import Console, Group
    from rich.errors import LiveError
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text

    from .notes import STDOUT_CONSOLE

RICH_REPL_ENV_VAR = "BAC0_RICH_REPL"

# Status flags, in BACnet bit order
_STATUS_FLAGS = (
    ("ALM", "bold red"),  # in-alarm
    ("FLT", "bold red"),  # fault
    ("OVR", "bold yellow"),  # overridden
    ("OOS", "bold magenta"),  # out-of-service
)

_DEVICE_STATES = {
    "RPMDeviceConnected": ("connected", "ReadPropertyMultiple", "green"),
    "RPDeviceConnected": ("connected", "ReadProperty", "green"),
    "DeviceFromDB": ("offline", "from database", "yellow"),
    "DeviceLoad": ("offline", "from database", "yellow"),
    "DeviceDisconnected": ("disconnected", "", "red"),
}

NO_VALUE = "-"


def env_flag(name: str, default: bool) -> bool:
    """
    Read a boolean environment variable. 0, false, no, off (any case) are False;
    other non-empty values are True. Unset or empty gives ``default``.
    """
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


def install_rich_repl() -> bool:
    """
    Install rich's pretty printer in the REPL, unless BAC0_RICH_REPL is false.
    Returns True when it was installed.
    """
    if not RICH or not env_flag(RICH_REPL_ENV_VAR, True):
        return False
    from rich import pretty

    pretty.install()
    return True


_console_override: t.List[t.Any] = []


def get_console() -> "Console":
    """
    The console BAC0 prints tables on: stdout, shared with the logs. While the
    dashboard runs, an object with a ``print(*renderables)`` method that sends
    them to the dashboard (see ``redirect_console``).
    """
    if _console_override:
        return _console_override[-1]
    return STDOUT_CONSOLE


@contextmanager
def redirect_console(target):
    """Send what BAC0 prints with ``get_console()`` to ``target`` for a while."""
    _console_override.append(target)
    try:
        yield target
    finally:
        _console_override.remove(target)


def _shows_info(logger: logging.Logger) -> bool:
    """True when INFO messages of this logger reach its stdout handler."""
    if not logger.isEnabledFor(logging.INFO):
        return False
    return any(
        handler.get_name() == "stdout" and handler.level <= logging.INFO
        for handler in logger.handlers
    )


class _NoStatus:
    def update(self, *args, **kwargs) -> None:
        pass


_active_status: t.List[t.Any] = []  # the spinner BAC0 is showing, if any
_status_sinks: t.List[t.Any] = []  # the dashboard, while it runs


class _SinkStatus:
    """status() while the dashboard runs: messages go to its activity bar."""

    def __init__(self, sink, message: str):
        self.sink = sink
        self.token = sink.begin(message)

    def update(self, message: str, *args, **kwargs) -> None:
        self.sink.update(self.token, message)


@contextmanager
def redirect_status(sink):
    """
    Send status() messages to ``sink`` for a while. The sink has begin(message)
    -> token, update(token, message) and end(token).
    """
    _status_sinks.append(sink)
    try:
        yield sink
    finally:
        _status_sinks.remove(sink)


@contextmanager
def status(logger: logging.Logger, message: str):
    """
    Spinner with a message on the console while a long operation runs.
    Shown only with rich, on a terminal, when the logger shows INFO messages,
    and when no other BAC0 spinner is running. Otherwise it does nothing.
    While the dashboard runs, the messages go to its activity bar instead.
    Use ``.update("new message")`` on the yielded object.
    """
    if _status_sinks:
        progress = _SinkStatus(_status_sinks[-1], message)
        try:
            yield progress
        finally:
            progress.sink.end(progress.token)
        return
    if (
        not (RICH and STDOUT_CONSOLE.is_terminal and _shows_info(logger))
        or _active_status
    ):
        yield _NoStatus()
        return
    spinner = STDOUT_CONSOLE.status(message, spinner="dots")
    try:
        spinner.start()
        started = True
    except LiveError:  # another live display, not started by BAC0
        started = False
    if not started:
        yield _NoStatus()
        return
    _active_status.append(spinner)
    try:
        yield spinner
    finally:
        _active_status.remove(spinner)
        spinner.stop()


# ------------------------------------------------------------------------------
# Startup


def startup_text(info: t.Dict[str, t.Any]) -> str:
    """One-line summary of a started BAC0 application (file and plain console)."""
    parts = [
        f"BAC0 {info['version']} (bacpypes3 {info['bacpypes3']})",
        f"{info['name']} | device {info['device_id']}",
        f"{info['address']} broadcast {info['broadcast']}",
        f"mode {info['mode']}",
    ]
    if info.get("bbmd"):
        parts.append(f"BBMD {info['bbmd']}")
    if info.get("from_env"):
        parts.append(f"from environment: {', '.join(info['from_env'])}")
    return " | ".join(parts)


def startup_panel(info: t.Dict[str, t.Any]) -> "Panel":
    """Panel shown on a rich console when a BAC0 application starts."""
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim", justify="right")
    grid.add_column()
    grid.add_row(
        "Device",
        Text.assemble(
            (str(info["name"]), "bold"), "  ", (f"device,{info['device_id']}", "cyan")
        ),
    )
    grid.add_row("Address", Text(str(info["address"]), style="bold"))
    grid.add_row("Broadcast", str(info["broadcast"]))
    mode = Text(str(info["mode"]))
    if info.get("bbmd"):
        mode.append(f"  {info['bbmd']}", style="dim")
    grid.add_row("Mode", mode)
    if info.get("config_file"):
        grid.add_row("Config", Text(str(info["config_file"]), style="dim"))
    if info.get("from_env"):
        grid.add_row("From env", ", ".join(info["from_env"]))
    if "dashboard" in info:
        dashboard = Text("await BAC0.dashboard(bacnet, globals())", style="bold cyan")
        if not info["dashboard"]:
            dashboard.append('  needs pip install "BAC0[tui]"', style="dim")
        grid.add_row("Dashboard", dashboard)
    hint = Text(
        "BAC0.log_level('error' | 'info' | 'debug' | 'silence') to change verbosity",
        style="dim italic",
    )
    return Panel(
        Group(grid, hint),
        title=Text.assemble(
            ("BAC0 ", "bold"),
            (str(info["version"]), "bold green"),
            (f"  bacpypes3 {info['bacpypes3']}", "dim"),
        ),
        title_align="left",
        border_style="green",
        expand=False,
    )


# ------------------------------------------------------------------------------
# Points


def point_flags(point) -> "Text":
    """
    Flags known for the point: BACnet status flags (received by COV), and the
    override / simulation state BAC0 last saw.
    """
    flags: t.List[t.Tuple[str, str]] = []
    status = getattr(point.properties, "status_flags", None)
    if isinstance(status, dict):  # trendLog
        status = getattr(point.properties, "statusFlags", None)
    if status is not None:
        try:
            bits = list(status)
        except TypeError:
            bits = []
        for bit, flag in zip(bits, _STATUS_FLAGS):
            if bit:
                flags.append(flag)
    overridden = getattr(point.properties, "overridden", (False, None))
    if overridden and overridden[0] and ("OVR", "bold yellow") not in flags:
        flags.append(("OVR", "bold yellow"))
    simulated = getattr(point.properties, "simulated", (False, None))
    if simulated and simulated[0]:
        flags.append(("SIM", "bold cyan"))

    text = Text()
    for idx, (label, style) in enumerate(flags):
        if idx:
            text.append(" ")
        text.append(label, style=style)
    return text


def point_object_id(point) -> str:
    if hasattr(point.properties, "oid"):  # trendLog
        return f"trendLog:{point.properties.oid}"
    return f"{point.properties.type}:{point.properties.address}"


def point_description(point) -> str:
    description = point.properties.description
    if description is None or str(description) == "None":
        return ""
    return str(description)


def point_line(point) -> "Text":
    """One line for a single point: ``device/name : value units  FLAGS``."""
    value, units = point._rich_value()
    device_name = point.properties.device.properties.name
    text = Text()
    text.append(f"{device_name}/", style="dim")
    text.append(str(point.properties.name), style="bold")
    text.append(" : ")
    text.append_text(value)
    if units:
        text.append(f" {units}", style="dim")
    flags = point_flags(point)
    if flags:
        text.append("  ")
        text.append_text(flags)
    return text


POINT_COLUMNS = ("Object", "Name", "Value", "Units / State", "Flags", "Description")


def point_row(point) -> t.Tuple["Text", ...]:
    """Cells of a point (see POINT_COLUMNS), with its last known value."""
    value, units = point._rich_value()
    value.justify = "right"
    return (
        Text(point_object_id(point), style="dim"),
        Text(str(point.properties.name), style="bold"),
        value,
        Text("" if units is None else str(units), style="dim"),
        point_flags(point),
        Text(point_description(point), style="dim"),
    )


def points_table(points: t.Sequence, title: t.Optional[str] = None) -> "Table":
    """Table of points with their last known value (no network request)."""
    if title is None:
        if points:
            device = points[0].properties.device
            title = f"{device.properties.name} ({len(points)} points)"
        else:
            title = "No points"
    table = Table(
        title=title,
        title_style="bold",
        title_justify="left",
        header_style="bold cyan",
        row_styles=["", "on grey11"],
        expand=False,
    )
    obj, name, value, units, flags, description = POINT_COLUMNS
    table.add_column(obj, no_wrap=True)
    table.add_column(name, no_wrap=True)
    table.add_column(value, justify="right", no_wrap=True)
    table.add_column(units)
    table.add_column(flags, no_wrap=True)
    table.add_column(description, overflow="fold")
    for point in points:
        table.add_row(*point_row(point))
    return table


def _property_name(prop) -> str:
    """Name of a property identifier (its number when it is proprietary)."""
    try:
        return str(PropertyIdentifier(prop))
    except (TypeError, ValueError):
        return str(prop)


def _property_text(value) -> str:
    """
    Readable text of a property read by BAC0 (the str of a bacpypes3 value): only
    the priorities in use for a priority array, names alone in a list of enums.
    """
    text = str(value)
    priorities = re.findall(r"<PriorityValue\(([\w-]+)\) (.*?)>(?=, <PriorityValue|\]$)", text)
    if priorities:
        used = [f"{i}: {val}" for i, (kind, val) in enumerate(priorities, 1) if kind != "null"]
        return ", ".join(used) or "all null"
    return re.sub(r"<\w+: ([^<>]*)>", r"\1", text)


def point_properties_table(point) -> "Table":
    """
    Table of the BACnet properties of a point already read by BAC0
    (``await point.update_bacnet_properties()`` reads them).
    """
    table = Table(
        title=f"{point.properties.device.properties.name}/{point.properties.name} "
        f"({point_object_id(point)})",
        title_style="bold",
        title_justify="left",
        header_style="bold cyan",
        row_styles=["", "on grey11"],
    )
    table.add_column("Property", no_wrap=True)
    table.add_column("Value", overflow="fold")
    for prop, value in point.properties.bacnet_properties.items():
        table.add_row(Text(_property_name(prop)), Text(_property_text(value)))
    return table


def trendlog_table(trend) -> "Table":
    """What BAC0 knows of a trendLog and of the records it read."""
    props = trend.properties
    table = Table(
        title=f"{props.device.properties.name}/{props.object_name} ({point_object_id(trend)})",
        title_style="bold",
        title_justify="left",
        show_header=False,
        row_styles=["", "on grey11"],
    )
    table.add_column(no_wrap=True)
    table.add_column(overflow="fold")
    items = trend._plot_items()
    reference = props.log_device_object_property
    logged = getattr(reference, "objectIdentifier", None)
    if logged is not None:
        other = getattr(reference, "deviceIdentifier", None)
        where = f" of device {other[1]}" if other is not None else ""
        table.add_row("Logged object", Text(f"{logged[0]}:{logged[1]}{where}"))
    if point_description(trend):
        table.add_row("Description", Text(point_description(trend)))
    table.add_row("Records", f"{props.record_count} in the device (buffer: {props.buffer_size})")
    try:
        interval = int(props.log_interval) / 100  # hundredths of a second
    except (TypeError, ValueError):  # optional property
        interval = 0
    if interval:
        table.add_row("Interval", str(timedelta(seconds=interval)))
    table.add_row("Values read", str(len(items)))
    if items:
        table.add_row("First", f"{items[0][0]:%Y-%m-%d %H:%M:%S}")
        table.add_row("Last", f"{items[-1][0]:%Y-%m-%d %H:%M:%S}")
    return table


class PointList(list):
    """
    The list of points of a device. It is a regular list; in a rich console
    (``rich.print(dev.points)`` or the REPL) it shows as a table.
    """

    def __rich__(self):
        if not RICH:
            return repr(self)
        return points_table(self)


# ------------------------------------------------------------------------------
# Devices


def device_state(device) -> t.Tuple[str, str, str]:
    """(state, detail, color) of a device, from its state class."""
    return _DEVICE_STATES.get(type(device).__name__, ("undefined", "", "dim"))


def device_panel(device) -> "Panel":
    """Short summary of a device: identity, state, polling and point counts."""
    props = device.properties
    state, detail, color = device_state(device)

    counts: t.Dict[str, int] = {}
    for point in getattr(device, "points", []):
        kind = type(point).__name__.replace("PointOffline", "").replace("Point", "")
        counts[kind] = counts.get(kind, 0) + 1

    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim", justify="right")
    grid.add_column()
    state_text = Text(state, style=f"bold {color}")
    if detail:
        state_text.append(f" ({detail})", style="dim")
    grid.add_row("State", state_text)
    grid.add_row("Device ID", Text(str(props.device_id), style="bold"))
    grid.add_row("Address", str(props.address))
    if props.vendor_id:
        grid.add_row("Vendor ID", str(props.vendor_id))
    if props.pollDelay:
        grid.add_row("Polling", f"every {props.pollDelay} s")
    else:
        grid.add_row("Polling", Text("off", style="dim"))
    if counts:
        summary = ", ".join(f"{qty} {kind.lower()}" for kind, qty in counts.items())
        grid.add_row("Points", f"{sum(counts.values())} ({summary})")
    hint = Text("dev.points shows the values", style="dim italic")

    return Panel(
        Group(grid, hint) if counts else grid,
        title=Text(str(props.name) or "Unknown", style="bold"),
        title_align="left",
        border_style=color,
        expand=False,
    )


def _network_label(network_numbers) -> str:
    numbers = sorted(str(n) for n in (network_numbers or ()) if n is not None)
    return ", ".join(numbers) if numbers else "local"


def devices_table(
    devices: t.Iterable[t.Tuple[str, str, int, str, t.Any]],
) -> "Table":
    """
    Table of discovered devices, sorted by device instance.
    Each item is (name, vendor_name, instance, address, network_numbers).
    """
    rows = sorted(devices, key=lambda each: each[2])
    table = Table(
        title=f"Discovered devices ({len(rows)})",
        title_style="bold",
        title_justify="left",
        header_style="bold cyan",
        row_styles=["", "on grey11"],
    )
    table.add_column("Device ID", justify="right", style="bold")
    table.add_column("Name")
    table.add_column("Address", no_wrap=True)
    table.add_column("Network", justify="right", style="dim")
    table.add_column("Vendor", style="dim")
    for name, vendor, instance, address, network_numbers in rows:
        table.add_row(
            str(instance),
            str(name),
            str(address),
            _network_label(network_numbers),
            str(vendor),
        )
    return table


# ------------------------------------------------------------------------------
# Tasks


def tasks_table(tasks: t.Iterable, title: t.Optional[str] = None) -> "Table":
    """Table of BAC0 tasks (TaskManager.Task): name, period, runs, last duration."""
    tasks = list(tasks)
    table = Table(
        title=f"Tasks ({len(tasks)})" if title is None else title or None,
        title_style="bold",
        title_justify="left",
        header_style="bold cyan",
        expand=True,
    )
    table.add_column("Name", overflow="ellipsis", no_wrap=True)
    table.add_column("Every", justify="right", style="dim")
    table.add_column("Runs", justify="right")
    table.add_column("Last (s)", justify="right", style="dim")
    for task in tasks:
        delay = getattr(task, "delay", 0)
        table.add_row(
            str(getattr(task, "name", task)),
            f"{delay:g} s" if delay else "once",
            str(getattr(task, "count", "")),
            f"{getattr(task, 'execution_time', 0):.2f}",
        )
    return table


# ------------------------------------------------------------------------------
# Histories


def _history_number(value) -> t.Optional[float]:
    """Numeric value of a history entry ("1: active" and "2: Heat" give 1 and 2)."""
    if value is None:
        return None
    if isinstance(value, str):
        value = value.split(":")[0].strip()
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN


def history_xy(point) -> t.Tuple[t.List[t.Any], t.List[float]]:
    """
    (local timestamps without timezone, numeric values) of the history of a
    point, or of the records already read of a trendLog, ready to plot.
    """
    if hasattr(point, "_plot_items"):  # trendLog: its history reads the network
        items = point._plot_items()
    else:
        history = point.history
        items = history.items() if hasattr(history, "items") else []
    xs: t.List[t.Any] = []
    ys: t.List[float] = []
    for timestamp, value in items:
        number = _history_number(value)
        if number is not None:
            xs.append(_local_naive(timestamp))
            ys.append(number)
    return xs, ys


def _plot_label(point) -> str:
    units = point.properties.units_state
    if units == "None":  # trendLog of an unknown point
        units = None
    label = str(point.properties.name)
    if isinstance(units, str) or (
        units is not None and not isinstance(units, (list, tuple))
    ):
        label = f"{label} ({units})"
    return label


def _local_naive(timestamp):
    """Local time without timezone (plotext 6 shows aware datetimes in UTC)."""
    if hasattr(timestamp, "to_pydatetime"):  # pandas Timestamp
        timestamp = timestamp.to_pydatetime()
    if getattr(timestamp, "tzinfo", None) is not None:
        timestamp = timestamp.astimezone().replace(tzinfo=None)
    return timestamp


def history_plot(points: t.Sequence, width: int = 80, height: int = 20):
    """
    Plot of the history of one or more points (plotext 5 or 6). Binary and
    multistate points are drawn with their state number. Returns rich Text
    (needs plotext and a UTF-8 terminal); without plotext, a message.
    """
    try:
        import plotext as plt
    except ImportError:
        return Text("Plots need plotext: pip install plotext", style="yellow")

    width, height = max(width, 20), max(height, 5)
    series = [(point, *history_xy(point)) for point in points]
    series = [(_plot_label(p), xs, ys) for p, xs, ys in series if xs]
    if not series:
        return Text("No history yet", style="dim")
    span = max(
        (max(xs[-1] for _, xs, _ in series) - min(xs[0] for _, xs, _ in series)).total_seconds(),
        1,
    )
    time_format = "%H:%M:%S" if span < 3600 else "%H:%M" if span < 86400 else "%m-%d %H:%M"
    if hasattr(plt, "clear_figure"):
        return _history_plot_v5(plt, series, width, height, time_format)
    return _history_plot_v6(plt, series, width, height, time_format)


def _history_plot_v5(plt, series, width, height, time_format):
    """plotext 5.x: module-level functions, numeric x with time labels."""
    plt.clear_figure()
    plt.theme("clear")
    plt.plotsize(width, height)
    start = min(xs[0] for _, xs, _ in series)
    end = max(xs[-1] for _, xs, _ in series)
    span = max((end - start).total_seconds(), 1)
    for label, xs, ys in series:
        seconds = [(x - start).total_seconds() for x in xs]
        plt.plot(seconds, ys, marker="braille", label=label)
    ticks = [span * i / 4 for i in range(5)]
    plt.xticks(
        ticks,
        [(start + timedelta(seconds=tick)).strftime(time_format) for tick in ticks],
    )
    return Text.from_ansi(plt.build())


def _history_plot_v6(plt, series, width, height, time_format):
    """plotext 6.x: figure object, signals registered with draw(), date axis."""
    figure = plt.figure
    figure.clear()
    figure.theme("simple")
    figure.plot_size(width, height)
    figure.date().activate(form=time_format)
    for label, xs, ys in series:
        signal = figure.signal([_local_naive(x) for x in xs], ys, marker="braille")
        figure.draw(signal.lines().label(label))
    return Text.from_ansi(figure.build().string())

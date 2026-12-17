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

import os
import typing as t

from .lookfordependency import rich_if_available

RICH, rich = rich_if_available()
if RICH:
    from rich.console import Console, Group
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


def get_console() -> "Console":
    """The console shared by BAC0 logs and tables (stdout)."""
    return STDOUT_CONSOLE


# ------------------------------------------------------------------------------
# Points


def point_flags(point) -> "Text":
    """
    Flags known for the point: BACnet status flags (received by COV), and the
    override / simulation state BAC0 last saw.
    """
    flags: t.List[t.Tuple[str, str]] = []
    status = getattr(point.properties, "status_flags", None)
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
    table.add_column("Object", style="dim", no_wrap=True)
    table.add_column("Name", style="bold", no_wrap=True)
    table.add_column("Value", justify="right", no_wrap=True)
    table.add_column("Units / State", style="dim")
    table.add_column("Flags", no_wrap=True)
    table.add_column("Description", style="dim", overflow="fold")
    for point in points:
        value, units = point._rich_value()
        table.add_row(
            point_object_id(point),
            str(point.properties.name),
            value,
            "" if units is None else str(units),
            point_flags(point),
            point_description(point),
        )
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

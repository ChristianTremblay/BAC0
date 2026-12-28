#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
Rich console display of devices and points (BAC0/core/utils/display.py).
"""
import io
import logging
import sys
from typing import AsyncGenerator

import pytest
from bacpypes3.basetypes import StatusFlags
from rich.console import Console
from rich.text import Text

from BAC0.core.utils import display, notes


def _render(renderable, width=140) -> str:
    console = Console(width=width, record=True, file=io.StringIO())
    console.print(renderable)
    return console.export_text()


@pytest.mark.parametrize(
    "raw, expected",
    [
        (None, True),
        ("", True),
        ("false", False),
        ("0", False),
        ("No", False),
        ("OFF", False),
        ("true", True),
        ("1", True),
    ],
)
def test_env_flag(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("BAC0_TEST_FLAG", raising=False)
    else:
        monkeypatch.setenv("BAC0_TEST_FLAG", raw)
    assert display.env_flag("BAC0_TEST_FLAG", True) is expected


def test_rich_repl_can_be_disabled(monkeypatch):
    monkeypatch.setenv(display.RICH_REPL_ENV_VAR, "false")
    hook = sys.displayhook
    assert display.install_rich_repl() is False
    assert sys.displayhook is hook


def test_devices_table_sorted_by_instance():
    rows = [
        ("Second", "Vendor B", 2000, "2:5", {2}),
        ("First", "Vendor A", 100, "192.168.1.10", {None}),
    ]
    text = _render(display.devices_table(rows))
    assert "Discovered devices (2)" in text
    assert text.index("First") < text.index("Second")
    assert "local" in text  # no network number


@pytest.mark.asyncio(loop_scope="session")
async def test_points_table(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    await test_device["ZN-T"].value
    await test_device["BIG-ALARM"].value
    assert isinstance(test_device.points, display.PointList)
    assert isinstance(test_device.points, list)

    av = test_device["AV"]
    previous = av.properties.status_flags
    av.properties.status_flags = StatusFlags([0, 0, 1, 1])
    try:
        text = _render(test_device.points)
    finally:
        av.properties.status_flags = previous

    assert f"{test_device.properties.name} ({len(test_device.points)} points)" in text
    assert "analog-input:1" in text
    assert "21.00" in text and "degrees-celsius" in text
    assert "Normal" in text and "state 1/3" in text
    assert "OVR OOS" in text
    # Binary state text falls back to OFF/ON when the device has none
    assert "Error object" not in text


@pytest.mark.asyncio(loop_scope="session")
async def test_point_line_and_device_panel(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    await test_device["ZN-T"].value
    line = _render(test_device["ZN-T"])
    assert f"{test_device.properties.name}/ZN-T : 21.00 degrees-celsius" in line

    panel = _render(test_device)
    assert "connected" in panel
    assert str(test_device.properties.device_id) in panel
    assert f"{len(test_device.points)} (" in panel


# ------------------------------------------------------------------------------
# Startup banner, highlighter, spinner (no network needed)

STARTUP_INFO = {
    "version": "2026.12.17",
    "bacpypes3": "0.2.2",
    "name": "bacnet",
    "device_id": 3056,
    "address": "192.168.1.10/24:47808",
    "broadcast": "192.168.1.255",
    "mode": "foreign device",
    "bbmd": "192.168.1.2:47808 (TTL 900 s)",
    "config_file": "~/.BAC0/device.json",
    "from_env": ["BAC0_IP"],
    "dashboard": False,
}


def test_startup_text_and_panel():
    text = display.startup_text(STARTUP_INFO)
    assert "BAC0 2026.12.17 (bacpypes3 0.2.2)" in text
    assert "bacnet | device 3056" in text
    assert "mode foreign device" in text
    assert "BBMD 192.168.1.2:47808" in text
    assert "from environment: BAC0_IP" in text

    panel = _render(display.startup_panel(STARTUP_INFO))
    assert "BAC0 2026.12.17" in panel
    assert "device,3056" in panel
    assert "192.168.1.10/24:47808" in panel
    assert "BAC0.log_level(" in panel
    assert "await BAC0.dashboard(bacnet, globals())" in panel
    assert 'pip install "BAC0[tui]"' in panel  # not installed

    installed = _render(display.startup_panel({**STARTUP_INFO, "dashboard": True}))
    assert "await BAC0.dashboard(bacnet, globals())" in installed
    assert "BAC0[tui]" not in installed


def test_rich_record_prints_renderable_and_keeps_text():
    """extra={'rich': ...}: rich console shows the renderable, file gets the text."""
    out = io.StringIO()
    rich_handler = notes.BAC0RichHandler(console=Console(file=out, width=100))
    text_stream = io.StringIO()
    text_handler = logging.StreamHandler(text_stream)
    logger = logging.getLogger("BAC0_Test.display.rich_record")
    logger.propagate = False
    logger.setLevel(logging.INFO)
    logger.addHandler(rich_handler)
    logger.addHandler(text_handler)
    try:
        logger.info("plain text line", extra={"rich": display.startup_panel(STARTUP_INFO)})
        logger.debug("hidden", extra={"rich": Text("hidden panel")})
    finally:
        logger.removeHandler(rich_handler)
        logger.removeHandler(text_handler)
    assert "device,3056" in out.getvalue()
    assert "plain text line" not in out.getvalue()
    assert "hidden" not in out.getvalue()  # levels still apply
    assert text_stream.getvalue().strip() == "plain text line"


def test_highlighter_marks_object_identifiers():
    highlighter = notes.BACnetHighlighter()
    for message, found in [
        ("Reading analogInput:1 presentValue", "analogInput:1"),
        ("Reading analog-input:12", "analog-input:12"),
        ("Adding device,5004", "device,5004"),
        ("multiStateValue:3 changed", "multiStateValue:3"),
    ]:
        text = highlighter(Text(message))
        spans = [
            message[span.start : span.end]
            for span in text.spans
            if span.style == "repr.bacnet_object"
        ]
        assert spans == [found], (message, spans)


def _info_logger(name):
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler(io.StringIO())
    handler.set_name("stdout")
    handler.setLevel(logging.INFO)
    logger.handlers = [handler]
    return logger


def test_status_needs_a_terminal(monkeypatch):
    logger = _info_logger("BAC0_Test.display.status_plain")
    monkeypatch.setattr(display, "STDOUT_CONSOLE", Console(file=io.StringIO()))
    with display.status(logger, "working") as progress:
        assert isinstance(progress, display._NoStatus)
        progress.update("still working")  # no error


def test_status_spinner_on_terminal(monkeypatch):
    logger = _info_logger("BAC0_Test.display.status_terminal")
    console = Console(file=io.StringIO(), force_terminal=True)
    monkeypatch.setattr(display, "STDOUT_CONSOLE", console)
    with display.status(logger, "working") as progress:
        assert not isinstance(progress, display._NoStatus)
        progress.update("step 2")
        # A second spinner at the same time (ex. two discovers) does nothing
        with display.status(logger, "other") as other:
            assert isinstance(other, display._NoStatus)
    # Hidden when INFO is not shown
    logger.handlers[0].setLevel(logging.WARNING)
    with display.status(logger, "working") as progress:
        assert isinstance(progress, display._NoStatus)

#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
Rich console display of devices and points (BAC0/core/utils/display.py).
"""
import io
import sys
from typing import AsyncGenerator

import pytest
from bacpypes3.basetypes import StatusFlags
from rich.console import Console

from BAC0.core.utils import display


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

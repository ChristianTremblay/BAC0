#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
Terminal dashboard (BAC0/scripts/Dashboard.py), run headless with Textual's pilot.

Uses its own BAC0 application and a fake registered device, so it does not need
the network_and_devices fixture.
"""
import logging
import os
import sys
from datetime import datetime, timedelta

import pytest

pytest.importorskip("textual")
pytest.importorskip("plotext")

import BAC0  # noqa: E402
from BAC0.core.devices.Points import NumericPoint  # noqa: E402
from BAC0.core.utils import display  # noqa: E402
from BAC0.core.utils.notes import STDOUT_HANDLER_NAME  # noqa: E402
from BAC0.scripts.Dashboard import (  # noqa: E402
    DashboardApp,
    HeaderBar,
    PlotBox,
    capture_bac0_output,
)


def _ip() -> str:
    ip = os.getenv("BAC0_TEST_IP")
    if ip:
        return ip
    if sys.platform == "darwin":
        from BAC0.core.functions.GetIPAddr import HostIP

        return HostIP().ip_address_subnet
    return "127.0.0.1/24"


class _Props:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeDevice:
    """Just enough of a Device for the dashboard boxes."""

    def __init__(self, network):
        self.properties = _Props(
            name="FakeDev",
            device_id=9001,
            address="2:5",
            network=_Props(database=None),
            pollDelay=0,
            vendor_id=0,
        )
        self.binary_states = {}
        self.multi_states = {}
        point = NumericPoint(
            device=self,
            pointType="analogInput",
            pointAddress=1,
            pointName="ZN-T",
            description="Zone Temperature",
            units_state="degreesCelsius",
        )
        start = datetime.now().astimezone() - timedelta(minutes=10)
        for minute in range(10):
            point._history.timestamp.append(start + timedelta(minutes=minute))
            point._history.value.append(20.0 + minute / 10)
        self.points = display.PointList([point])

    def __getitem__(self, name):
        for point in self.points:
            if point.properties.name == name:
                return point
        raise KeyError(name)


def _static(app, selector) -> str:
    widget = app.query_one(selector)
    return str(widget.render()).strip()


def _lines(app, box):
    return [str(line.text) for line in app.query_one(box).lines]


async def _type(pilot, command):
    await pilot.press(*command, "enter")
    await pilot.pause(0.3)


@pytest.mark.asyncio(loop_scope="session")
async def test_dashboard():
    async with BAC0.start(ip=_ip(), port=47821, localObjName="dashboard_test") as bacnet:
        dev = FakeDevice(bacnet)
        bacnet.register_device(dev)
        bacnet.discoveredDevices = {
            "device,1234": {
                "object_instance": ("device", 1234),
                "address": "2:7",
                "network_number": {2},
            }
        }
        namespace = {"dev": dev}
        app = DashboardApp(bacnet, namespace, refresh=0.2)
        try:
            with capture_bac0_output(app):
                # BAC0 tables go to the Results box while the dashboard runs
                assert display.get_console() is not display.STDOUT_CONSOLE
                async with app.run_test(size=(160, 48)) as pilot:
                    await pilot.pause(0.5)

                    # Devices box: discovered + registered, sorted by ID
                    table = app.query_one("#devices")
                    assert table.row_count == 2
                    assert [str(cell) for cell in table.get_row_at(1)][:2] == ["9001", "FakeDev"]

                    # Python commands, with await and variables kept
                    await _type(pilot, "x = 21")
                    await _type(pilot, "x * 2")
                    await _type(pilot, "await asyncio.sleep(0.1) or 'awaited'")
                    await _type(pilot, "1/0")
                    results = _lines(app, "#results")
                    assert "42" in results
                    assert "'awaited'" in results or "awaited" in results
                    assert any("ZeroDivisionError" in line for line in results)
                    assert namespace["x"] == 21

                    # Command history
                    await pilot.press("up")
                    assert app.query_one("#command").value == "1/0"
                    await pilot.press("ctrl+u")  # clear the line

                    # Header: BAC0 badge, version, this device; "ready" when idle
                    header = app.query_one(HeaderBar)
                    assert _static(app, "#brand") == "BAC0"
                    assert _static(app, "#version") == BAC0.version
                    assert "dashboard_test" in _static(app, "#identity")
                    assert "ready" in _static(app, "#activity-label")
                    assert not header.query_one("#activity").display

                    # Activity bar while a command runs
                    await pilot.press(*"await asyncio.sleep(1)", "enter")
                    await pilot.pause(0.3)
                    assert "await asyncio.sleep(1)" in _static(app, "#activity-label")
                    assert header.query_one("#activity").display
                    await pilot.pause(1.2)
                    assert "ready" in _static(app, "#activity-label")

                    # BAC0 operations (display.status, ex. discovery) show there too
                    with display.status(bacnet._log, "Discovery: local Who-Is") as progress:
                        await pilot.pause(0.1)
                        assert "Discovery: local Who-Is" in _static(app, "#activity-label")
                        progress.update("Discovery: Who-Is on network 2")
                        await pilot.pause(0.1)
                        assert "network 2" in _static(app, "#activity-label")
                    await pilot.pause(0.1)
                    assert "ready" in _static(app, "#activity-label")

                    # Points and plot helpers
                    await _type(pilot, "show(dev)")
                    assert app.selected_device is dev
                    await _type(pilot, "plot(dev['ZN-T'])")
                    assert app.query_one(PlotBox).points == [dev["ZN-T"]]
                    await _type(pilot, "unplot()")
                    assert app.query_one(PlotBox).points == []

                    # Rich objects show as tables in Results
                    await _type(pilot, "dev.points")
                    assert any("Zone Temperature" in line for line in _lines(app, "#results"))

                    # BAC0 logs go to the Log box
                    bacnet._log.info("hello from the dashboard test")
                    await pilot.pause(0.2)
                    assert any("hello from the dashboard test" in line for line in _lines(app, "#log"))

                    await pilot.press("ctrl+q")
        finally:
            bacnet.unregister_device(dev)

        # Terminal handlers are back after the dashboard
        lite_logger = logging.getLogger("BAC0_Root.BAC0.scripts.Lite.Lite")
        names = [h.get_name() for h in lite_logger.handlers]
        assert STDOUT_HANDLER_NAME in names
        assert "dashboard" not in names
        assert display.get_console() is display.STDOUT_CONSOLE


def test_history_plot_has_label_and_times():
    dev = FakeDevice(None)
    text = display.history_plot([dev["ZN-T"]], 80, 20).plain
    assert "ZN-T" in text
    assert ":" in text  # time ticks
    # The curve is drawn (plotext 6 draws nothing for a signal left out of draw())
    dots = [c for c in text if "\u2801" <= c <= "\u28ff" and c != "\u2815"]  # not the legend marker
    assert len(dots) > 20


def test_dashboard_without_textual(monkeypatch):
    import asyncio

    from BAC0.scripts import Dashboard

    monkeypatch.setattr(Dashboard, "TEXTUAL", False)
    with pytest.raises(ImportError, match=r"BAC0\[tui\]"):
        asyncio.run(Dashboard.dashboard(None))

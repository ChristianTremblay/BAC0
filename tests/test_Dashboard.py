#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
Terminal dashboard (BAC0/scripts/Dashboard.py), run headless with Textual's pilot.

Uses its own BAC0 application and a fake registered device, so it does not need
the network_and_devices fixture.
"""
import ast
import inspect
import logging
import os
import sys
from datetime import datetime, timedelta

import pytest

pytest.importorskip("textual")
pytest.importorskip("plotext")

import BAC0  # noqa: E402
from BAC0.core.devices.Points import BooleanPoint, EnumPoint, NumericPoint  # noqa: E402
from BAC0.core.utils import display  # noqa: E402
from BAC0.core.utils.notes import STDOUT_HANDLER_NAME  # noqa: E402
from BAC0.scripts import DashboardHelp  # noqa: E402
from BAC0.tasks.RecurringTask import RecurringTask  # noqa: E402
from BAC0.scripts.DashboardComplete import complete  # noqa: E402
from BAC0.scripts.Dashboard import (  # noqa: E402
    CompletionList,
    ConnectScreen,
    DashboardApp,
    HeaderBar,
    HelpScreen,
    PlotBox,
    WriteScreen,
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


@pytest.mark.asyncio(loop_scope="session")
async def test_select_point(monkeypatch):
    """A click on a device shows its points; on a point, its history and properties."""
    async with BAC0.start(ip=_ip(), port=47831, localObjName="dashboard_point") as bacnet:
        dev = FakeDevice(bacnet)
        dev.properties.network = bacnet
        zone = dev["ZN-T"]
        other = NumericPoint(
            device=dev, pointType="analogValue", pointAddress=2, pointName="ZN-SP[1]", units_state="degreesCelsius"
        )
        # Same last value as ZN-T: points must not be compared with ==
        other._history.timestamp = list(zone._history.timestamp)
        other._history.value = list(zone._history.value)
        dev.points.append(other)
        bacnet.register_device(dev)
        reads = []
        answers = []

        async def read_multiple(args, **kwargs):
            reads.append(args)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(bacnet, "readMultiple", read_multiple)
        app = DashboardApp(bacnet, {"dev": dev}, refresh=0.1)
        try:
            with capture_bac0_output(app):
                async with app.run_test(size=(160, 48)) as pilot:
                    await pilot.pause(0.3)
                    plot = app.query_one(PlotBox)
                    table = app.query_one("#points")
                    assert not table.display

                    # One click is enough, in any column (header is the first line)
                    await pilot.click("#devices", offset=(14, 2))
                    await pilot.pause(0.2)
                    assert app.selected_device is dev
                    assert table.display and table.row_count == 2
                    assert str(table.get_row_at(1)[1]) == "ZN-SP[1]"

                    answers.append([("21.5", 85), ("degrees-celsius", 117), ("x [y]", 5120)])
                    await pilot.click("#points", offset=(20, 2))
                    await pilot.pause(0.3)
                    assert len(reads) == 1 and reads[0].endswith("analogValue:2 all")
                    assert len(plot.points) == 1 and plot.points[0] is other
                    results = "\n".join(_lines(app, "#results"))
                    assert "FakeDev/ZN-SP[1] (analogValue:2)" in results
                    assert "present-value" in results and "21.5" in results
                    assert "5120" in results and "x [y]" in results

                    # A refresh updates the values and keeps the cursor
                    other._history.timestamp.append(datetime.now().astimezone())
                    other._history.value.append(33.0)
                    await pilot.pause(0.3)
                    assert str(table.get_row_at(1)[2]) == "33.00"
                    assert table.cursor_row == 1
                    assert len(reads) == 1  # refreshing reads nothing

                    # Keyboard; the plot is replaced, plot() adds to it
                    answers.append(RuntimeError("no luck"))
                    await pilot.press("up", "enter")
                    await pilot.pause(0.3)
                    assert len(reads) == 2
                    assert len(plot.points) == 1 and plot.points[0] is zone
                    results = " ".join(" ".join(_lines(app, "#results")).split())  # wrapped
                    assert "ZN-T not read: RuntimeError: no luck" in results
                    app.plot(other)
                    assert len(plot.points) == 2
                    app.unplot(other)
                    assert len(plot.points) == 1 and plot.points[0] is zone

                    # No answer: what was read before is shown, and kept
                    app.action_clear_results()
                    answers.append([])
                    await pilot.press("down", "enter")
                    await pilot.pause(0.3)
                    results = " ".join(_lines(app, "#results"))
                    assert "no answer" in results and "present-value" in results
                    assert other.properties.bacnet_properties[85] == "21.5"
                    assert "ready" in _static(app, "#activity-label")

                    # Offline device: nothing is read
                    count = len(reads)
                    monkeypatch.setitem(display._DEVICE_STATES, "FakeDevice", ("offline", "", "yellow"))
                    await pilot.press("enter")
                    await pilot.pause(0.3)
                    assert len(reads) == count
                    assert "the device is offline" in " ".join(_lines(app, "#results"))
                    if os.getenv("SHOT"):
                        app.save_screenshot(os.environ["SHOT"])
        finally:
            bacnet.unregister_device(dev)


@pytest.mark.asyncio(loop_scope="session")
async def test_write_to_point(monkeypatch):
    """Right-click (or w): write, override, simulate or auto, with the right requests."""
    from bacpypes3.apdu import Error

    async with BAC0.start(ip=_ip(), port=47832, localObjName="dashboard_write") as bacnet:
        dev = FakeDevice(bacnet)
        dev.properties.network = bacnet

        def add(cls, kind, name, units_state):
            dev.points.append(cls(device=dev, pointType=kind, pointAddress=1, pointName=name, units_state=units_state))

        add(NumericPoint, "analogOutput", "VLV-O", "percent")
        add(NumericPoint, "analogValue", "ZN-SP", "degreesCelsius")
        add(BooleanPoint, "binaryOutput", "FAN-C", ("Stopped", "Running"))
        add(EnumPoint, "multiStateValue", "MODE", ["Auto", "Heat", "Cool"])
        ai, ao, av, bo, mv = range(5)
        bacnet.register_device(dev)

        writes = []
        device = {}  # (object, property): value
        refuse = []  # answers to the next writes

        async def write(request):
            address, kind, instance, prop, value, *priority = request.split()
            writes.append(f"{kind} {prop} {value} {' '.join(priority)}".strip())
            if refuse:
                return refuse.pop(0)
            if value != "null":
                device[kind, prop] = {"True": True, "False": False}.get(value, value)

        async def read(request, **kwargs):
            words = request.replace(":", " ").split()
            value = device.get((words[-3], words[-1]), 0)
            if words[-1] != "presentValue":
                return value
            return int(value == "active") if "binary" in request else float(value) if "analog" in request else int(value)

        monkeypatch.setattr(bacnet, "_write", write)
        monkeypatch.setattr(bacnet, "read", read)
        app = DashboardApp(bacnet, {"dev": dev}, refresh=0.1)
        try:
            with capture_bac0_output(app):
                async with app.run_test(size=(160, 48)) as pilot:
                    app.show(dev)
                    await pilot.pause(0.3)

                    async def ask(row):
                        writes.clear()
                        app.action_clear_results()
                        await pilot.click("#points", offset=(20, row + 1), button=3)
                        await pilot.pause(0.2)
                        assert isinstance(app.screen, WriteScreen)

                    async def results():
                        await pilot.pause(0.3)
                        assert not isinstance(app.screen, WriteScreen)
                        return " ".join(" ".join(_lines(app, "#results")).split())

                    async def button(name):
                        await pilot.click(f"#{name}")
                        return await results()

                    # Output: priority 8. Nothing is written before the answer, and
                    # the right-click does not select the point
                    await ask(ao)
                    assert app.query_one("#points").cursor_row == ao
                    assert app.selected_point is None and writes == []
                    assert "priority 8" in str(app.screen.query_one("#write-effects").render())
                    if os.getenv("SHOT"):
                        app.save_screenshot(os.environ["SHOT"])
                    await pilot.press(*"45,5", "enter")  # decimal comma
                    text = await results()
                    assert writes == ["analogOutput presentValue 45.5 - 8"]
                    assert "VLV-O : 45.50 percent OVR" in text
                    await ask(ao)
                    await button("auto")
                    assert writes == ["analogOutput presentValue null - 8"]
                    assert not dev["VLV-O"].properties.overridden[0]

                    # Value: priority 16, auto too. The value shown is read after the
                    # write, not the one just read before
                    await dev["ZN-SP"].value
                    await ask(av)
                    await pilot.press(*"22")
                    assert "ZN-SP : 22.00" in await button("write")
                    assert writes == ["analogValue presentValue 22 - 16"]
                    await ask(av)
                    await button("auto")
                    assert writes == ["analogValue presentValue null - 16"]

                    # Input: simulated, then back in service
                    await ask(ai)
                    await pilot.press(*"-3", "enter")
                    assert "ZN-T : -3.00 degreesCelsius SIM" in await results()
                    assert writes[0] == "analogInput outOfService True"
                    assert writes[1] == "analogInput presentValue -3"
                    # Same value again: written even if BAC0 believes it is there
                    await ask(ai)
                    await pilot.press(*"-3", "enter")
                    await results()
                    assert "analogInput presentValue -3" in writes
                    await ask(ai)
                    await button("auto")
                    assert writes == ["analogInput outOfService False"]
                    assert not dev["ZN-T"].properties.simulated[0]

                    # Binary and multistate: choose a state (the current one is selected)
                    await ask(bo)
                    await pilot.press("down", "enter")
                    assert "FAN-C : True Running OVR" in await button("write")
                    assert writes == ["binaryOutput presentValue active - 8"]
                    await ask(bo)
                    assert app.screen.query_one("#write-states").pressed_index == 1
                    await pilot.press("escape")
                    await results()
                    await ask(mv)
                    await pilot.click(app.screen.query("RadioButton")[2])
                    assert "MODE : Cool" in await button("write")
                    assert writes == ["multiStateValue presentValue 3 - 16"]

                    # Not a number: says so, writes nothing. Cancel. From the keyboard
                    app.query_one("#points").move_cursor(row=ao)
                    app.query_one("#points").focus()
                    writes.clear()
                    await pilot.press("w")
                    await pilot.pause(0.2)
                    await pilot.press(*"abc", "enter")
                    await pilot.pause(0.2)
                    assert "Type a number" in str(app.screen.query_one("#write-error").render())
                    await button("cancel")
                    assert writes == []

                    # Refused by the device: not shown as written nor overridden
                    await ask(ao)
                    refuse.append(Error(service_choice=15, errorClass="property", errorCode="writeAccessDenied"))
                    await pilot.press(*"50", "enter")
                    text = await results()
                    assert "refused by the device" in text and "write-access-denied" in text
                    assert not dev["VLV-O"].properties.overridden[0]

                    # Offline device: no window
                    monkeypatch.setitem(display._DEVICE_STATES, "FakeDevice", ("offline", "", "yellow"))
                    await pilot.click("#points", offset=(20, 1), button=3)
                    assert "the device is offline" in await results()
        finally:
            bacnet.unregister_device(dev)


@pytest.mark.asyncio(loop_scope="session")
async def test_connect_to_discovered_device(monkeypatch):
    """Right-click (or c) on a discovered device: dev_<id> = await BAC0.device(...)."""
    import asyncio

    from BAC0.core.devices.Device import DeviceDisconnected

    async with BAC0.start(ip=_ip(), port=47833, localObjName="dashboard_connect") as bacnet:
        bacnet.discoveredDevices = {
            f"device,{i}": {"object_instance": ("device", i), "address": address, "network_number": {2}}
            for i, address in ((9001, "2:5"), (9002, "192.168.1.20:47809"))
        }
        calls = []
        release = asyncio.Event()
        answers = []
        made = []

        async def device(address, device_id, network):
            calls.append((address, device_id, network))
            await release.wait()
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            if answer == "connected":
                dev = FakeDevice(network)
                network.register_device(dev)
                made.append(dev)
            else:  # BAC0.device() returns a disconnected device when there is no answer
                dev = object.__new__(DeviceDisconnected)
                dev.properties = _Props(device_id=device_id, name="", db_name=None)
            return dev

        monkeypatch.setattr(BAC0, "device", device)
        # "bacnet" is another application here: the device goes on the one displayed
        namespace = {"bacnet": "other", "net2": bacnet, "used": 1}
        app = DashboardApp(bacnet, namespace, refresh=0.1)
        try:
            with capture_bac0_output(app):
                async with app.run_test(size=(160, 48)) as pilot:
                    await pilot.pause(0.3)

                    async def ask(row=0):
                        await pilot.click("#devices", offset=(14, row + 2), button=3)
                        await pilot.pause(0.2)

                    async def results():
                        await pilot.pause(0.3)
                        return " ".join(" ".join(_lines(app, "#results")).split())

                    # Default name, command shown; Escape does nothing
                    await ask(1)
                    assert isinstance(app.screen, ConnectScreen)
                    assert app.screen.query_one("#connect-name").value == "dev_9002"
                    shown = str(app.screen.query_one("#connect-command").render())
                    assert shown == "dev_9002 = await BAC0.device('192.168.1.20:47809', 9002, net2)"
                    if os.getenv("SHOT"):
                        app.save_screenshot(os.environ["SHOT"])
                    await pilot.press("escape")
                    await pilot.pause(0.2)
                    assert calls == [] and "dev_9002" not in namespace

                    # Names that can't be used
                    await ask()
                    for name, message in (("2x", "Not a valid name"), ("class", "Not a valid name"),
                                          ("", "Not a valid name"), ("used", "already used"), ("show", "already used")):
                        await pilot.press("end", "ctrl+u", *name, "enter")
                        await pilot.pause(0.1)
                        assert message in str(app.screen.query_one("#connect-error").render()), name
                    await pilot.press("escape")
                    await pilot.pause(0.2)
                    assert calls == []

                    # No answer, then an error: says so, and the same name can be used again
                    answers.extend(["nothing", RuntimeError("no route")])
                    await ask()
                    await pilot.press("enter")
                    await pilot.pause(0.2)
                    assert calls == [("2:5", 9001, bacnet)]
                    await ask()  # still connecting
                    assert not isinstance(app.screen, ConnectScreen)
                    assert "Already connecting" in await results()
                    release.set()
                    assert "No answer from device 9001" in await results()
                    await ask()
                    await pilot.press("enter")
                    assert "RuntimeError: no route" in await results()

                    # Connected: its points are shown, and the command is in the history
                    answers.append("connected")
                    app.query_one("#devices").focus()
                    await pilot.press("c")
                    await pilot.pause(0.2)
                    await pilot.click("#connect")
                    text = await results()
                    assert "Connected: dev_9001 is FakeDev (1 points)" in text
                    assert namespace["dev_9001"] is made[0] and app.selected_device is made[0]
                    assert app.query_one("#points").row_count == 1
                    assert app.query_one("#command").history[-1] == "dev_9001 = await BAC0.device('2:5', 9001, net2)"

                    # Already connected
                    await ask()
                    assert not isinstance(app.screen, ConnectScreen)
                    assert "Already connected to device 9001. It is dev_9001" in await results()
                    assert len(calls) == 3
        finally:
            for dev in made:
                bacnet.unregister_device(dev)


class TrendNetwork:
    """A trendLog served like a controller does: 10 records or less per request."""

    database = None

    def __init__(self, count, per_request=10, first=1):
        from bacpypes3.basetypes import DateTime, LogRecord, LogRecordLogDatum, LogStatus
        from bacpypes3.primitivedata import Date, Time

        self.start = datetime(2026, 12, 1)
        self.first = first  # oldest sequence number still in the buffer
        self.per_request = per_request
        self.requests = []
        self.fail_at = None

        def record(number):
            when = self.start + timedelta(minutes=10 * number)
            datum = {"logStatus": LogStatus([1, 0, 0])} if number == 3 else {"realValue": float(number)}
            return LogRecord(
                timestamp=DateTime(date=Date(when.date()), time=Time(when.time())),
                logDatum=LogRecordLogDatum(**datum),
            )

        self.record = record
        self.records = {n: record(n) for n in range(first, count + 1)}

    async def read(self, request, **kwargs):
        prop = request.split()[-1]
        if prop == "totalRecordCount":
            return max(self.records, default=0)
        if prop == "recordCount":
            return len(self.records)
        return _Props(objectIdentifier=("analog-input", 1), deviceIdentifier=None)

    async def readRange(self, request, range_params=None):
        from bacpypes3.apdu import AbortPDU

        assert request == "2:5 trendLog:7 logBuffer"
        first, count = range_params[1], min(range_params[4], self.per_request)
        self.requests.append(first)
        if self.fail_at is not None and first >= self.fail_at:
            return AbortPDU(reason=4)
        return [self.records[n] for n in range(first, first + count) if n in self.records]


def _trend(network):
    from BAC0.core.devices.Trends import TrendLog

    dev = FakeDevice(network)
    dev.properties.network = network
    trend = TrendLog("7", dev)
    trend.properties.object_name = "TL-ZN-T"
    trend.properties.description = "Zone log"
    trend.properties.log_interval = 60000
    dev.trendlogs = [trend]
    return dev, trend


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("count, per_request, first", [(0, 10, 1), (1, 10, 1), (10, 10, 1), (11, 10, 1), (25, 4, 1), (40, 10, 19)])
async def test_trend_reads_every_record(count, per_request, first):
    network = TrendNetwork(count, per_request, first)
    dev, trend = _trend(network)
    assert len(await trend.history) == len(network.records)

    # Then only the new ones
    network.requests.clear()
    assert len(await trend.history) == len(network.records)
    assert network.requests == []
    network.records[count + 1] = network.record(count + 1)
    assert len(await trend.history) == len(network.records)
    assert network.requests == [count + 1]


@pytest.mark.asyncio(loop_scope="session")
async def test_trend_error_and_plot():
    from BAC0.core.io.IOExceptions import NoResponseFromController

    network = TrendNetwork(200)
    dev, trend = _trend(network)
    network.fail_at = 21
    with pytest.raises(NoResponseFromController, match="TL-ZN-T"):
        await trend.history
    assert len(trend.properties._history_components) == 20
    network.fail_at = None
    network.requests.clear()
    assert len(await trend.history) == 200
    assert network.requests[0] == 21  # goes on from there

    xs, ys = display.history_xy(trend)
    assert len(ys) == 199 and 3.0 not in ys  # the log status is not a value
    assert xs == sorted(xs) and xs[0] == network.start + timedelta(minutes=10)
    # With a point (its timestamps have a timezone); dates on more than a day
    text = display.history_plot([trend, dev["ZN-T"]], 100, 20).plain
    assert "TL-ZN-T (degreesCelsius)" in text and "12-01 00:10" in text


@pytest.mark.asyncio(loop_scope="session")
async def test_select_trendlog():
    """TrendLogs are listed after the points; a click reads and plots the records."""
    async with BAC0.start(ip=_ip(), port=47834, localObjName="dashboard_trend") as bacnet:
        network = TrendNetwork(25)
        dev, trend = _trend(network)
        app = DashboardApp(bacnet, {"dev": dev}, refresh=0.1)
        with capture_bac0_output(app):
            async with app.run_test(size=(160, 48)) as pilot:
                app.show(dev)
                await pilot.pause(0.3)
                table = app.query_one("#points")
                assert [str(cell) for cell in table.get_row_at(1)] == [
                    "trendLog:7", "TL-ZN-T", "-", "0 records", "", "Zone log"
                ]
                assert network.requests == []  # listing reads nothing

                await pilot.click("#points", offset=(20, 2))
                await pilot.pause(0.5)
                plot = app.query_one(PlotBox)
                assert len(plot.points) == 1 and plot.points[0] is trend
                assert network.requests == [1, 11, 21]
                assert "TL-ZN-T" in str(plot.render())
                assert [str(cell) for cell in table.get_row_at(1)][2:4] == ["25.00", "25 records"]
                results = " ".join(" ".join(_lines(app, "#results")).split())
                assert "analog-input:1" in results and "2026-12-01 00:10:00" in results and "0:10:00" in results
                assert "ready" in _static(app, "#activity-label")
                if os.getenv("SHOT"):
                    app.save_screenshot(os.environ["SHOT"])

                # Not writable; an error is shown and what was read stays plotted
                await pilot.click("#points", offset=(20, 2), button=3)
                await pilot.pause(0.2)
                assert not isinstance(app.screen, WriteScreen)
                network.records[26] = network.record(26)
                network.fail_at = 26
                await _type_in(app, pilot, "plot(dev['ZN-T'], dev.trendlogs[0])")
                assert len(plot.points) == 2
                results = " ".join(" ".join(_lines(app, "#results")).split())
                assert "Can't write to TL-ZN-T: it is a trendLog" in results
                assert "Records of FakeDev/TL-ZN-T not read" in results


async def _type_in(app, pilot, command):
    app.query_one("#command").focus()
    await _type(pilot, command)


def test_point_tables():
    from bacpypes3.basetypes import PriorityArray, PriorityValue, PropertyIdentifier
    from bacpypes3.primitivedata import Null, Real
    from rich.console import Console

    point = FakeDevice(None)["ZN-T"]
    unused = [PriorityValue(null=Null(()))] * 15
    point.properties.bacnet_properties = {
        87: str(PriorityArray([*unused, PriorityValue(real=Real(3.5))])),
        371: str([PropertyIdentifier(85), PropertyIdentifier(77)]),
        28: "a <b> [c]",
    }
    console = Console(width=120)
    with console.capture() as capture:
        console.print(display.points_table([point]), display.point_properties_table(point))
    text = capture.get()
    assert "20.90" in text and "degreesCelsius" in text and "Zone Temperature" in text
    assert "priority-array" in text and "16: 3.5" in text and "null" not in text
    assert "[present-value, object-name]" in text
    assert "a <b> [c]" in text
    assert display._property_text(str(PriorityArray([*unused, unused[0]]))) == "all null"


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


def _help_target(node):
    """Class (or module) that a name of the help commands stands for."""
    from BAC0.core.devices.Device import RPMDeviceConnected
    from BAC0.core.devices.Trends import _TrendLog
    from BAC0.scripts.Lite import Lite

    if isinstance(node, ast.Name):
        return {"dev": RPMDeviceConnected, "bacnet": Lite, "BAC0": BAC0, "task": RecurringTask}.get(node.id, DashboardApp)
    if isinstance(node, ast.Subscript):
        is_trend = isinstance(node.slice, ast.Constant) and node.slice.value.startswith("TL-")
        return _TrendLog if is_trend else NumericPoint
    raise AssertionError(f"unexpected {ast.dump(node)}")


@pytest.mark.parametrize("entry", DashboardHelp.ENTRIES, ids=lambda entry: entry.command)
def test_help_commands_match_the_api(entry):
    """Each command compiles; its function, arguments and use of await are right."""
    tree = ast.parse(entry.command)
    compile(entry.command, "<help>", "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    assert entry.summary
    statement = tree.body[0]
    if isinstance(statement, ast.AsyncFunctionDef):  # my_task: run in test_help_recurring_task
        return
    if isinstance(statement, ast.ImportFrom):
        if statement.module != "mytasks":  # the user's file
            exec(entry.command, {})
        return
    node = statement.value
    awaited = isinstance(node, ast.Await)
    if awaited:
        node = node.value
    call = node if isinstance(node, ast.Call) else None
    if call:
        node = call.func

    if isinstance(node, ast.ListComp) or getattr(node, "id", None) == "my_task":
        return  # test_help_recurring_task
    if isinstance(node, ast.Name) and node.id == "RecurringTask":
        inspect.signature(RecurringTask).bind(*call.args, **{k.arg: k.value for k in call.keywords})
    elif isinstance(node, ast.Name):  # show(dev), plot(...)
        app = DashboardApp(object(), {})
        function = app.namespace[node.id]
        inspect.signature(function).bind(*call.args, **{k.arg: k.value for k in call.keywords})
        assert not awaited
    elif isinstance(node, ast.Attribute):
        owner = _help_target(node.value)
        if node.attr == "discoveredDevices":  # set in Lite.__init__
            return
        member = inspect.getattr_static(owner, node.attr)
        if call is None:
            assert isinstance(member, property)
            assert awaited == inspect.iscoroutinefunction(member.fget)
        else:
            args = list(call.args) if inspect.ismodule(owner) else [None, *call.args]
            inspect.signature(member).bind(*args, **{k.arg: k.value for k in call.keywords})
            assert awaited == inspect.iscoroutinefunction(member)
    else:  # dev[...], dev['ZN-SP'] = 22
        assert isinstance(node, (ast.Subscript, ast.Constant))


def test_help_search():
    assert DashboardHelp.search() == DashboardHelp.ENTRIES
    assert any("_write(" in entry.command for entry in DashboardHelp.search("WRITE property"))
    assert all("overrid" in str(entry).lower() for entry in DashboardHelp.search("overrid"))
    assert DashboardHelp.search("write nothinglikethis") == []


@pytest.mark.asyncio(loop_scope="session")
async def test_help_screen():
    async with BAC0.start(ip=_ip(), port=47822, localObjName="dashboard_help") as bacnet:
        app = DashboardApp(bacnet, {}, refresh=0.1)
        with capture_bac0_output(app):
            async with app.run_test(size=(120, 40)) as pilot:
                command = app.query_one("#command")

                # F1 opens it, Escape closes it and keeps the line being typed
                await pilot.press(*"abc", "f1")
                await pilot.pause(0.3)  # the boxes refresh behind it
                assert isinstance(app.screen, HelpScreen)
                assert app.screen.entries == DashboardHelp.ENTRIES
                await pilot.press("escape")
                await pilot.pause()
                assert not isinstance(app.screen, HelpScreen)
                assert command.value == "abc"
                await pilot.press("ctrl+u")

                # ?text searches; Down and Enter put the command in the line, not run
                await _type(pilot, "?discover")
                expected = DashboardHelp.search("discover")
                assert app.screen.entries == expected
                assert expected[0].summary in str(app.screen.query_one("#help-details").render())
                await pilot.press("down")
                await pilot.pause()
                assert expected[1].summary in str(app.screen.query_one("#help-details").render())
                await pilot.press("enter")
                await pilot.pause()
                assert command.value == expected[1].command
                assert command.has_focus
                assert not any(expected[1].command in line for line in _lines(app, "#results"))
                assert "?discover" not in command.history
                await pilot.press("ctrl+u")

                # help('text') too; the search filters while typing; no match is safe
                await _type(pilot, "help('cov')")
                assert app.screen.entries == DashboardHelp.search("cov")
                await pilot.press(*"zzz")
                await pilot.pause()
                assert app.screen.entries == []
                assert "No command found" in str(app.screen.query_one("#help-details").render())
                await pilot.press("enter")
                assert isinstance(app.screen, HelpScreen)
                await pilot.press("escape")
                await pilot.pause()

                # A click chooses a command
                await _type(pilot, "?reinitialize")
                await pilot.click("#help-list", offset=(5, 1))
                await pilot.pause()
                assert command.value.startswith("bacnet.reinitialize(")
                await pilot.press("ctrl+u")

                # help(function) shows its signature and description in Results
                await _type(pilot, "help(bacnet.read)")
                assert any("await read(args" in line for line in _lines(app, "#results"))

                # Ctrl+Q leaves the dashboard from the help too
                await pilot.press("f1")
                await pilot.pause()
                await pilot.press("ctrl+q")
                await pilot.pause()
                assert app._exit


def _device(*names):
    """A real device object (never connected) with points."""
    from BAC0.core.devices.Device import RPMDeviceConnected

    dev = object.__new__(RPMDeviceConnected)
    dev._list_of_trendlogs = {"trendLog_1": ("TL-ZN-T", _Props(properties=_Props(object_name="TL-ZN-T")))}
    fake = FakeDevice(None)
    dev.points = [
        NumericPoint(device=fake, pointType="analogInput", pointAddress=i, pointName=name, units_state="percent")
        for i, name in enumerate(names)
    ]
    return dev


def test_complete():
    class Trap:
        """Completion must not run any of these."""

        def __getattr__(self, name):
            raise AssertionError("evaluated")

        def __getitem__(self, name):
            raise AssertionError("evaluated")

        @property
        def network(self):
            raise AssertionError("evaluated")

    from BAC0.scripts.Lite import Lite

    names = {
        "dev": _device("ZN-T", "ZN-SP", "Supply Fan", "O'Brien"),
        "device2": 1,
        "bacnet": object.__new__(Lite),
        "BAC0": BAC0,
        "trap": Trap(),
        "config": {"alpha": {"beta": 1}},
        "_hidden": 1,
    }

    def found(text):
        return complete(text, names).names

    # Variables, with await in front or in the arguments of a function
    assert {"dev", "device2"} <= set(found("de"))
    assert found("await bac") == ["BAC0", "bacnet"]
    assert "dev" in found("plot(")
    assert "_hidden" not in found("plot(") and found("_hid") == ["_hidden"]
    assert found("awa") == ["await"]

    # Attributes; private ones only with _, except the documented ones
    assert "read_property" in found("await dev.read")
    assert "_discover" in found("bacnet.") and "_startup" not in found("bacnet.")
    assert "_write" in found("bacnet._wr")
    assert found("BAC0.dev") == ["device"]
    assert "lastValue" in found("dev['ZN-T'].last")
    assert "device_id" not in found("dev['ZN-T'].properties.zzz")
    assert "description" in found("dev['ZN-T'].properties.desc")

    # Points and trendLogs of a device, any case, in the middle of a name too
    assert found("dev['zn") == ["ZN-SP", "ZN-T"]
    assert found("dev['fan") == ["Supply Fan"]
    assert found("dev['TL") == ["TL-ZN-T"]
    assert complete("plot(dev['ZN-T'], dev[\"ZN-S", names).closing == '"]'
    assert complete("dev[['ZN-T', 'ZN-S", names) == (len("dev[['ZN-T', '"), ["ZN-SP"], "'")
    assert found("dev['O") == [] and found('dev["O') == ["O'Brien"]
    assert found("config['alpha']['b") == ["beta"]

    # Nothing evaluated, nothing in other strings, no error on incomplete code
    assert "network" in found("trap.net")
    for text in ("trap.network.", "trap['a'].", "trap['", "dev.points[0].", "f(1).re", "1.",
                 "bacnet.read('2:5 analogInput 1 pre", "x.y.z", "dev['nope'].", "dev['ZN-T'", "dev['ZN-T']", "f(1)"):
        assert found(text) == [], text


@pytest.mark.asyncio(loop_scope="session")
async def test_tab_completion():
    async with BAC0.start(ip=_ip(), port=47824, localObjName="dashboard_tab") as bacnet:
        namespace = {"dev": _device("ZN-SP", "ZN-T", "ZN-T2", "Supply Fan")}
        app = DashboardApp(bacnet, namespace, refresh=60)
        with capture_bac0_output(app):
            async with app.run_test(size=(120, 40)) as pilot:
                line = app.query_one("#command")
                names = app.query_one(CompletionList)

                # One name: completed and closed
                await pilot.press(*"dev['sup", "tab")
                assert line.value == "dev['Supply Fan']"
                assert not names.display
                await pilot.press("ctrl+u")

                # Several: common start and list, then each Tab gives the next
                await pilot.press(*"dev['z", "tab")
                await pilot.pause()
                assert line.value == "dev['ZN-"
                assert names.display and "ZN-T2" in str(names.render())
                assert names.region.bottom <= line.region.y and names.region.height >= 3
                await pilot.press("tab")
                assert line.value == "dev['ZN-SP']"
                await pilot.press("tab", "tab")
                assert line.value == "dev['ZN-T2']"
                await pilot.press("shift+tab")
                assert line.value == "dev['ZN-T']"
                await pilot.pause()
                assert names.display

                # Typing goes on from there and closes the list
                await pilot.press(*".lastV", "tab")
                await pilot.pause()
                assert line.value == "dev['ZN-T'].lastValue"
                assert not names.display
                await pilot.press("ctrl+u")

                # In the middle of a line, with the bracket already closed
                await pilot.press(*"plot(dev['sup'])", "left", "left", "left", "tab")
                assert line.value == "plot(dev['Supply Fan'])"
                await pilot.press("end", "ctrl+u")

                # Escape closes the list and keeps the line
                await pilot.press(*"bacnet.", "tab")
                await pilot.pause()
                assert names.display
                await pilot.press("escape")
                assert not names.display and line.value == "bacnet."

                # Nothing to complete: the focus stays; empty line: next box
                await pilot.press("ctrl+u", *"zzz", "tab")
                assert line.has_focus and line.value == "zzz"
                await pilot.press("ctrl+u", "tab")
                assert not line.has_focus


@pytest.mark.asyncio(loop_scope="session")
async def test_help_recurring_task():
    """The commands of the Recurring tasks topic work, typed in the order of the help."""

    class FakePoint:
        def __init__(self):
            self.written = []

        @property
        async def value(self):
            return 10

        async def write(self, value):
            self.written.append(value)

    commands = [e.command for e in DashboardHelp.ENTRIES if e.topic.startswith("Recurring tasks")]
    function, once, imports, create, start, stop, stop_by_name, create_with_argument = commands[:8]
    log_message = next(c for c in commands if "bacnet.log(" in c)
    async with BAC0.start(ip=_ip(), port=47825, localObjName="dashboard_task") as bacnet:
        dev = {"ZN-SP": FakePoint(), "OAT": FakePoint()}
        written = dev["ZN-SP"].written
        app = DashboardApp(bacnet, {"dev": dev}, refresh=60)

        def running():
            return [task.name for task in bacnet.tasks].count("my_task")

        with capture_bac0_output(app):
            async with app.run_test(size=(120, 40)) as pilot:
                # The full example of the first entry is visible in the details
                await _type(pilot, "?task")
                assert app.screen.entries[0].command == function
                details = app.screen.query_one("#help-details")
                assert details.region.height >= 11
                await pilot.press("escape")

                async def run(command):
                    await app.run_command(command)
                    await pilot.pause(0.1)

                await run(function)
                await run(once)
                assert written == [12]
                await run(imports)
                await run(create)
                await run(start)
                assert written == [12, 12] and running() == 1
                await run(stop)
                assert running() == 0

                # Typed twice: the new task replaces the first. Stopped by name
                for command in (create, start, create, start):
                    await run(command)
                assert running() == 1
                await run(stop_by_name)
                assert running() == 0
                assert len(bacnet.tasks) > 0  # the tasks of BAC0 still run

                written.clear()
                await run("async def my_task(device): await device['ZN-SP'].write(22)")
                await run(create_with_argument)
                await run(start)
                assert written == [22]
                await run(stop)

                await run(log_message)
                await run(once)
                assert any("OAT is 10" in line for line in _lines(app, "#log"))
                assert not any("Error" in line for line in _lines(app, "#results"))


@pytest.mark.asyncio(loop_scope="session")
async def test_discovery_on_start(monkeypatch):
    """The dashboard discovers the devices when it opens, and says so."""
    import asyncio

    async with BAC0.start(ip=_ip(), port=47829, localObjName="dashboard_discover") as bacnet:
        calls = []
        release = asyncio.Event()
        found = {
            "device,1234": {"object_instance": ("device", 1234), "address": "2:7", "network_number": {2}}
        }
        outcome = {}

        async def fake_discover():
            calls.append(1)
            with display.status(bacnet._log, "Discovery: local Who-Is"):
                await release.wait()
            if "error" in outcome:
                raise outcome["error"]
            bacnet.discoveredDevices = outcome["devices"]

        monkeypatch.setattr(bacnet, "_discover", fake_discover)

        async def open_dashboard(discover=True):
            """Returns Results, then the title and activity during and after."""
            release.clear()
            app = DashboardApp(bacnet, {}, refresh=0.2, discover=discover)
            with capture_bac0_output(app):
                async with app.run_test(size=(160, 48)) as pilot:
                    await pilot.pause(0.3)
                    during = app.query_one("#devices").border_title, _static(app, "#activity-label")
                    await _type(pilot, "20 + 22")  # the command line works meanwhile
                    assert "42" in _lines(app, "#results")
                    release.set()
                    await pilot.pause(0.3)
                    after = app.query_one("#devices").border_title, _static(app, "#activity-label")
                    return " ".join(_lines(app, "#results")), during, after

        # Nothing found: says what to check
        outcome["devices"] = None
        results, during, after = await open_dashboard()
        assert "Looking for BACnet devices" in results
        assert "searching" in during[0] and "local Who-Is" in during[1]
        assert after[0] == "Devices (0)" and "ready" in after[1]
        assert "no device found" in results

        # An error is shown, the dashboard stays open
        outcome["error"] = RuntimeError("no route")
        results, _, after = await open_dashboard()
        assert "Discovery failed: RuntimeError: no route" in results
        assert after[0] == "Devices (0)"
        del outcome["error"]

        # Not asked for
        assert len(calls) == 2
        results, during, _ = await open_dashboard(discover=False)
        assert len(calls) == 2
        assert "Looking for" not in results and "searching" not in during[0]

        outcome["devices"] = found
        results, _, after = await open_dashboard()
        assert len(calls) == 3
        assert "1 device found" in results
        assert after[0] == "Devices (1)"

        # Opened again: the devices are already known
        await open_dashboard()
        assert len(calls) == 3


@pytest.mark.asyncio(loop_scope="session")
async def test_quit_during_discovery():
    """Ctrl+Q does not wait for the (real) discovery."""
    async with BAC0.start(ip=_ip(), port=47830, localObjName="dashboard_quit") as bacnet:
        app = DashboardApp(bacnet, {}, discover=True)
        with capture_bac0_output(app):
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.pause(0.3)
                assert app.discovering
                await pilot.press("ctrl+q")
        assert not app.discovering
        assert app._exception is None
        assert not bacnet.discoveredDevices

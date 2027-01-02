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
from BAC0.core.devices.Points import NumericPoint  # noqa: E402
from BAC0.core.utils import display  # noqa: E402
from BAC0.core.utils.notes import STDOUT_HANDLER_NAME  # noqa: E402
from BAC0.scripts import DashboardHelp  # noqa: E402
from BAC0.tasks.RecurringTask import RecurringTask  # noqa: E402
from BAC0.scripts.DashboardComplete import complete  # noqa: E402
from BAC0.scripts.Dashboard import (  # noqa: E402
    CompletionList,
    DashboardApp,
    HeaderBar,
    HelpScreen,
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

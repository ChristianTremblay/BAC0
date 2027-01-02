#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
Comparing a point starts a background read if its last value is too old: more than
5 seconds, or 1.5 times the delay when it is polled (doc/source/controller.rst).
"""
import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from bacpypes3.basetypes import BinaryPV

from BAC0.core.devices.Points import BooleanPoint, EnumPoint, NumericPoint
from BAC0.core.io.IOExceptions import NoResponseFromController


class FakeNetwork:
    """Answers every read with the next value, without a BACnet network."""

    database = None

    def __init__(self, *values):
        self.values = list(values)
        self.reads = 0

    async def read(self, request, vendor_id=0):
        self.reads += 1
        await asyncio.sleep(0)
        value = self.values.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


async def make_point(cls, *values, units_state=None, age=0):
    """A point that read its first value `age` seconds ago."""
    network = FakeNetwork(*values)
    properties = SimpleNamespace(
        network=network, name="device", address="2:5", vendor_id=0
    )
    device = SimpleNamespace(properties=properties, binary_states={}, multi_states={})
    point = cls(
        device=device,
        pointType="analogValue",
        pointAddress=1,
        pointName="point",
        units_state=units_state,
    )
    await point.value
    age = timedelta(seconds=age)
    point._history.timestamp[-1] -= age
    timestamp, value = point._cache["_previous_read"]
    point._cache["_previous_read"] = (timestamp - age, value)
    return point, network


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "cls, values, units_state, expected",
    [
        (NumericPoint, (10.0, 20.0), "degreesCelsius", 20),
        (BooleanPoint, (BinaryPV.inactive, BinaryPV.active), ("Off", "On"), True),
        (EnumPoint, (1, 2), ["Normal", "Alarm"], "Alarm"),
    ],
)
async def test_old_value_is_updated(cls, values, units_state, expected):
    point, network = await make_point(cls, *values, units_state=units_state, age=10)
    # The comparison itself uses the last value
    assert not point == expected
    await asyncio.sleep(0.05)
    assert network.reads == 2
    assert point == expected


@pytest.mark.asyncio
async def test_recent_value_is_not_updated():
    point, network = await make_point(NumericPoint, 10.0, 20.0, age=2)
    assert point == 10
    assert point._update_task is None
    await asyncio.sleep(0.05)
    assert network.reads == 1


@pytest.mark.asyncio
async def test_only_one_update_at_a_time():
    point, network = await make_point(NumericPoint, 10.0, 20.0, 30.0, age=10)
    assert point > 5 and point < 15 and point + 1 == 11
    await asyncio.sleep(0.05)
    assert network.reads == 2


@pytest.mark.asyncio
async def test_update_error_keeps_last_value():
    point, network = await make_point(
        NumericPoint, 10.0, NoResponseFromController("offline"), 20.0, age=10
    )
    assert point == 10
    await asyncio.sleep(0.05)
    assert point._update_task.exception() is None
    # The next comparison tries again
    assert point == 10
    await asyncio.sleep(0.05)
    assert point == 20


def polling(delay, *, running=True, done=False):
    """Same attributes as the `_polling_task` of a point or a device."""
    return SimpleNamespace(
        task=SimpleNamespace(delay=delay, done=done), running=running
    )


async def reads_after_comparison(point, network):
    before = network.reads
    assert point == 10
    await asyncio.sleep(0.05)
    return network.reads - before


@pytest.mark.asyncio
@pytest.mark.parametrize("owner", ["point", "device"])
@pytest.mark.parametrize(
    "delay, age, reads",
    [
        (10, 12, 0),  # between two polls
        (10, 16, 1),  # a poll was missed
        (60, 80, 0),
        (60, 95, 1),
        (1, 4, 0),  # never less than 5 seconds
        (1, 6, 1),
    ],
)
async def test_polled_value_is_trusted(owner, delay, age, reads):
    point, network = await make_point(NumericPoint, 10.0, 20.0, age=age)
    polled = point if owner == "point" else point.properties.device
    polled._polling_task = polling(delay)
    assert await reads_after_comparison(point, network) == reads


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "task",
    [
        SimpleNamespace(task=None, running=False),
        polling(60, running=False),
        polling(60, done=True),
    ],
    ids=["never started", "stopped", "dead"],
)
async def test_polling_not_running(task):
    point, network = await make_point(NumericPoint, 10.0, 20.0, age=10)
    point.properties.device._polling_task = task
    assert await reads_after_comparison(point, network) == 1


@pytest.mark.asyncio
async def test_shortest_polling_delay_is_used():
    point, network = await make_point(NumericPoint, 10.0, 20.0, age=20)
    point.properties.device._polling_task = polling(60)
    assert await reads_after_comparison(point, network) == 0
    point._polling_task = polling(10)
    assert await reads_after_comparison(point, network) == 1


@pytest.mark.asyncio
async def test_real_polling_task_delay_change_and_stop():
    point, network = await make_point(NumericPoint, *[10.0] * 6)
    try:
        await point._poll(delay=60)
        assert point._polling_delay() == 60
        await point._poll(delay=20)
        assert point._polling_delay() == 20
    finally:
        await point._poll("stop")
    assert point._polling_delay() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("delay, warnings", [(60, 0), (10, 1)])
async def test_old_value_warning_follows_polling(delay, warnings, monkeypatch):
    point, network = await make_point(NumericPoint, 10.0, 20.0, age=70)
    point.properties.device._polling_task = polling(delay)
    messages = []
    monkeypatch.setattr(
        point, "log", lambda text, level=None, **kw: messages.append((level, text))
    )
    assert point == 10
    assert len([m for m in messages if m[0] == "warning"]) == warnings
    await asyncio.sleep(0.05)

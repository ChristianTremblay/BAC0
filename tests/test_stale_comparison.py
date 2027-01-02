#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
Comparing a point starts a background read if its last value is more than
5 seconds old (doc/source/controller.rst).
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

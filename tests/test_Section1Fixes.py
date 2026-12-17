#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
Regression tests for the bugs listed in CLAUDE.md, section 1.
"""
import asyncio
import importlib
from types import SimpleNamespace
from typing import AsyncGenerator

import pytest

from BAC0.tasks.Match import Match

TOLERANCE = 0.01


def _point_request(device, point, prop="presentValue"):
    return (
        f"{device.properties.address} {point.properties.type}:"
        f"{point.properties.address} {prop}"
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_point_tag(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    point = test_device["AV"]
    other = test_device["AO"]
    point.tag("site", "test")
    point.tag(None, None, lst=[("floor", "2"), ("zone", "A")])
    assert ("site", "test") in point.tags
    assert ("floor", "2") in point.tags
    assert ("zone", "A") in point.tags
    # tags are not shared between points
    assert ("site", "test") not in other.tags


@pytest.mark.asyncio(loop_scope="session")
async def test_build_rrange_request_accepts_colon(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    with_colon = bacnet.build_rrange_request("2:5 trendLog:1 logBuffer".split())
    with_space = bacnet.build_rrange_request("2:5 trendLog 1 logBuffer".split())
    assert with_colon.objectIdentifier == with_space.objectIdentifier
    assert with_colon.propertyIdentifier == with_space.propertyIdentifier


@pytest.mark.asyncio(loop_scope="session")
async def test_readMultiple_request_dict_array_index(
    network_and_devices: AsyncGenerator,
):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    request_dict = {
        "address": str(test_device.properties.address),
        "objects": {
            f"device:{test_device.properties.device_id}": [
                "objectName",
                "objectList@idx:0",
            ],
        },
    }
    address, parameter_list = await bacnet.build_rpm_request_from_dict(request_dict)
    _obj, properties = parameter_list
    # objectName has no index, objectList is read at index 0
    assert str(properties[0]) == "object-name"
    assert properties[1].propertyArrayIndex == 0

    result = await bacnet.readMultiple("", request_dict=request_dict)
    assert result


@pytest.mark.asyncio(loop_scope="session")
async def test_device_write_property(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    point = test_device_30["AV-1"]
    await test_device_30.write_property(
        (point.properties.type, point.properties.address, "presentValue"),
        44.4,
        priority=8,
    )
    value = await bacnet.read(_point_request(test_device_30, point))
    assert abs(value - 44.4) < TOLERANCE


@pytest.mark.asyncio(loop_scope="session")
async def test_point_update_description(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    point = test_device_30["AV-2"]
    await point._update_description("New description")
    assert point.properties.description == "New description"


@pytest.mark.asyncio(loop_scope="session")
async def test_device_update_description(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    await test_device_30.update_description("Device under test")
    assert test_device_30.properties.description == "Device under test"


@pytest.mark.asyncio(loop_scope="session")
async def test_match_task(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    command = test_device_30["AO-1"]
    status = test_device_30["AV-3"]
    await command.write(55.5, priority=8)
    # run one iteration of the task, without scheduling it
    await Match(status=status, command=command, delay=5, name="test_match").task()
    value = await bacnet.read(_point_request(test_device_30, status))
    assert abs(value - 55.5) < TOLERANCE


@pytest.mark.asyncio(loop_scope="session")
async def test_read_weeklySchedule_fallback(
    network_and_devices: AsyncGenerator, monkeypatch
):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )

    async def no_rpm(*args, **kwargs):
        raise RuntimeError("ReadPropertyMultiple not supported")

    values = {
        "weeklySchedule": [SimpleNamespace(daySchedule=[]) for _ in range(7)],
        "listOfObjectPropertyReferences": [],
        "reliability": "no-fault-detected",
        "priorityForWriting": 15,
        "presentValue": SimpleNamespace(get_value=lambda: 1),
    }
    reads = []

    async def fake_read(request, *args, **kwargs):
        prop = request.split()[-1]
        reads.append(prop)
        return values[prop]

    monkeypatch.setattr(bacnet, "readMultiple", no_rpm)
    monkeypatch.setattr(bacnet, "read", fake_read)

    schedule = await bacnet.read_weeklySchedule("2:5", 1)
    assert set(values) <= set(reads)
    assert schedule["priority"] == 15
    assert schedule["reliability"] == "no-fault-detected"
    assert len(schedule["week"]) == 7


def test_produal_modules_import():
    for name in ("produal_651", "produal_783"):
        module = importlib.import_module(f"BAC0.core.proprietary_objects.{name}")
        assert module._vendor_id in (651, 783)
    from bacpypes3.vendor import get_vendor_info

    assert get_vendor_info(651).get_object_class(128) is not None
    assert get_vendor_info(783).get_object_class(128) is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_offline_points_history(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    point_name = "AV"
    await test_device[point_name].value
    await test_device.save()
    await test_device.connect(db=test_device.properties.db_name)
    try:
        point = test_device[point_name]
        history = point.history
        assert len(history) > 0
        assert point.lastValue is not None
        assert point.value == point.lastValue
        assert (
            await test_device.value_from_sql(test_device.properties.db_name, point_name)
            == point.lastValue
        )
    finally:
        await test_device.connect(network=bacnet)
        await asyncio.sleep(0.5)


@pytest.mark.asyncio(loop_scope="session")
async def test_match_start_and_stop(network_and_devices: AsyncGenerator):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    command = test_device_30["AO-2"]
    status = test_device_30["AV-4"]
    await command.write(66.6, priority=8)
    await status._match(command, delay=5)
    task = status._match_task.task
    assert status._match_task.running
    for _ in range(40):
        await asyncio.sleep(0.25)
        value = await bacnet.read(_point_request(test_device_30, status))
        if abs(value - 66.6) < TOLERANCE:
            break
    assert abs(value - 66.6) < TOLERANCE
    await status._match(command, delay=0)
    assert not status._match_task.running
    await asyncio.sleep(0.1)
    assert task.aio_task.done()


@pytest.mark.asyncio(loop_scope="session")
async def test_trend_history(network_and_devices: AsyncGenerator, monkeypatch):
    from datetime import datetime, timedelta

    import BAC0
    from BAC0.core.devices.local.factory import ObjectFactory, analog_value, trendlog

    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    ip = device_app.localIPAddr.addrTuple[0]
    async with BAC0.start(
        ip=f"{ip}/24", port=47811, localObjName="trend_app"
    ) as trend_app:
        ObjectFactory.clear_objects()
        analog_value(name="TREND-AV", presentValue=1.0)
        _objects = trendlog(name="TL-TEST")
        _objects.add_objects_to_application(trend_app)
        local_tl = ObjectFactory.objects["TL-TEST"]._local
        now = datetime.now().astimezone()
        for i in range(5):
            local_tl.add_data(now - timedelta(minutes=5 - i), float(i), interval=60)

        dev = await BAC0.device(f"{ip}:47811", trend_app.Boid, bacnet, poll=0)
        try:
            if dev.creation_task is not None:
                await dev.creation_task
            trend = BAC0.TrendLog(0, dev)
            await trend.update_properties()

            # BACpypes3 0.2.0 doesn't serve ReadRange for local objects, so answer
            # with the records of the local trendLog, after building the real request.
            log_buffer = list(ObjectFactory.objects["TL-TEST"].logBuffer)
            requests = []

            async def fake_read_range(args, range_params=None, **kwargs):
                request = bacnet.build_rrange_request(
                    args.split(), range_params=range_params
                )
                requests.append(request)
                first, count = range_params[1], range_params[4]
                return log_buffer[first - 1 : first - 1 + count]

            monkeypatch.setattr(bacnet, "readRange", fake_read_range)
            his = await trend.history
            assert requests
            assert requests[0].objectIdentifier[1] == 0
            assert len(his) == 5
        finally:
            await dev._disconnect(save_on_disconnect=False)

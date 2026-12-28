#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
Canceling a COV subscription ends it right away.

The subscription task used to wait for the next notification before stopping, so
an idle subscription stayed active after being canceled.
"""
import asyncio

import pytest
from bacpypes3.primitivedata import Real


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("level", ["network", "point"])
async def test_cancel_idle_cov(network_and_devices, level):
    loop, bacnet, device_app, _, test_device, _ = network_and_devices
    point = test_device["AV"]
    local_av = device_app.this_application.app.get_object_name("AV")
    contexts = bacnet.this_application.app._cov_contexts
    received = asyncio.Queue()

    def callback(property_identifier, property_value):
        received.put_nowait(property_value)

    async def next_value(expected):
        while await received.get() != expected:
            pass

    local_av.presentValue = Real(10)
    if level == "network":
        before = set(bacnet.cov_tasks)
        address = f"{device_app.localIPAddr.addrTuple[0]}:47809"
        obj_id = ("analogValue", int(point.properties.address))
        bacnet.cov(address, obj_id, callback=callback)
        (process_id,) = set(bacnet.cov_tasks) - before
        subscription = bacnet.cov_tasks[process_id]
    else:
        await point.subscribe_cov(callback=callback)
        subscription = point.cov_task

    # Notifications keep coming after the first one
    for value in (10, 20, 30):
        local_av.presentValue = Real(value)
        await asyncio.wait_for(next_value(value), timeout=5)
    await asyncio.sleep(0.5)  # nothing left to receive
    assert not subscription.task.done()
    assert contexts

    if level == "network":
        bacnet.cancel_cov(process_id)
    else:
        await point.cancel_cov()

    done, _ = await asyncio.wait([subscription.task], timeout=2)
    if not done:  # don't leave it running for the other tests
        subscription.task.cancel()
    assert subscription.task in done
    assert not contexts

    while not received.empty():
        received.get_nowait()
    local_av.presentValue = Real(40)
    await asyncio.sleep(0.5)
    assert received.empty()

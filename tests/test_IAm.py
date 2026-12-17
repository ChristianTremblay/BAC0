#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
BAC0 sends an I-Am when it starts.

bacpypes3's Application.i_am() is a regular function. BAC0 used to wait until
it became a coroutine function, so the loop never ended and no I-Am was sent.
"""
import asyncio
from typing import AsyncGenerator

import pytest


@pytest.mark.asyncio(loop_scope="session")
async def test_i_am_is_sent(network_and_devices: AsyncGenerator, monkeypatch):
    loop, bacnet, device_app, device30_app, test_device, test_device_30 = (
        network_and_devices
    )
    # Every instance announced itself at startup
    for app in (bacnet, device_app, device30_app):
        assert app._initialized is True

    app = bacnet.this_application.app
    sent = []
    original = app.i_am

    def spy(address=None):
        sent.append(address)
        return original(address=address)

    monkeypatch.setattr(app, "i_am", spy)

    await asyncio.wait_for(bacnet.i_am(), timeout=2)
    assert sent == [None]  # None = global broadcast

    await asyncio.wait_for(bacnet.i_am(address="127.0.0.1"), timeout=2)
    assert sent == [None, "127.0.0.1"]

#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
DoOnce / OneShotTask: the function must get its argument
"""
import asyncio

import pytest

from BAC0.tasks.DoOnce import DoOnce


@pytest.mark.asyncio(loop_scope="session")
async def test_DoOnce_coroutine_with_args():
    received = []

    async def fn(arg):
        received.append(arg)

    task = DoOnce(fn=fn, args="hello")
    assert task.args == "hello"
    task.start()
    await task.aio_task
    assert received == ["hello"]


@pytest.mark.asyncio(loop_scope="session")
async def test_DoOnce_coroutine_without_args():
    # Device.do() uses DoOnce(func) with a coroutine function that takes no argument
    received = []

    async def fn():
        received.append("called")

    task = DoOnce(fn)
    task.start()
    await task.aio_task
    assert received == ["called"]


@pytest.mark.asyncio(loop_scope="session")
async def test_DoOnce_sync_function():
    received = []

    def fn(arg):
        received.append(arg)

    task = DoOnce(fn=fn, args=42)
    task.start()
    await task.aio_task
    assert received == [42]


@pytest.mark.asyncio(loop_scope="session")
async def test_DoOnce_sync_function_without_args():
    received = []

    def fn():
        received.append("called")

    task = DoOnce(fn)
    task.start()
    await asyncio.wait_for(task.aio_task, timeout=5)
    assert received == ["called"]

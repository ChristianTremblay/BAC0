#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
RecurringTask: starting a task replaces the running one with the same name, and
only that one (many BAC0 tasks share a name on purpose).
"""
import asyncio

import pytest

import BAC0
from BAC0.tasks.DoOnce import DoOnce
from BAC0.tasks.RecurringTask import RecurringTask
from BAC0.tasks.TaskManager import Task

from .conftest import _test_ip


@pytest.fixture
def started():
    """Start tasks, and stop them after the test."""
    tasks = []

    def start(task):
        tasks.append(task)
        task.start()
        return task

    yield start
    for task in tasks:
        task.stop()


def _named(name):
    return [task for task in Task.tasks if task.name == name]


@pytest.mark.asyncio(loop_scope="session")
async def test_same_name_is_replaced(started):
    runs = []

    async def old():
        runs.append("old")

    async def new():
        runs.append("new")

    first = started(RecurringTask(old, delay=0.1, minimum_delay=0.1, name="control"))
    other = started(RecurringTask(old, delay=60, name="other"))
    await asyncio.sleep(0.05)
    second = RecurringTask(new, delay=0.1, minimum_delay=0.1, name="control")
    assert _named("control") == [first]  # created, not started: nothing changes

    started(second)
    await asyncio.sleep(0.05)
    assert _named("control") == [second]
    assert first.aio_task.cancelled()
    assert not other.aio_task.done()
    runs.clear()
    await asyncio.sleep(0.3)
    assert runs and set(runs) == {"new"}


@pytest.mark.asyncio(loop_scope="session")
async def test_start_twice_runs_once(started):
    async def fn():
        pass

    task = started(RecurringTask(fn, delay=60, name="twice"))
    before = task.aio_task
    task.start()
    await asyncio.sleep(0.05)
    assert _named("twice") == [task]
    assert before.cancelled() and not task.aio_task.done()


@pytest.mark.asyncio(loop_scope="session")
async def test_not_replaced(started):
    """No name, replace=False, or another kind of task."""
    done = []

    async def fn(arg=None):
        await asyncio.sleep(0.02)
        done.append(arg)

    for _ in range(2):
        started(RecurringTask(fn, delay=60))
        started(RecurringTask(fn, delay=60, name="shared", replace=False))
    started(RecurringTask(fn, delay=60, name="shared"))
    assert len(_named("recurring")) == 2
    assert len(_named("shared")) == 3

    # ex. two bacnet.write() in a row: both have the name of the function
    done.clear()
    writes = [started(DoOnce(fn, args=n)) for n in (1, 2)]
    await asyncio.gather(*(task.aio_task for task in writes))
    assert {1, 2} <= set(done)


@pytest.mark.asyncio(loop_scope="session")
async def test_each_bac0_keeps_its_tasks():
    ip = _test_ip()
    names = ("Ping Registered Devices Task", "Cleanup Tasks List")
    async with BAC0.start(ip=ip, port=47826) as first:
        before = [len(_named(name)) for name in names]
        async with BAC0.start(ip=ip, port=47828):
            assert [len(_named(name)) for name in names] == [n + 1 for n in before]
            assert not first._ping_task.aio_task.done()

"""Deterministic offline unit tests for COV subscription teardown (#587 / #588).

No sockets, no BACnet discovery, and no arbitrary sleeps.
Covers both COVSubscription (network) and COVPointSubscription (point):
  - Positive control: active notifications are delivered normally.
  - Idle cancel: stop()/cancel_cov() terminates the task and exits the context
    without waiting for another notification.
  - Unwind order: a cancelled get_value() finishes its async cleanup before
    change_of_value().__aexit__() runs.
  - Exception cleanup: no Event.wait monitor task leaks when get_value() raises.
"""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from bacpypes3.basetypes import PropertyIdentifier

from BAC0.core.devices.Points import COVPointSubscription
from BAC0.scripts.Lite import Lite


class StubCOVContext:
    def __init__(self, fail_after_first: bool = False):
        self.values: asyncio.Queue = asyncio.Queue()
        self.values.put_nowait((PropertyIdentifier.presentValue, 0))
        self.waiting = asyncio.Event()
        self.exited = asyncio.Event()
        self.get_value_cleanup_done = asyncio.Event()
        self.cleanup_finished_before_exit = None
        self.fail_after_first = fail_after_first

    @asynccontextmanager
    async def change_of_value(self, *args):
        try:
            yield self
        finally:
            self.cleanup_finished_before_exit = self.get_value_cleanup_done.is_set()
            self.exited.set()

    async def get_value(self):
        if self.values.empty():
            if self.fail_after_first:
                raise RuntimeError("simulated transport failure")
            self.waiting.set()
        try:
            return await self.values.get()
        except asyncio.CancelledError:
            await asyncio.sleep(0)
            self.get_value_cleanup_done.set()
            raise


def _make_network(ctx: StubCOVContext) -> SimpleNamespace:
    return SimpleNamespace(
        this_application=SimpleNamespace(app=ctx),
        _log=logging.getLogger("test-cov-lifecycle"),
        log=lambda *args, **kwargs: None,
    )


def _make_point(ctx: StubCOVContext) -> SimpleNamespace:
    network = _make_network(ctx)
    device = SimpleNamespace(
        properties=SimpleNamespace(address="192.0.2.1", network=network),
    )
    return SimpleNamespace(
        properties=SimpleNamespace(
            device=device,
            type="binaryOutput",
            address=1,
            name="BO1",
        ),
        _network=network,
        _log=network._log,
        _trend=lambda _val: None,
        log=lambda *args, **kwargs: None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["network", "point"])
async def test_cancel_awaits_get_value_cleanup_before_context_exit(level):
    ctx = StubCOVContext()
    callbacks = []

    def callback(property_identifier, property_value):
        callbacks.append((property_identifier, property_value))

    if level == "network":
        lite = _make_network(ctx)
        registry = Lite.cov_tasks.fget(lite)
        before = set(registry)
        Lite.cov(lite, "192.0.2.1", ("binaryOutput", 1), callback=callback)
        (process_id,) = set(registry) - before
        sub = registry[process_id]
        task = sub.task
    else:
        sub = COVPointSubscription(point=_make_point(ctx), callback=callback)
        task = asyncio.create_task(sub.run())

    try:
        # Positive control: initial and subsequent notifications arrive while active
        await asyncio.wait_for(ctx.waiting.wait(), timeout=2)
        assert callbacks == [(PropertyIdentifier.presentValue, 0)]

        ctx.waiting.clear()
        ctx.values.put_nowait((PropertyIdentifier.presentValue, 1))
        await asyncio.wait_for(ctx.waiting.wait(), timeout=2)
        assert callbacks == [
            (PropertyIdentifier.presentValue, 0),
            (PropertyIdentifier.presentValue, 1),
        ]

        # Cancel while blocked on get_value()
        if level == "network":
            Lite.cancel_cov(lite, process_id)
            assert process_id not in registry
        else:
            sub.stop()

        done, _ = await asyncio.wait({task}, timeout=1.0)
        assert task in done, "COV task did not stop while idle"
        assert ctx.exited.is_set()
        assert ctx.cleanup_finished_before_exit is True
        assert callbacks == [
            (PropertyIdentifier.presentValue, 0),
            (PropertyIdentifier.presentValue, 1),
        ]
    finally:
        sub.stop()
        if not task.done():
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["network", "point"])
async def test_monitor_task_cleaned_up_on_exception(level):
    ctx = StubCOVContext(fail_after_first=True)
    before_tasks = set(asyncio.all_tasks())

    if level == "network":
        lite = _make_network(ctx)
        registry = Lite.cov_tasks.fget(lite)
        before = set(registry)
        Lite.cov(
            lite,
            "192.0.2.1",
            ("binaryOutput", 1),
            callback=lambda **kw: None,
        )
        (process_id,) = set(registry) - before
        sub = registry.pop(process_id)
        await asyncio.wait_for(sub.task, timeout=2)
    else:
        sub = COVPointSubscription(
            point=_make_point(ctx),
            callback=lambda **kw: None,
        )
        await asyncio.wait_for(asyncio.create_task(sub.run()), timeout=2)

    leaked = [t for t in asyncio.all_tasks() - before_tasks if not t.done()]
    for t in leaked:
        t.cancel()
    if leaked:
        await asyncio.gather(*leaked, return_exceptions=True)
    assert not leaked, f"Leaked monitor tasks: {leaked}"

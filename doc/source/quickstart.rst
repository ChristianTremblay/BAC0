.. _quickstart:

Quickstart
==========

A complete script: start BAC0, find devices, connect to one controller, read and write
points, then stop. Replace the addresses, device instance and point names with yours. ::

    import asyncio
    import BAC0

    async def main():
        # Start BAC0 on the interface that is on the BACnet network
        async with BAC0.start(ip="192.168.1.10/24") as bacnet:

            # Who-Is / I-Am discovery (awaited, so it is done on the next line)
            await bacnet._discover()
            print(bacnet.discoveredDevices)

            # Read a property directly
            value = await bacnet.read("192.168.1.20 analogInput 1 presentValue")
            print(value)

            # Build a device: reads the object list and creates points
            dev = await BAC0.device("192.168.1.20", 1234, bacnet)

            # Read a point (network read)
            print(await dev["ZN-T"].value)

            # Write presentValue at priority 8 (waits for the answer)
            await dev["ZN-SP"].write(22.5, priority=8)

            # Release the override
            await dev["ZN-SP"].write("null", priority=8)

        # Leaving the "async with" block disconnects BAC0

    asyncio.run(main())

For interactive work, use ``python -m asyncio`` or a Jupyter notebook: both accept
``await`` at the top level.

.. _awaitable-or-not:

Awaitable or fire-and-forget?
-----------------------------
BAC0 is built on asyncio. Most functions that talk to the network are coroutines and must
be awaited. A few convenience functions start a background task and return immediately:
they don't wait for the network and don't return the result. Use the underscore version
when you need to wait for completion.

==================================== ====================================== =========================================================
Function                             Behaviour                              To wait for completion
==================================== ====================================== =========================================================
``bacnet.discover(...)``             starts discovery in the background     ``await bacnet._discover(...)``
``bacnet.write("...")``              schedules the write in the background  ``await bacnet._write("...")``
``bacnet.disconnect()``              returns an ``asyncio.Task``            ``await bacnet.disconnect()``
``dev["point"] = value``             schedules a write/override/simulation  ``await dev["point"].write(...)``, ``.ovr()``, ``.sim()``
``dev["point"].poll(...)``           starts/stops polling in the background (nothing to wait for)
``bacnet.cov(...)``                  starts a COV subscription task         (runs until cancelled)
``bacnet.write_weeklySchedule(...)`` sends the request, no confirmation     read it back with ``read_weeklySchedule``
``bacnet.time_sync(...)``            sends the request                      (unconfirmed service)
``point.update_description(...)``    sends the request in the background    read it back with ``read_property``
==================================== ====================================== =========================================================

These are coroutines (``await`` them): ``bacnet.read``, ``bacnet.readMultiple``,
``bacnet.readRange``, ``bacnet.who_is``, ``bacnet.whohas``, ``bacnet.use_router``,
``bacnet.whois_router_to_network``, ``bacnet.read_weeklySchedule``, ``BAC0.device(...)``,
``point.value``, ``point.write``, ``point.sim``, ``point.release``, ``point.read_property``,
``device.read_property``, ``device.save``, ``device.connect``.

Some values are async *properties*: write them without parentheses, ex.
``await bacnet.devices``, ``await point.value``, ``await device.bacnet_properties``.

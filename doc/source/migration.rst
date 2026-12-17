Migrating from older BAC0 versions
==================================

Older BAC0 versions were built on bacpypes (version 1) and were synchronous. The current
BAC0 is built on BACpypes3 and asyncio. Scripts written for the old versions need these
changes.

Run your code in an event loop
------------------------------
BAC0 must be started inside a running asyncio event loop. In a script ::

    import asyncio
    import BAC0

    async def main():
        async with BAC0.start() as bacnet:
            ...

    asyncio.run(main())

Interactively, use ``python -m asyncio`` or a Jupyter notebook (see :doc:`connect`).
Replace ``time.sleep(x)`` with ``await asyncio.sleep(x)``: ``time.sleep`` blocks BAC0.

Await network calls
-------------------

==================================== ======================================================================================================
Old (synchronous)                    Now
==================================== ======================================================================================================
``BAC0.lite()`` / ``BAC0.connect()`` ``BAC0.start()`` (``lite`` and ``connect`` are aliases); prefer ``async with BAC0.start() as bacnet:``
``bacnet.whois()``                   ``await bacnet.who_is()``
``bacnet.discover()``                ``await bacnet._discover()`` to wait for the result
``bacnet.devices``                   ``await bacnet.devices`` (prints a table, needs rich)
``bacnet.read('...')``               ``await bacnet.read('...')``
``bacnet.readMultiple('...')``       ``await bacnet.readMultiple('...')``
``bacnet.write('...')``              ``bacnet.write('...')`` runs in the background; ``await bacnet._write('...')`` to wait for the result
``bacnet.writeMultiple(...)``        not available: one ``_write`` per property
``BAC0.device('2:5', 5, bacnet)``    ``await BAC0.device('2:5', 5, bacnet)``
``dev['point'].value``               ``await dev['point'].value``
``dev['point'].write(...)``          ``await dev['point'].write(...)``
``dev['point'].sim(...)``            ``await dev['point'].sim(...)``
``dev.save()``                       ``await dev.save()`` (``filename=`` to choose the name)
``bacnet.read_weeklySchedule(...)``  ``await bacnet.read_weeklySchedule(...)``
==================================== ======================================================================================================

Assignments (``dev['point'] = value``) still work. They now run in the background.

Removed features
----------------
- "Complete" mode and the Bokeh web interface: use InfluxDB and Grafana for live trends
  (see :doc:`database`).
- WritePropertyMultiple.

Proprietary objects
-------------------
Vendor extensions are now Python classes registered with BACpypes3. Import the vendor module
(ex. ``BAC0.core.proprietary_objects.jci_5``) instead of creating proprietary objects at run
time. See :doc:`proprietary_objects`.

Configuration
-------------
Connection parameters can now come from a ``.env`` file, and the BAC0 device object is built
from a ``device.json`` file (see :doc:`connect`). Device backups are written to
``~/.BAC0/devices_backup`` instead of the current folder; old backups in the current folder
are still found when loading (see :doc:`savedevice`).

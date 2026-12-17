How to start BAC0
===================================================
Intro
----------------------------------------

BAC0 is a library that allows you to interact with BACnet devices. It relies on bacpypes3 and uses asyncio to provide fast and efficient communication with BACnet devices.

To start using BAC0, you will need to import the library and create a BAC0 object. This object will be the main object that will allow you to interact with the BACnet network.

More than one BAC0 object can be created, but each one needs its own IP address / UDP port
combination (see :ref:`multiple-instances`).

Typically, we'll call this object 'bacnet' to illustrate that it represents the access point to the BACnet network. But you can call it whatever you want.

This object will be used to interact with the BACnet network. It will be used to discover devices, read and write properties, trend points, etc.

This object is also a BACnet device itself, and can serve BACnet objects to the network (see :doc:`local_objects`).

To create a BAC0 object, use ``BAC0.start()``. You can either:

- use it as an async context manager (recommended), which waits until BAC0 is ready and disconnects automatically
- or assign it directly to a variable and manage cleanup yourself

.. note ::
    Legacy BAC0 had two flavors: lite and complete. This is no longer the case. The web interface
    (Bokeh) has been removed; use external tools (e.g., Grafana with InfluxDB) for live trending.

When creating the connection to the network, BAC0 needs to know the IP network of the interface it will use. It also needs the subnet mask (BACnet often uses broadcast messages). If you don't provide one, BAC0 will try to detect an interface for you.

.. note::
    Pythonista (iOS) is not supported.

How to run async code
----------------------------------------

To run async code interactively (so you can explore the library or your BACnet network), there are a few options. Running standalone scripts is slightly different and covered below.

- Use the asyncio REPL: run ``python -m asyncio`` and then await coroutines directly.
- Use a Jupyter Notebook: most modern IPython kernels support top-level await.

In a script, put your code in an ``async def main()`` function and run it with
``asyncio.run(main())``.

Define a bacnet application
----------------------------------------

Example (async context manager)::

    import asyncio
    import BAC0

    async def main():
        # auto-detect interface
        async with BAC0.start() as bacnet:
            # or specify IP/mask: async with BAC0.start(ip='192.168.1.10/24') as bacnet:
            # do work, e.g. discovery
            await bacnet._discover()

    asyncio.run(main())

Example (direct assignment)::

    import asyncio
    import BAC0

    async def main():
        # create and start immediately
        bacnet = BAC0.start()  # aliases: BAC0.connect(), BAC0.lite()

        try:
            await bacnet._discover()
        finally:
            # when not using a context manager, disconnect explicitly
            await bacnet.disconnect()

    asyncio.run(main())

``BAC0.start()`` must be called while an asyncio event loop is running (inside a
coroutine, the asyncio REPL or a notebook).

.. note::
    The context manager waits until the instance is fully initialized (plus one second)
    before entering. If you don't use a context manager, the BACnet stack is started when
    ``BAC0.start()`` returns, but BAC0 announces itself (I-Am) in a background task. If
    needed, prefer the context manager or wait briefly before the first network calls.

Dependencies and nice-to-have features
--------------------------------------------
BAC0 relies on bacpypes3 for BACnet/IP. BAC0 wraps and simplifies common tasks.

Optional packages that improve the experience (see :ref:`installing-bac0`):

- rich: prettier console output, needed for the ``await bacnet.devices`` table
- pandas: point histories as pandas Series and SQLite backups of devices
- influxdb-client / influxdb3-python: send point values to InfluxDB (see :ref:`database`)

Asynchronous programming
**************************
BAC0 is based on bacpypes3 which relies on asyncio. Calls that read from the network are
async and must be awaited. Some functions (like ``bacnet.discover()`` or ``bacnet.write()``) are fire-and-forget
helpers that schedule the work in the background. See
:ref:`awaitable-or-not` for the complete list and how to wait for completion.

start, connect and lite
************************************
This version of BAC0 presents a single way to create a BAC0 instance: ``BAC0.start()``.
For compatibility, ``BAC0.connect()`` and ``BAC0.lite()`` are the same function.


Start
.............

When you start BAC0, you get a BAC0 object that can discover devices, read and write properties, trend points, etc. Using the correct subnet is important because BACnet relies on broadcasts. If omitted, BAC0 will try to auto-detect.

If you need to reach a network on a different subnet, you can register as a foreign device with a BBMD (BACnet Broadcast Management Device) or provide router info (see :doc:`discovery`).

Basic start::

    async with BAC0.start(ip='192.168.1.10/24') as bacnet:
        ...

The ``ip`` argument accepts ``'address'``, ``'address/mask'`` or ``'address/mask:port'``.
When no mask is given, ``/24`` is used. When no port is given, ``47808`` is used.

Arguments of start()
....................

================== ================================================================================
Argument           Meaning
================== ================================================================================
``ip``             IP address of the interface, with optional mask and port (see above).
                   Auto-detected when omitted.
``port``           UDP port (default 47808).
``mask``           Subnet mask length (default 24).
``bbmdAddress``    BBMD to register to as a foreign device, ex. ``'192.168.1.2:47808'``.
``bbmdTTL``        Foreign device registration lifetime in seconds (default 0).
``bdtable``        List of BDT entries; BAC0 then runs as a BBMD.
``deviceId``       Device instance of BAC0. Default: a random number between 3056177 and 3057177.
``localObjName``   Object name of BAC0's device object (default ``'BAC0'``).
``modelName``      Model name of BAC0's device object (default ``'BAC0 Scripting Tool'``).
``vendorId``       Vendor identifier of BAC0's device object (default 842).
``json_file``      Path to the device.json file to use (see :ref:`device-json`).
``timezone``       Timezone used by BAC0's time handler (default ``'America/Montreal'``).
``ping``           Ping registered devices periodically (default True).
``ping_delay``     Seconds between pings (default 300).
``db_params``      InfluxDB parameters (see :ref:`database`).
================== ================================================================================

Device ID
.........

You can set the device instance of your BAC0 instance with ``deviceId``::

    async with BAC0.start(ip='192.168.1.10/24', deviceId=1234) as bacnet:
        ...

.. _env-file:

Configuration with a .env file
******************************

Instead of hard-coding connection parameters in your scripts, you can store them in a
``.env`` file. This makes it easy to run the same script on different sites or computers:
only the ``.env`` file changes.

How it works:

- BAC0 loads the ``.env`` file found in the folder your app is started from (the current
  working directory) **when BAC0 is imported**. This requires ``python-dotenv``, which is
  installed with BAC0.
- Variables already defined in the system environment are not overwritten by the ``.env`` file,
  so you can also set them in your shell, a service definition, a Docker container, etc.
- Any argument you don't pass to ``start()`` is read from the environment.
  **An argument passed to start() always wins.**

Available variables:

====================== ======================= ===================================================
Variable               start() argument        Example / notes
====================== ======================= ===================================================
``BAC0_IP``            ``ip``                  ``192.168.1.10/24`` or ``192.168.1.10/24:47809``
``BAC0_PORT``          ``port``                ``47808``
``BAC0_MASK``          ``mask``                ``24``
``BAC0_BBMD_ADDRESS``  ``bbmdAddress``         ``192.168.1.2:47808`` (register as foreign device)
``BAC0_BBMD_TTL``      ``bbmdTTL``             ``900`` (seconds)
``BAC0_BDTABLE``       ``bdtable``             ``192.168.1.2/24,10.0.0.1/24`` (comma-separated)
``BAC0_DEVICEID``      ``deviceId``            ``3056``
``BAC0_OBJECTNAME``    ``localObjName``        ``BAC0``
``BAC0_BACKUP_FOLDER`` (device backups)        Where ``device.save()`` writes its .db/.bin files.
                                               Default: ``~/.BAC0/devices_backup``
``BAC0_RICH_REPL``     (console)               ``false`` to keep the standard Python REPL when
                                               rich is installed. Default: ``true``
                                               (see :ref:`rich-repl`)
====================== ======================= ===================================================

Example ``.env`` for a foreign device registration::

    BAC0_IP=10.8.0.2/24
    BAC0_BBMD_ADDRESS=192.168.1.2:47808
    BAC0_BBMD_TTL=900
    BAC0_DEVICEID=3056
    BAC0_OBJECTNAME=BAC0-Site-A
    BAC0_BACKUP_FOLDER=D:/BAC0/site_a

Then simply::

    async with BAC0.start() as bacnet:
        ...

The values taken from the environment are written to the log when BAC0 starts
(``Using from environment : ...``). An invalid value (ex. ``BAC0_PORT=abc``) stops the start
with an error naming the variable. Empty values are ignored.

The same ``.env`` file can also hold the InfluxDB connection variables (see :ref:`database`).
A commented template of all the variables is available in the ``.env~`` file at the
root of the repository: copy it to ``.env`` and uncomment what you need.

.. note::
    Keep ``.env`` out of version control (it is in BAC0's ``.gitignore``): it often
    holds site-specific information and secrets (ex. InfluxDB tokens).

.. _device-json:

The device.json file
********************

When BAC0 starts, it builds its local BACnet device (the device BAC0 presents on the
network) from a JSON definition used by bacpypes3:

1. ``json_file`` argument of ``start()``, if given (``BAC0.start(json_file='my_device.json')``)
2. otherwise ``~/.BAC0/device.json``, if it exists
3. otherwise the default file bundled with BAC0 (``BAC0/core/app/device.json``)

The log tells you which one is used (``Using JSON Stored in user folder ~/.BAC0`` or
``Using default JSON configuration file``).

This file matters because it defines everything that is **not** a connection parameter,
and these properties directly affect how BAC0 communicates:

- ``apdu-timeout`` and ``number-of-apdu-retries``: how long BAC0 waits for an answer and how
  many times it retries. Slow devices (ex. behind a BACnet/MSTP router) may need a longer timeout.
- ``apdu-segment-timeout``, ``max-apdu-length-accepted``, ``max-segments-accepted``,
  ``segmentation-supported``: how large responses (ex. a big ``objectList`` or a
  read property multiple) are transferred.
- ``protocol-services-supported``, ``firmware-revision``, ``application-software-version``,
  etc.: what other devices see when they read BAC0's device object.

To customize them, copy the bundled ``device.json`` to ``~/.BAC0/device.json`` and edit it.
Every BAC0 app started by this user on this computer will use it.

Some values in ``device.json`` are **always replaced** at start, so editing them there has
no effect:

- device object: ``object-name``, ``object-identifier``, ``object-list``,
  ``vendor-identifier``, ``vendor-name`` (always ``Servisys inc.``) and ``model-name``
- network port object: IP address, subnet mask, UDP port, network number,
  BACnet/IP mode and BBMD / foreign device settings

Those come from the ``start()`` arguments, the ``.env`` file or BAC0 defaults.

The ``"BACpypes"`` section of the file (debug, ``cov_lifetime``, ``route_aware``...) and the
``BACPYPES_*`` environment variables are read only by bacpypes3's own command line tools,
not by BAC0.

Order of precedence
...................

For connection parameters (IP, port, mask, device id, object name, BBMD, BDT):

1. argument passed to ``start()``
2. ``BAC0_*`` environment variable / ``.env`` file
3. BAC0 default (auto-detected interface, port 47808, random device id, object name ``BAC0``)

For all other device properties: ``device.json`` (see above).

Ping devices (monitoring feature)
**********************************
BAC0 regularly pings the devices that have been registered (every device created with
``BAC0.device()``). The ping reads the device's ``objectName``. After more than 3 failed
pings, BAC0 disconnects the device (it stays registered) and keeps checking it; when it
answers again, BAC0 reconnects it and restarts polling. The feature can be disabled, or its
period changed (default 300 seconds), when starting BAC0 ::

    bacnet = BAC0.start(ping=False)
    bacnet = BAC0.start(ping_delay=60)

By default, the feature is activated.

When reconnecting after a disconnect, a complete rebuild of the device is done.
This way, if the device have changed (a download have been done and point list changed)
new points will be available. Old one will not.

.. note::
    When BAC0 disconnects a device, it saves the device to SQLite (requires pandas,
    see :doc:`savedevice`).

Stopping BAC0
*************
Leaving the ``async with`` block disconnects BAC0. Without the context manager, use ::

    await bacnet.disconnect()

Disconnecting also disconnects (and saves) every registered device.

See also: network discovery and routing in :doc:`discovery`, creating devices and
interacting with points in :ref:`devices-and-points`.

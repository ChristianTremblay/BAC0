.. _getting-started:

Getting started
===============

.. _installing-bac0:

Installing BAC0
---------------
BAC0 needs Python 3.10 or newer. Install it from Pypi_ in a terminal ::

    pip install BAC0

This installs BAC0 and its required dependencies (BACpypes3_, python-dotenv, pytz,
aiosqlite, colorama).

Optional features need more packages. They can be installed one by one, or all at once
with the ``extras`` group ::

    pip install "BAC0[extras]"

=================== ===============================================================
Package             Used for
=================== ===============================================================
pandas_             point histories as pandas Series, ``device.save()`` (SQLite
                    backups), TrendLog histories as Series
rich                pretty console output and the ``await bacnet.devices`` table
influxdb-client     sending point values to InfluxDB v2 (see :ref:`database`)
influxdb3-python    sending point values to InfluxDB v3 (not part of ``extras``)
textual, plotext    the terminal dashboard, ``BAC0.dashboard()`` (``BAC0[tui]``, not
                    part of ``extras``, see :doc:`dashboard`)
=================== ===============================================================

.. note::
    The ``extras`` group also installs development tools (pytest-asyncio, coverage,
    types-pytz) used by BAC0's own test suite.

If you are new to Python, any recent CPython from python.org works. Using a virtual
environment (``python -m venv .venv``) keeps BAC0 and its dependencies separate from
other projects.

.. _check-that-bac0-works:

Check that BAC0 works
---------------------
Start the asyncio REPL (it lets you use ``await`` directly) ::

    python -m asyncio

Then type ::

    >>> import BAC0
    >>> BAC0.version
    '2026.xx.xx'
    >>> async with BAC0.start() as bacnet:
    ...     await bacnet._discover()
    ...     print(bacnet.discoveredDevices)

When BAC0 starts, the log shows the BAC0 and BACpypes3 versions, the IP address and the
device instance used. See :ref:`quickstart` for a complete first script.

.. _where-to-download-the-source-code:

Where to download the source code
---------------------------------
https://github.com/ChristianTremblay/BAC0/

There you'll be able to open issues if you find bugs.

.. _dependencies:

Dependencies
------------
* BAC0 is based on BACpypes3_ for BACnet/IP communication.
* python-dotenv loads a ``.env`` file when BAC0 is imported (see :ref:`env-file`).

.. _bacpypes3 : https://github.com/JoelBender/BACpypes3

.. _pandas : https://pandas.pydata.org/

.. _Pypi : https://pypi.org/project/BAC0/

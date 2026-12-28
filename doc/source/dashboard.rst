.. _dashboard:

Terminal dashboard
==================

``BAC0.dashboard()`` turns the terminal into a dashboard: boxes that fill and refresh
while BAC0 keeps working (polling, COV, tasks), and a Python command line at the bottom
to keep working with your devices.

.. image:: images/dashboard.png
   :alt: BAC0 dashboard with devices, points, tasks, history plot, log and results boxes

Install
-------
The dashboard needs two optional packages, `textual <https://textual.textualize.io/>`_
and `plotext <https://github.com/piccolomo/plotext>`_ ::

    pip install "BAC0[tui]"

Without them, ``BAC0.dashboard()`` raises an ``ImportError`` that tells you what to install.
Plots use braille characters: use a UTF-8 terminal (Windows Terminal, VS Code, most Linux
and macOS terminals).

Start it
--------
The quickest way: start BAC0 and open the dashboard in one command ::

    python -m BAC0                          # connection from BAC0_* variables / .env
    python -m BAC0 --ip 192.168.1.10/24     # options win over the environment
    bac0 --ip 192.168.1.10/24               # same thing, installed with BAC0

There is no need for ``python -m asyncio``: the dashboard command line accepts ``await``
(``dev = await BAC0.device('2:5', 5005, bacnet, poll=10)``). Ctrl+Q (or ``quit()``) leaves
the dashboard, disconnects BAC0 and ends the program.

Options (all optional, same meaning as the ``start()`` arguments and the variables of
:ref:`the .env file <env-file>`):

==========================  ===============================  ======================
Option                      Example                          Variable
==========================  ===============================  ======================
``--ip``                    ``192.168.1.10/24``              ``BAC0_IP``
``--port``                  ``47809``                        ``BAC0_PORT``
``--mask``                  ``24``                           ``BAC0_MASK``
``--bbmd-address``          ``192.168.1.2:47808``            ``BAC0_BBMD_ADDRESS``
``--bbmd-ttl``              ``900``                          ``BAC0_BBMD_TTL``
``--bdtable``               ``192.168.1.2/24,10.0.0.1/24``   ``BAC0_BDTABLE``
``--device-id``             ``3056``                         ``BAC0_DEVICEID``
``--name``                  ``BAC0-Site-A``                  ``BAC0_OBJECTNAME``
``--refresh``               ``2`` (seconds, default 1)
``--version``               print the BAC0 version
==========================  ===============================  ======================

From a script or the REPL
.........................
The dashboard runs in the same asyncio loop as BAC0. Await it; it returns when you leave
it (Ctrl+Q or ``quit()``) and the terminal is yours again ::

    import BAC0

    async with BAC0.start(ip='192.168.1.10/24') as bacnet:
        dev = await BAC0.device('2:5', 5005, bacnet, poll=10)
        await BAC0.dashboard(bacnet, globals())

From the asyncio REPL (``python -m asyncio``) ::

    >>> bacnet = BAC0.start()
    >>> await BAC0.dashboard(bacnet, globals())

The second argument is the namespace of the command line. With ``globals()``, your
variables (``dev``...) are available there, and what you create in the dashboard is
still there after you leave it. Without it, the command line knows ``bacnet``, ``BAC0``
and ``asyncio``.

``refresh=1.0`` sets the seconds between box refreshes.

Boxes
-----
The top line shows BAC0 and its version, this BAC0 device (name, instance, address), an
activity bar and the time. The bar moves while something runs: a command, or a BAC0
operation like a discovery, with the current step (``Discovery: Who-Is on network 2``).
It shows ``ready`` when nothing runs.

==========  =================================================================================
Box         Content
==========  =================================================================================
Devices     Discovered devices (``bacnet.discoveredDevices``) and registered devices
            (``BAC0.device(...)``) with their state, sorted by device instance. Select a
            registered device (Enter or click) to show its points.
Points      Points of the selected device with their last value, units / state, flags and
            description (the table of :ref:`display-points`).
Tasks       BAC0 tasks: polling, ping, cleanup... with their period, number of runs and
            last duration.
History     Plot of the histories of the points given to ``plot()``. Binary and multistate
            points are drawn with their state number.
BAC0 log    BAC0 log messages (INFO and above), and warnings from other libraries
            (bacpypes3). They don't go to the terminal while the dashboard runs.
Results     Results of the commands, and what BAC0 prints (ex. ``await bacnet.devices``).
            Rich objects show as tables (``dev.points``).
==========  =================================================================================

The boxes only show what BAC0 already knows (last values, histories): refreshing them
sends nothing on the network. Values change when BAC0 polls or receives COV
notifications.

Command line
------------
Type Python, with ``await`` ::

    dev2 = await BAC0.device('2:6', 5006, bacnet, poll=10)
    await bacnet._discover()        # the Devices box fills when discovery ends
    await dev['ZN-SP'].write(22)
    dev['ZN-T'].lastValue

Commands run in the background: a long command (ex. a discovery) doesn't stop the boxes
from refreshing, and you can type the next command.

Helpers:

=====================  =========================================================
``show(dev)``          show the points of a device in the Points box
``plot(dev['ZN-T'])``  add one or more points to the History box
``unplot(point)``      remove points from the History box (all without argument)
``clear()``            clear the Results box (also Ctrl+L)
``help()``             show the help in the Results box
``quit()``             leave the dashboard (also Ctrl+Q)
=====================  =========================================================

Up and Down recall the previous commands.

.. note::
    The command line runs one line at a time (no ``for`` blocks over several lines). For
    longer code, write a function in your script and call it from the dashboard.

The same tables and plots outside the dashboard
-----------------------------------------------
The boxes use the same rich renderables as the console, so they also work with
``rich.print`` in a script, or in the REPL ::

    from rich import print
    from BAC0.core.utils import display

    print(display.tasks_table(bacnet.tasks))
    print(display.history_plot([dev['ZN-T'], dev['ZN-SP']], width=100, height=20))

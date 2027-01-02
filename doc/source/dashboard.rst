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
``--no-discover``           no discovery when it opens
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

``refresh=1.0`` sets the seconds between box refreshes, and ``discover=False`` opens the
dashboard without a discovery.

Discovery when it opens
.......................
The dashboard looks for the devices of the network when it opens, like ``bacnet.discover()``
does: it finds the known networks, then sends a Who-Is on each one (or a local broadcast when
there is none). It takes a few seconds, and you can type commands in the meantime:

- the title of the Devices box shows ``searching...``, and the activity bar shows each step
- the Results box tells when it starts, then how many devices were found. The Devices box
  fills when the discovery ends.

There is no discovery when BAC0 already discovered devices, ex. when you open the dashboard a
second time. Use ``bacnet.discover()`` to search again.

To send nothing on the network when the dashboard opens, start it with
``python -m BAC0 --no-discover``, or ``await BAC0.dashboard(bacnet, globals(), discover=False)``.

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
            (``BAC0.device(...)``) with their state, sorted by device instance. Click a
            registered device (or Enter) to show its points. Right-click a discovered
            device (or press ``c``) to connect to it: see :ref:`dashboard-connect`.
Points      Points of the selected device with their last value, units / state, flags and
            description (the table of :ref:`display-points`). Click a point (or Enter) to
            show its history and its properties: see :ref:`dashboard-point`. Right-click it
            (or press ``w``) to write to it: see :ref:`dashboard-write`. The trendLogs of
            the device are at the end of the list: see :ref:`dashboard-trendlog`.
Tasks       BAC0 tasks: polling, ping, cleanup... with their period, number of runs and
            last duration.
History     Plot of the history of the point selected in the Points box, or of the points
            given to ``plot()``. Binary and multistate
            points are drawn with their state number.
BAC0 log    BAC0 log messages (INFO and above), and warnings from other libraries
            (bacpypes3). They don't go to the terminal while the dashboard runs.
Results     Results of the commands, the properties of the selected point, and what BAC0 prints (ex. ``await bacnet.devices``).
            Rich objects show as tables (``dev.points``).
==========  =================================================================================

The boxes only show what BAC0 already knows (last values, histories): refreshing them
sends nothing on the network. Values change when BAC0 polls or receives COV
notifications.

.. _dashboard-connect:

Connect to a discovered device
..............................
Right-click a device that is only ``discovered`` in the Devices box, or move to it with the
arrows and press ``c``. A window asks for the name of the variable, ``dev_`` and the device
instance by default (ex. ``dev_5005``), and shows the command it will run ::

    dev_5005 = await BAC0.device('2:5', 5005, bacnet)

Once connected, the Points box shows the points of the device, and ``dev_5005`` is available in
the command line. The device is polled every 10 seconds, the default of ``BAC0.device()``. For
another delay, use ``dev_5005.poll(delay=30)``, or type the command yourself with its options
(the Up arrow brings it back).

The name must not be used by another variable. If the device doesn't answer, Results says so
and you can try again.

.. _dashboard-point:

Select a point
..............
Click a point in the Points box (or move to it with the arrows and press Enter):

- the History box shows the history of this point, in place of what was plotted. Use
  ``plot()`` to add other points to compare.
- the Results box shows all its BACnet properties. They are read on the network each time you
  select the point, with one ReadPropertyMultiple request.

The history is the one BAC0 keeps in memory: one value each time the point is read. Without
polling, there is not much to plot.

When the properties can't be read (offline device, no answer, device that doesn't support
ReadPropertyMultiple), Results tells why and shows the last ones read, if any.

.. _dashboard-trendlog:

Select a trendLog
.................
The trendLogs of the device are listed after its points, with their number of records. Click one
(or press Enter) to read its records and plot them in the History box. The Results box shows the
logged object, the interval and the dates of the first and last records.

The records are read 10 at a time: a large log takes a while, and the activity bar shows the
progress. Click the trendLog again to read only the records added since.

``plot(dev['TL-ZN-T'])`` does the same and keeps what is already plotted, ex. to compare a
trendLog with a point. The times of a trendLog are those of the device clock.

.. _dashboard-write:

Write to a point
................
Right-click a point in the Points box, or move to it with the arrows and press ``w`` (some
terminals keep the right-click for themselves). A window opens: type the value, or choose the
state of a binary or multistate point, then **Write**. **Auto** releases the point, and Escape
cancels.

What is sent depends on the kind of point, like ``dev['point'] = value``:

===========================  ====================================  ================================
Point                        Write                                 Auto
===========================  ====================================  ================================
Output (AO, BO, MO)          override at priority 8                ``null`` at priority 8
Value (AV, BV, MV...)        write at priority 16                  ``null`` at priority 16
Input (AI, BI, MI)           simulate: **outOfService** True,      **outOfService** False
                             then write the value
===========================  ====================================  ================================

The Results box then shows the value read after the write, or why the device refused it. When
the value is accepted but doesn't change, a higher priority is probably in control: click the
point to see its priority array.

A text can't contain spaces, and dates can't be written.

Command line
------------
Type Python, with ``await`` ::

    dev2 = await BAC0.device('2:6', 5006, bacnet, poll=10)
    await bacnet._discover()        # the Devices box fills when discovery ends
    await dev['ZN-SP'].write(22)
    dev['ZN-T'].lastValue

Commands run in the background: a long command (ex. a discovery) doesn't stop the boxes
from refreshing, and you can type the next command.

Interactive help
................
There is no need to remember the commands: press F1, or type ``?`` then Enter, to open the
help. It lists the usual commands by topic (find devices, read points, override, COV,
histories, schedules...).

- Type to search: ``write``, ``override``, ``history``... ``?write`` in the command line
  opens the help with this search.
- Up and Down choose a command. Its options show under the list.
- Enter (or a click) puts the command in the command line, in place of what was there. It is
  not executed: change the address, the point name or the value, then press Enter.
- Escape closes the help and keeps the line you were typing.

``dev`` in the commands is your device (``dev = await BAC0.device(...)``), and ``'ZN-T'`` one
of its points.

``help(bacnet.read)`` shows the arguments and the description of any function in the Results
box.

.. note::
    In the VS Code terminal, F1 opens the command palette of VS Code. Use ``?`` or
    ``help()``.

Helpers:

=====================  =========================================================
``show(dev)``          show the points of a device in the Points box
``plot(dev['ZN-T'])``  add one or more points to the History box
``unplot(point)``      remove points from the History box (all without argument)
``clear()``            clear the Results box (also Ctrl+L)
``help()``             open the interactive help (also F1 or ``?``)
``quit()``             leave the dashboard (also Ctrl+Q)
=====================  =========================================================

Up and Down recall the previous commands.

Recurring tasks
...............
A recurring task runs one of your functions every N seconds, while the dashboard (and BAC0)
does the rest. ``?task`` shows these steps in the help. One line at a time::

    async def my_task(): await dev['ZN-SP'].write(await dev['OAT'].value + 2)
    await my_task()                                # try it once
    from BAC0.tasks.RecurringTask import RecurringTask
    task = RecurringTask(my_task, delay=60, name='my_task')
    task.start()                                   # first run now, see the Tasks box
    task.stop()

- Use ``async def``, with ``await`` for each read or write. A plain function (``def``) runs in
  a thread, where it can't talk to devices. With a ``lambda``, the read or write is never done.
- ``delay`` is the number of seconds between the end of a run and the next one. Less than 5
  gives 5, unless you add ``minimum_delay`` (ex. ``delay=1, minimum_delay=1``).
- An error in the function is written to the log, and the task goes on.
- Give a different ``name`` to each task: starting a task stops the running recurring task
  that has the same name, with a warning in the log. So after a change in your function, type
  the ``task = ...`` and ``task.start()`` lines again to use the new one. Tasks without a name
  are never replaced; ``replace=False`` lets tasks with the same name run together.
- To give an argument to the function, use a tuple:
  ``RecurringTask((my_task, dev), delay=60, name='my_task')``.

A longer function is easier to write in a file, ex. ``mytasks.py``, in the current folder if
you start with ``python -m BAC0`` (the ``bac0`` command doesn't look there), or next to your
script. It receives the device as argument ::

    async def my_task(dev):
        outside = await dev['OAT'].value
        setpoint = 20 if outside > 15 else 22
        await dev['ZN-SP'].write(setpoint)

Then in the command line ::

    from mytasks import my_task
    task = RecurringTask((my_task, dev), delay=300, name='my_task')
    task.start()

``RecurringTask`` works the same way in a script, without the dashboard. All the tasks stop
when BAC0 disconnects.

Tab completion
..............
Tab completes the word at the cursor:

- variables and functions: ``bac`` then Tab
- attributes and functions of an object: ``dev['ZN-T'].last`` then Tab
- points and trendLogs of a device, and keys of a dict: ``dev['ZN`` then Tab

Upper or lower case doesn't matter, and a part of the name is enough when no name starts
with it: ``dev['fan`` finds ``Supply Fan``.

When several names match, Tab types what they have in common and lists them above the command
line. Tab again gives the next name, Shift+Tab the previous one. Keep typing to choose
another one, or press Escape to close the list. On an empty line, Tab moves to the next box.

Completion reads nothing on the network and doesn't run what you type. This is why it stops
after a property or a function call (``dev.points[0].``): BAC0 doesn't know the result yet.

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

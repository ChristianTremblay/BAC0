Logging and debugging
=======================
All interactions with the user in the console are made using logging and handlers. Depending on
the user desire, the level can be adjusted to limit or extend the verbosity of the app.

It is not recommended to set the stdout to DEBUG level as it may fill the shell with messages
and make it very hard to enter commands. Typically, 'debug' is sent to the file (see below).

By default:

- stdout: INFO
- log file: WARNING (the goal is to not fill the file if it is not explicitly wanted)
- stderr: CRITICAL (not used)

When the ``rich`` package is installed, console messages are formatted by rich.

Level
--------

You can change the logging level using ::

    import BAC0
    BAC0.log_level('info')

======================== ==========================================================================================================
Call                     Effect
======================== ==========================================================================================================
``log_level('debug')``   file: DEBUG, stdout: INFO
``log_level('silence')`` file, stdout and stderr: CRITICAL
``log_level('default')`` file: WARNING, stdout: INFO, stderr: CRITICAL
``log_level('info')``    file and stdout: INFO (same for ``'warning'``, ``'error'``, ``'critical'``, or a ``logging`` level number)
======================== ==========================================================================================================

Each handler can also be set separately (strings or ``logging`` levels) ::

    import logging
    BAC0.log_level(log_file='debug', stdout='info', stderr='critical')
    BAC0.log_level(log_file=logging.DEBUG, stdout=logging.WARNING)

    # Level of the BAC0 loggers themselves (not only the handlers)
    BAC0.log_level(logger='warning')

    # BAC0 loggers don't propagate to the root logger by default.
    # Enable propagation (ex. to collect BAC0 logs with your own handlers)
    BAC0.log_level(propagate=True)

Each change is confirmed by a warning message in the log. Add ``log_this=False`` to hide it.

File
--------
The log file is ``~/.BAC0/BAC0.log`` (in your user folder). It rotates at 5 MB and keeps
3 old files (``BAC0.log.1`` to ``BAC0.log.3``).
It will contain warnings by default until you change the level.

Each line has the format ``date time - LEVEL | logger | module:line | message`` ::

    2026-03-12 09:14:02,118 - INFO    | BAC0_Root.BAC0.scripts.Lite.Lite | Lite:130 | Starting Asynchronous BAC0 version 2026.xx.xx (Lite)
    2026-03-12 09:14:02,190 - INFO    | BAC0_Root.BAC0.scripts.Lite.Lite | Lite:217 | Device instance (id) : 3056544
    2026-03-12 09:14:10,402 - INFO    | BAC0_Root.BAC0.core.devices.Device.Device | Device:197 | Changing 5004 state to RPMDeviceConnected
    2026-03-12 09:14:12,871 - INFO    | BAC0_Root.BAC0.core.devices.Device.Device | Device:545 | Device 5004:[Controller] found... building points list

The logger is named after the class that wrote the message; ``module:line`` is where it
was written.

Console
--------
When `rich <https://github.com/Textualize/rich>`_ is installed, the console uses it: time,
colored level, message, and the ``file:line`` that wrote it on the right. Without rich, the
console uses the same format as the file.

.. _rich-repl:

Rich in the REPL
----------------
When rich is installed, importing BAC0 also installs rich's pretty printer in the Python
REPL (``rich.pretty.install()``): results are colored, and controllers and their points
show as a panel and a table (see :ref:`display-points`). It changes how *every* result is
displayed in that session, not only BAC0 objects.

To keep the standard REPL, set ``BAC0_RICH_REPL=false`` (also ``0``, ``no`` or ``off``) in
the environment or in your ``.env`` file. The default is ``true``. Logs keep using rich
either way.

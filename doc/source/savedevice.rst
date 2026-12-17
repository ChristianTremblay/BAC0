Saving your data
================
When doing tests, it can be useful to go back in time and see what
happened before. BAC0 allows you to save your progress (historical data) to a file
that you'll be able to re-open later.

Saving requires pandas (see :ref:`installing-bac0`). Use ::

    await controller.save()

and voila! Two files are created. One (an SQLite file, ``.db``) contains all the histories, and
one binary file (``.bin``) contains all the details and properties of the device and its
points so the device can be rebuilt when needed.

By default, the file name is ``Device_<device instance>`` (ex. ``Device_5504``). But you can
specify a name ::

    await controller.save(filename='new_name')

Saving again to the same file appends only the new records. Options:

- ``resampling``: pandas resampling applied to the histories before saving (default: the
  ``save_resampling`` argument of ``BAC0.device``, ``'1s'``)
- ``clear_history_on_save=True`` (argument of ``BAC0.device``): empty the histories after each save

A device is also saved when it is disconnected (``await controller._disconnect()``), when
BAC0 disconnects it after failed pings, and when BAC0 itself is stopped.

Where are the files saved?
--------------------------
By default, backups are written to ``~/.BAC0/devices_backup`` (the folder is created
if needed) instead of the folder where your script runs. You can change this:

* per device, with the ``backup_folder`` argument ::

    controller = await BAC0.device('2:5', 5, bacnet, backup_folder='D:/backups')

* globally, with the ``BAC0_BACKUP_FOLDER`` environment variable (a ``.env`` file works too).

A name that contains a folder (ex. ``await controller.save('./my_backup')``) is used as is.
A ``.db`` or ``.bin`` extension in the name is ignored.
When loading a backup by name, BAC0 looks in the backup folder first, then in the
current folder (where older versions of BAC0 wrote their files).

Database mode (offline device)
------------------------------
A device created from a backup doesn't use the network. Its points, their properties
and their histories come from the files.

Load a backup without network ::

    dev = BAC0.load('Device_5504')
    await dev.connect()

Switch a connected device to its backup (polling stops) ::

    await controller.connect(db='Device_5504')

A device disconnected by ``_disconnect()`` or by the ping feature also switches to database
mode when it has been saved.

Reconnect to the network ::

    await dev.connect(network=bacnet)

BAC0 reads the device name; if the device answers, the device is connected again and its
points are rebuilt.

Reading the saved histories
...........................
::

    await dev.his_from_sql(dev.properties.db_name, 'ZN-T')

returns the history of one point as a pandas Series.

In database mode, the points read their values from the backup. The histories are loaded
when the device switches to database mode, so these are not coroutines ::

    dev['ZN-T'].history      # pandas Series
    dev['ZN-T'].lastValue    # last saved value
    dev['ZN-T'].value        # same as lastValue

Writing to a point in database mode raises an exception.

Please note: this feature is experimental.

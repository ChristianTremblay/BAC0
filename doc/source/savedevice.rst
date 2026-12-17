Saving your data
================
When doing tests, it can be useful to go back in time and see what
happened before. BAC0 allows you to save your progress (historical data) to a file
that you'll be able to re-open in your device later.

Use ::

    controller.save()

and voila! Two files are created. One (an SQLite file) contains all the histories, and
one binary file containing all the details and properties of the device so the details can be 
rebuilt when needed.

By default, the 'object name' of the device is used as the filename. But you can specify a name ::

    controller.save(db='new_name')

Where are the files saved?
--------------------------
By default, backups are written to ``~/.BAC0/devices_backup`` (the folder is created
if needed) instead of the folder where your script runs. You can change this:

* per device, with the ``backup_folder`` argument ::

    controller = await BAC0.device('2:5', 5, bacnet, backup_folder='D:/backups')

* globally, with the ``BAC0_BACKUP_FOLDER`` environment variable (a ``.env`` file works too).

A name that contains a folder (ex. ``controller.save('./my_backup')``) is used as is.
When loading a backup by name, BAC0 looks in the backup folder first, then in the
current folder (where older versions of BAC0 wrote their files).

Offline mode
------------
As already explained, a device in BAC0, if not connected (or cannot be reached) will be
created as an offline device. If a database exists for this device, it will automatically 
loaded and all the points and histories will be available just as if if you were actually 
connected to the network.

You can also force a connection to use an existing database if needed. 
Provide connect function with the desired database's name.::

    controller.connect(db='db_name')

Please note: this feature is experimental.

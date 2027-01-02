.. _devices-and-points:

How to define a device and interact with points
===================================================
To interact with another controller on the BACnet network, you use the ``BAC0.device`` function. This creates a Python object representing the remote device, allowing you to read and write points, access properties, and use various helper methods.

Define a controller
----------------------------------------

Once the bacnet variable is created, you can define devices.

Example::

    import BAC0

    async with BAC0.start(ip='192.168.1.10/24') as bacnet:
        # Find the devices on the network and display them
        # (the table needs the "rich" package)
        await bacnet._discover()
        await bacnet.devices

        # Define a controller (this one is on MSTP #3, MAC addr 4, device ID 5504)
        mycontroller = await BAC0.device('3:4', 5504, bacnet)

        # Get the list of "registered" devices
        bacnet.registered_devices

.. note::
    ``BAC0.device(...)`` is asynchronous and must be awaited. It returns the device instance
    once its points are built. If the device doesn't answer, it is returned in a
    disconnected state (``repr`` ends with ``/ Disconnected``) and BAC0 logs a warning.

Arguments of BAC0.device()
**************************
``BAC0.device(address, device_id, network, **options)``

========================== ============================================================================
Option                     Meaning
========================== ============================================================================
``poll``                   Seconds between polls of all points (default 10). ``0`` disables polling.
                           Below 10, a "fast" polling task is used.
``object_list``            Custom list of objects to create as points (see below).
``history_size``           Number of records kept per point (default: unlimited).
``auto_save``              Stored in the backup, but not used: there is no automatic save in this version.
``save_resampling``        pandas resampling used when saving (default ``'1s'``).
``clear_history_on_save``  Clear point histories after a save (default False).
``backup_folder``          Where backups are written (see :doc:`savedevice`).
``from_backup``            Name of a backup; the device is then created from the backup, offline.
``reconnect_on_failure``   Retry the connection if building the points fails (default True).
``segmentation_supported`` Accepted, but see the note below.
========================== ============================================================================

Some caveats
*************

Segmentation
.............

When connecting, BAC0 reads the ``segmentationSupported`` property of the device.
If the device doesn't support segmentation, BAC0 uses ReadProperty instead of
ReadPropertyMultiple to read its points (the device state is then ``RPDeviceConnected``
instead of ``RPMDeviceConnected``). If a read multiple fails with
``segmentation-not-supported``, BAC0 also switches to ReadProperty.

.. note::
    The ``segmentation_supported`` argument of ``BAC0.device`` is stored, but the value read
    from the device replaces it when BAC0 connects.

Object List
............

By default, BAC0 will read the object list from the controller and define every
supported points found inside the device as points. This behaviour may not be optimal in
all use cases. BAC0 allows you to provide a custom object list when creating the
device.

To do so, use this syntax::

    # Define your own list
    my_obj_list = [('file', 1),
                 ('analogInput', 2),
                 ('analogInput', 3),
                 ('analogInput', 5),
                 ('analogInput', 4),
                 ('analogInput', 0),
                 ('analogInput', 1)]

    # Provide it as an argument
    fx = await BAC0.device('2:5', 5, bacnet, object_list=my_obj_list)


Look for points in controller
-----------------------------

Example::

    mycontroller.points            # list of Point objects
    list(mycontroller.points_name) # names
    len(mycontroller)              # number of points
    'ZN-T' in mycontroller         # True if a point has this name

    # Points by kind (dicts of name: units or states)
    mycontroller.analog_units
    mycontroller.temperatures
    mycontroller.percent
    mycontroller.binary_states
    mycontroller.multi_states

.. _display-points:

Display a controller and its points
-----------------------------------
With the ``rich`` package installed, a controller and its points display nicely in the
REPL, or with ``rich.print`` in a script. Only the values BAC0 already has are shown (last
value read); nothing is read on the network. ::

    from rich import print

    print(mycontroller)          # summary: state, device ID, address, polling, point counts
    print(mycontroller.points)   # table: object, name, value, units / state, flags, description
    print(mycontroller['ZN-T'])  # one line: Controller/ZN-T : 21.50 degrees-celsius

In the REPL, typing ``mycontroller`` or ``mycontroller.points`` gives the same output (see
:ref:`rich-repl`). The built-in ``print()`` keeps the plain text (``repr``).

The Flags column shows the status flags received by COV (``ALM`` in alarm, ``FLT`` fault,
``OVR`` overridden, ``OOS`` out of service), plus ``OVR`` when BAC0 saw an override and
``SIM`` for a simulated point. Status flags are only known for points with a COV
subscription.

``mycontroller.points`` is still a ``list``.

Get a point
-----------
Use bracket syntax with the point name. This returns the point object, without reading the
network ::

    point = mycontroller['point_name']

``mycontroller[('analogInput', 1)]`` finds a point by object type and instance.
A list of names returns a pandas DataFrame of their histories (last values, no network read) ::

    mycontroller[['ZN-T', 'ZN-SP']]

A trendLog name returns the TrendLog object (see :ref:`trendlog`).

Read the value of a point
-------------------------
::

    # Read on the network (a value read less than 5 seconds ago is reused)
    await mycontroller['point_name'].value

    # Last value read (by polling or a previous read), no network access
    mycontroller['point_name'].lastValue
    mycontroller['point_name'].lastTimestamp

    # Printing a point shows its last value and units
    print(mycontroller['ZN-T'])
    # Controller/ZN-T : 21.50 degreesCelsius

    # Other properties of the point
    await mycontroller['ZN-T'].read_property('description')
    await mycontroller['ZN-T']['units']           # attribute of point.properties, or a network read
    mycontroller['ZN-T'].units

For binary and multistate points, ``await point.boolValue`` and ``await point.enumValue`` give
the value as a boolean or as the state text.

Numeric, binary and multistate points can be compared directly. The comparison uses the
last value, and starts a background read if that value is too old. The next comparison
uses the new value ::

    assert mycontroller['ZN-T'] > 18
    assert mycontroller['SF-C'] == True
    assert mycontroller['OCC'] == 'Occupied'

A value is too old after:

* 1.5 times the polling delay (never less than 5 seconds) if the point or its device is
  polled, ex. 15 seconds when polling every 10 seconds. Comparisons add no traffic between
  polls, unless a poll was missed.
* 5 seconds if the point is not polled (ex. ``poll=0``).


Writing to Points
-----------------

Simple write
************
If point is a value:

    * analogValue (AV)
    * binaryValue (BV)
    * multistateValue (MV)

You can change its value with a simple assignment.  BAC0 will write the value to the object's
**presentValue** at priority 16. ::

    mycontroller['point_name'] = 23

The assignment is fire-and-forget: it schedules the write and returns immediately. Errors
are written to the log. To wait for the write, use the point functions below. ``write()``,
``ovr()``, ``auto()`` and ``sim()`` return ``None`` when the device accepts the value. When it
refuses (ex. write access denied), they don't raise an exception: they return its answer.

Accepted values: a number for analog points; ``True``/``False`` or ``'active'``/``'inactive'``
for binary points; an integer or one of the state texts for multistate points.

.. figure:: images/AV_write.png
    :width: 400px
    :align: center
    :alt: Example from Delta Controls OWS Workstation
    :figclass: align-center

    *Example from Delta Controls OWS Workstation*


.. figure:: images/niagara_AV_Rel_set_fallback.png
    :width: 400px
    :align: center
    :alt: Example from Niagara 4 station
    :figclass: align-center

    *Example from Niagara 4 station*


Write to an Output (Override)
*****************************
If the point is an output:

    * analogOutput (AO)
    * binaryOutput (BO)
    * multistateOutput (MO)

You can change its value with a simple assignment.  BAC0 will write the value to the object's
**presentValue** (a.k.a override it) at priority 8 (Manual Operator). ::

    mycontroller['outputName'] = 45


.. figure:: images/AO_write.png
    :width: 400px
    :align: center
    :alt: Example from Delta Controls OWS Workstation
    :figclass: align-center

    *Example from Delta Controls OWS Workstation*

.. figure:: images/niagara_BO_Override.png
    :width: 400px
    :align: center
    :alt: Example from Niagara 4 station
    :figclass: align-center

    *Example from Niagara 4 station*

Write to an Input (simulate)
****************************
If the point is an input:

    * analogInput (AI)
    * binaryInput (BI)
    * multistateInput (MI)

You can simulate its value with a simple assignment, decoupling the hardware input from the
application software. BAC0 sets the point's **outOfService** to True and writes the
point's **presentValue** to the value you provide. While in this state, the controller uses
the internal software value instead of the physical I/O reading. ::

    mycontroller['inputName'] = <simulated value>

    mycontroller['Temperature'] = 23.5      # simulating instead of actual reading of 18.8 C

``mycontroller.simulated_points`` iterates over the points BAC0 has simulated.

.. figure:: images/AI_override.png
    :width: 400px
    :align: center
    :alt: Example from Delta Controls OWS Workstation
    :figclass: align-center

    *Example from Delta Controls OWS Workstation*


In a Niagara station, you would need to create a new point using the "out_of_service"
property, then set this point to True. Then you would need to create
(if not already done) a point writable to the present value property and write
to it. No screenshot available.

Releasing an Input simulation or Output override
*************************************************

To return control of an Input or Output back to the controller, it needs to be released.
Releasing a point returns it automatic control.  This is done with an assignment to 'auto'. ::

    mycontroller['pointToRelease'] = 'auto'

For an output, BAC0 writes ``null`` at priority 8. For an input, BAC0 sets **outOfService**
back to False. A value object (AV, BV, MV) can't be released with ``'auto'``: write ``null``
at the priority you used instead (see below).

.. figure:: images/AI_auto.png
    :width: 400px
    :align: center
    :alt: Example from Delta Controls OWS Workstation
    :figclass: align-center

    *Example from Delta Controls OWS Workstation*

.. figure:: images/AO_auto.png
    :width: 400px
    :align: center
    :alt: Example from Delta Controls OWS Workstation
    :figclass: align-center

    *Example from Delta Controls OWS Workstation*


In a Niagara station, you would need to create a new point using the "out_of_service"
property, then set this point to False. No screenshot available.

Awaitable point functions
*************************
These functions wait for the answer of the device ::

    point = mycontroller['ZN-SP']

    await point.write(22, priority=8)          # write presentValue at a priority (default 16)
    await point.write('null', priority=8)      # release this priority
    await point.write(5, prop='covIncrement')  # write another property

    await point.ovr(45)                        # override: write at priority 8
    await point.auto()                         # write null at priority 8
    await point.release_ovr()                  # write null at priorities 1 and 8

    await point.sim(23.5)                      # outOfService True + presentValue
    await point.out_of_service()               # outOfService True only
    await point.is_out_of_service()
    await point.release('auto')                # outOfService False (the argument is required, its value is not used)

Setting a Relinquish_Default
****************************
When a point (with a priority array) is released of all override commands, it takes on the value
of its **Relinquish_Default**. [BACnet clause 12.4.12]  If you wish to set this default value,
you may with this command::

    await mycontroller['pointToChange'].default(<value>)
    await mycontroller['Output'].default(75)


.. figure:: images/AO_set_default.png
    :width: 400px
    :align: center
    :alt: Example from Delta Controls OWS Workstation
    :figclass: align-center

    *Example from Delta Controls OWS Workstation*

.. figure:: images/niagara_relinquish_default.png
    :width: 400px
    :align: center
    :alt: Example from Niagara 4 station
    :figclass: align-center

    *Example from Niagara 4 station*

Priority array and overrides
****************************
::

    await point.priority()       # the 16 priorities (list of dicts)
    await point.priority(8)      # value at priority 8, or None
    await point.is_overridden    # True if something is written at priority 1 or 8

    # Check every point of the device, in the background
    mycontroller.find_overrides()
    mycontroller.find_overrides_progress()
    mycontroller.properties.points_overridden   # result, when done

    # Find and release all overrides (priorities 1 and 8), in the background
    mycontroller.release_all_overrides()

Polling
*******
By default, every point is read every 10 seconds (``poll`` argument of ``BAC0.device``).
Each value read is added to the point history (see :doc:`histories`). ::

    mycontroller.poll(delay=30)     # change the polling delay
    mycontroller.poll('stop')       # stop polling
    mycontroller['ZN-T'].poll(delay=5)   # poll only one point
    mycontroller['ZN-T'].poll('stop')

BACnet properties
*******************
BAC0 defines its own "image" of a controller. All points inside a ``BAC0.device`` are Python
objects with which we can interact. If you want to access native BACnet objects and properties
there are functions you can use.

Read all device properties
...........................
``bacnet_properties`` is an async property: use ``await`` and no parentheses ::

    props = await device.bacnet_properties   # reads all properties of the device object
    props = await point.bacnet_properties    # cached after the first read
    await point.update_bacnet_properties()   # refresh the point cache

The result is a dict ``{property_identifier: value}``. For the device, every call reads
the network again.

Often, in this list, you will see proprietary properties added by the manufacturer. They can be
recognized by their name, an integer.

Read Property
...........................
You can read simple properties using ::

    prop = ('device', 100, 'objectName')
    await device.read_property(prop)
    # this will return the object name
    prop = ('analogInput', 1, 'priorityArray')
    await device.read_property(prop)
    # this will return the priority array of AI1

    # A string reads a property of the device object
    await device.read_property('objectName')

Write property
...........................

``write_property`` takes the same tuple as ``read_property``, the value and an optional
priority. It waits for the answer ::

    await device.write_property(('analogValue', 1, 'presentValue'), 98, priority=7)

    # 'description' writes the description of the device object
    await device.write_property('description', 'Main AHU controller')


Write description
...........................

A request string can't hold a value with spaces, so use **update_description** against a
point. It sends the request in the background (don't await it)::

    device['AI_3'].update_description('Hello, World!')

You can then read the description back, as a property::

    await device['AI_3'].read_property('description')

or going back to the device::

    await device.read_property(('analogInput', 3, 'description'))

To change the description of the device object itself, await
``device.update_description`` ::

    await device.update_description('Main AHU controller')

Disconnect a device
-------------------
::

    await mycontroller._disconnect()                       # stops polling, saves, unregisters
    await mycontroller._disconnect(save_on_disconnect=False, unregister=False)
    mycontroller.disconnect()                              # same, in the background

A device disconnected with a backup goes to "database mode" (see :doc:`savedevice`).
Reconnect it with ``await mycontroller.connect(network=bacnet)``.

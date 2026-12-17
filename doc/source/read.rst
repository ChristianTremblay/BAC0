Read from network
===================
To read from a BACnet device using the bacnet instance just created by the connection, you must
know what you are trying to read though and some technical specificities of BACnet. Let's have a
simple look at how things work in BACnet.

To read a point, you need to create a request that will send a message to the network (directly
to a controller (unicast) or at large (broadcast)) with the object and property from the object you
want to read from. The BACnet standard defines a lot of different objects. All objects provide some
properties that we can read from.

For the sake of the explanation here, we'll take one common object : an analog value.

The object type is an **analogValue**. Its properties include, among others:

==================== =========== ===================================================
Property             Required    Meaning
==================== =========== ===================================================
objectName           yes         name of the object
presentValue         yes         actual value
statusFlags          yes         in alarm, fault, overridden, out of service
eventState           yes         normal, fault, offnormal, ...
outOfService         yes         if True, presentValue is disconnected from the logic
units                yes         engineering units
description          no          free text
priorityArray        no          16 command priorities (commandable objects)
relinquishDefault    no          value used when all priorities are null
covIncrement         no          change needed to send a COV notification
==================== =========== ===================================================

Required properties are implemented by every BACnet device that has this kind of object.
Optional properties may or may not be available, depending on the choices the manufacturer
made. The complete list of properties of each object is in the BACnet standard, and in the
object classes of bacpypes3 (``bacpypes3.object``).

With BAC0, there are two primary request types we can use to read from the network

  - read
  - readMultiple

read will be used to read only one (1) property.
readMultiple will be used to read multiple properties. The number here is not defined. Many elements will
have an impact on the number of properties you can retrieve using readMultiple. Is the device an MSTP one
or a IP one. Does the device support segmentation ? Etc. Many details that could prevent you from using
readMultiple with very big requests. When building a device's points, BAC0 uses readMultiple
with chunks of 25 properties. It's up to you to decide how many properties you'll read.

So, to read from BACnet, the request will contain the address of the device from which we want to read
(example '2:5'). Then the object type (analogValue), the instance number (the object "address" or "register"...
let's pretend it's 1) and the property from the object we want to read (typically the 'presentValue').

.. note::
    Some objects are very complex to read from. For instance, schedules have a lot of
    details and the properties defining the object are themselves created from arrays of other type of data.
    A simple ``bacnet.read`` in the context of a schedule would be pretty hard to interpret. This is why BAC0
    implements special functions for complex items like that. To read schedules, have a look
    at :doc:`schedules` and the function ``bacnet.read_weeklySchedule()``.

Request format
..............
A read request is a string ::

    'address objectType instance property [arrayIndex]'

- **address**: ``'192.168.1.100'``, ``'192.168.1.100:47809'`` (IP with port), or
  ``'303:9'`` (network 303, MAC address 9, for devices behind a router)
- **objectType instance**: ``analogValue 4410``, or in a single token ``analogValue:4410``.
  bacpypes3 names are also accepted (``analog-value``). A proprietary object type can be
  given by its number (``142 1``).
- **property**: ``presentValue`` (or ``present-value``), or a number (``1032``), or
  ``@prop_1032`` for a proprietary property
- **arrayIndex** (optional): a 5th token, or ``property@idx:N``

Read examples (awaitable)
..........................
Once you know the device you need to read from, you can use ::

    await bacnet.read('address object object_instance property')

    # Read the present value property on analog value instance 4410 on network 303 device 9
    await bacnet.read('303:9 analogValue 4410 presentValue')

    # Read the present value property on analog value instance 4410 on device with IP 192.168.1.100
    await bacnet.read('192.168.1.100 analogValue 4410 presentValue')

    # Read the 3rd element of the object list
    await bacnet.read('192.168.1.100 device 100 objectList 3')
    await bacnet.read('192.168.1.100 device 100 objectList', arr_index=3)

``read`` returns the value decoded by bacpypes3 (ex. a float for a Real, a bacpypes3
enumeration for ``units``). An unknown property raises ``UnknownPropertyError``, an unknown
object raises ``UnknownObjectError``, and no answer raises ``NoResponseFromController``
(``from BAC0.core.io.IOExceptions import ...``).

.. note::
    Before the first read to a device, BAC0 makes sure bacpypes3 knows the device (vendor,
    segmentation...). If the device is not in the device info cache, BAC0 sends a Who-Is to
    its address first and retries for a few seconds.

Read multiple
..................
Using simple read is a costly way of retrieving data. If you need to read a lot of data from a controller,
and this controller supports read property multiple, you should use that feature.

The string form lists objects and, after each object, its properties ::

    await bacnet.readMultiple('address object object_instance property_1 property_2')
    await bacnet.readMultiple('303:9 analogValue 4410 objectName presentValue units')

    # All properties of an object
    await bacnet.readMultiple('303:9 analogValue 4410 all')

    # Many objects in one request: use the type:instance form for every object
    await bacnet.readMultiple('303:9 analogInput:1094 presentValue units analogValue:4410 presentValue units')

A number after a property is used as an array index (ex. ``objectList 0``).

The string form returns a list of values, in the order of the request.
Add ``show_property_name=True`` to get ``(value_as_string, property_number)`` tuples instead.

Read multiple using a dict
..........................
Requests can also be described with a dict. The result is then a dict, which is easier
to use than a list of values.

The dict must be created like this ::

    _rpm = {'address': '303:9',
            'objects': {
                'analogInput:1094': ['objectName', 'presentValue', 'statusFlags', 'units', 'description'],
                'analogValue:4410': ['objectName', 'presentValue', 'statusFlags', 'units', 'description']
                }
            }

Pass it with the ``request_dict`` argument. The first argument is still required by the
function signature but is not used when ``request_dict`` is given ::

    await bacnet.readMultiple('303:9', request_dict=_rpm)

The result is a dict. Keys are the object identifiers as bacpypes3 writes them
(``'analog-input,1094'``), values are lists of ``(property_identifier, value)`` tuples in the
order of the request ::

    result = await bacnet.readMultiple('303:9', request_dict=_rpm)
    for prop, value in result['analog-input,1094']:
        print(prop, value)
    # object-name DA-VP
    # present-value 4.233697891235352
    # status-flags ...
    # units pascals
    # description Discharge Air Velocity Pressure

Proprietary properties can be given as ``'@prop_1032'`` in the property list. To read one
element of an array property, add ``@idx:`` and the index (ex. ``'objectList@idx:1'``;
``@idx_1`` also works).

.. note::
    If the device answers ``segmentation-not-supported``, ``readMultiple`` raises
    ``SegmentationNotSupported``. If the device doesn't support the service, it raises
    ``UnrecognizedService``. Use ``read`` for those devices.

Read range
..........
``readRange`` reads the records of a list property, typically the ``logBuffer`` of a
trendLog object ::

    await bacnet.readRange('303:9 trendLog 1 logBuffer')

    # Only some records: range_params = (type, first, date, time, count)
    # type 'p' = by position, 's' = by sequence number, 't' = by time
    await bacnet.readRange('303:9 trendLog 1 logBuffer', range_params=('p', 1, None, None, 10))
    await bacnet.readRange('303:9 trendLog 1 logBuffer', range_params=('t', None, '2023-05-12', '12:00:00', 2))

The object can be given as ``trendLog 1`` or ``trendLog:1``.

For trendLog objects, :ref:`TrendLog <trendlog>` (``BAC0.TrendLog``) does this for you and
returns a pandas Series.

Priority array
..............
::

    await bacnet.read_priority_array('303:9', 'analogValue', 4410)

See :doc:`write` for write examples. For points of a device (``device['point']``) see
:ref:`devices-and-points`.

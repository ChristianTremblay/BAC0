Write to network
===================
Write is very similar to read in term of concept. You typically want to write a value to a
property which is part of an object.

So to write to the ``presentValue`` of an analogValue (if we keep the same object than in the read chapter)
will need you to tell BAC0 to which address you want to write, which object, at what instance and what property,
just like when you read.

But you also need to provide supplemental information :

  - what value you want to write
  - what priority

priority
----------
In BACnet, object to which we can write often provide what is called the ``priorityArray``.
This array contains 16 levels to which we can write (1 being the highest priority).

Typical usage of priority is :

    1	Manual-Life Safety
    2	Automatic-Life Safety
    3	Available
    4	Available
    5	Critical Equipment Control
    6	Minimum On/Off
    7	Available
    8	Manual Operator (Override)
    9	Available
    10	Available (Typical Control from a Supervisor)
    11	Available
    12	Available
    13	Available
    14	Available
    15	Available (Schedule)
    16	Available

Request format
--------------
A write request is a string ::

    'address objectType instance property value [index] [- priority]'

- **address**: ``'192.168.1.100'``, ``'192.168.1.100:47809'`` or ``'303:9'``
- **objectType instance**: ``analogValue 1`` or ``analogValue:1``; ``@obj_142 1`` or
  ``142 1`` for a proprietary object type
- **property**: ``presentValue``, a number, or ``@prop_1042``
- **value**: a single word without spaces (``100``, ``-5.5``, ``active``, ``True``).
  ``null`` writes a Null, which releases the command at that priority.
- **index**: an array index, written right after the value
- **priority**: 1 to 16, after a ``-`` ::

    '2:5 analogValue 1 presentValue 100 - 8'     # value 100 at priority 8
    '2:5 analogValue 1 presentValue 100'         # no priority given
    '2:5 analogValue 1 presentValue 100 8'       # 8 is an ARRAY INDEX here, not a priority
    '2:5 analogOutput 1 presentValue null - 8'   # release priority 8

When no priority is given, the device uses its default (priority 16 for a commandable object).

Write to a simple property
---------------------------
To write without waiting, call ``write``. It schedules the write in a background task
and returns immediately (it is not a coroutine, so don't await it) ::

    bacnet.write('2:5 analogValue 1 presentValue 100 - 8')

Errors in the background write are not returned to you. To write and wait for the answer,
use ``_write`` ::

    await bacnet._write('2:5 analogValue 1 presentValue 100 - 8')

``write`` and ``_write`` take only the request string.

Write text (values with spaces)
-------------------------------
The request string can't hold a value with spaces. To write a character string property
(ex. a description), use ::

    bacnet.send_text_write_request(
        addr='2:5', obj_type='analogValue', obj_inst=1,
        value='Zone temperature setpoint', prop_id='description',
    )

This sends the request and returns immediately. It returns the request's future: await
it to wait for the answer from the device ::

    await bacnet.send_text_write_request(
        addr='2:5', obj_type='analogValue', obj_inst=1,
        value='Zone temperature setpoint', prop_id='description',
    )

Write to multiple properties
-------------------------------
WritePropertyMultiple is not available in this version of BAC0. Use one ``_write`` per
property.

Simulate inputs
---------------
These functions use the same request string. They are coroutines ::

    # Set outOfService to True, then write presentValue
    await bacnet.sim('2:5 analogInput 1 presentValue 21.5')

    # Only set outOfService to True
    await bacnet.out_of_service('2:5 analogInput 1 outOfService True')

    # Is outOfService True?
    await bacnet.is_out_of_service('2:5 analogInput 1 outOfService')

    # Set outOfService back to False (the string must include a property;
    # BAC0 always writes False)
    await bacnet.release('2:5 analogInput 1 outOfService False')

For devices created with ``BAC0.device``, the point functions are easier to use
(see :ref:`devices-and-points`).

.. note::
    See :doc:`proprietary_objects` for proprietary objects and properties.

Other requests
--------------
::

    # Reinitialize a device (coldstart, warmstart, ...)
    bacnet.reinitialize(address='2:5', password='secret', state='coldstart')

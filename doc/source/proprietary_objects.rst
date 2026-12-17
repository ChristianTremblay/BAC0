Proprietary Objects
====================

Some manufacturers provide special variables inside their controllers in the
form of proprietary objects or expand standard objects with proprietary
properties. BAC0 supports them in two ways:

1. numeric identifiers in request strings (no import needed for reads)
2. vendor classes that register the vendor's object types and properties with bacpypes3

1) Numeric identifiers
----------------------

``read``
........
Use the number of the object type and/or of the property. A property can also be written
``@prop_<number>`` ::

    await bacnet.read('2:5 142 1 1032')            # object type 142, instance 1, property 1032
    await bacnet.read('2:5 142 1 @prop_1032')
    await bacnet.read('2:5 device 5005 3653')      # proprietary property of a standard object

.. note::
    ``read`` doesn't accept the ``@obj_142`` form for the object type: use the number.

``readMultiple``
................
``@obj_<number>`` or the number for the object type, ``@prop_<number>`` for properties ::

    await bacnet.readMultiple('2:5 @obj_142 1 objectName @prop_1032')
    await bacnet.readMultiple('2:5 142 1 all')
    await bacnet.readMultiple('2000:31 device 5012 @prop_3653 analogInput:1106 presentValue units')

``readMultiple`` looks for the object type in the vendor information of the device (from
the bacpypes3 device info cache, filled when BAC0 first talks to the device). An object type
unknown to bacpypes3 is refused, so proprietary object types need the vendor classes below.

Writes
......
``@obj_<number>`` and ``@prop_<number>`` are accepted ::

    await bacnet._write('2:5 @obj_142 1 @prop_1042 True')
    await bacnet._write('2:5 device 5005 3653 True')

To encode the value, bacpypes3 must know the datatype of the property, so the vendor
classes must be imported (see below). Without them, the write fails (for example with
``TypeError: issubclass() arg 1 must be a class``, or a log message saying you probably need
to define proprietary objects and properties for this vendor).
``_write`` has no ``vendor_id`` argument: bacpypes3 finds the vendor in its device info cache.

2) Vendor classes
-----------------

bacpypes3 uses real Python classes to define vendor extensions. Importing a module of
``BAC0.core.proprietary_objects`` registers its vendor information (VendorInfo), object
types and properties. No other registration call is needed.

==================== ========= ===============================================================
Module               Vendor id Classes
==================== ========= ===============================================================
``jci_5``            5         ``JCIDeviceObject``, ``NetworkPortObject``,
                               ``JCIAnalogInputObject``, ``JCIAnalogOutputObject``,
                               ``JCIAnalogValueObject``
``privablue_105``    105       ``PrivaBVDeviceObject``, ``NetworkPortObject``,
                               ``PrivaBVAnalogInputObject``, ``PrivaBVAnalogOutputObject``,
                               ``PrivaBVAnalogValueObject``
``produal_651``      651       ``Config``
``produal_783``      783       ``Config1``, ``Config2``
==================== ========= ===============================================================

Import from the module itself (the package ``BAC0.core.proprietary_objects`` doesn't
re-export the classes) ::

    from BAC0.core.proprietary_objects.jci_5 import JCIDeviceObject          # vendor 5
    from BAC0.core.proprietary_objects.privablue_105 import PrivaBVDeviceObject  # vendor 105

.. warning::
    With BACpypes3 0.2.0, ``produal_651`` and ``produal_783`` fail to import
    (``AttributeError: not a property identifier: ...``): their property names are refused by
    bacpypes3. Use numeric identifiers for those devices.

Named properties
................
After the import, the property names of the vendor can be used in ``readMultiple`` ::

    from BAC0.core.proprietary_objects.jci_5 import JCIDeviceObject

    await bacnet.readMultiple('2:5 device 5005 supervisory_device_online pcode')

.. note::
    ``bacnet.read``, ``bacnet._write`` and ``device.read_property`` only accept standard
    property names or numbers: use the number of a proprietary property with them
    (ex. ``3653`` for JCI ``supervisory_device_online``). The numbers are in the
    ``ProprietaryPropertyIdentifier`` class of each module.

Can proprietary objects be added to BAC0.device points?
-------------------------------------------------------

Not currently. BAC0 "points" map to presentValue-focused objects and metadata
used by BAC0, which doesn't generalize to arbitrary proprietary objects.
Interact with proprietary objects directly via reads/writes as shown above.

A proprietary property of the device object can be read through the device ::

    await device['@prop_3653']     # same as device.read_property(('device', id, '3653'))

How to find proprietary objects and properties
----------------------------------------------

For a device or a point, list all properties (``bacnet_properties`` is an async property,
no parentheses) ::

    props = await device.bacnet_properties
    props = await point.bacnet_properties

This is equivalent to ``bacnet.readMultiple('addr object id all')``. Proprietary
properties appear with a number as their name.

The device is read again at every call. For a point, the values are cached; refresh with
``await point.update_bacnet_properties()``.

Local Objects
================

Until now, we've looked into the capability of BAC0 to act as a "client" device. This is not a very
good term in the context of BACnet but at least it is easy to understand. But BAC0 is also
a BACnet device. It can be found in a network and will present its properties to every other BACnet devices.

What if you want to create a BACnet device with objects with BAC0 ?

You will need to provide local objects that will be added to the application part of the BAC0 instance.

What are BACnet objects
-------------------------

BACnet objects are very diverse. You probably know the main ones like AnalogValue or BinaryInput or
AnalogOutput, etc.
But there are more. Depending on your needs, there will be an object that fits what you try to define
in your application.
The complete definition of all BACnet objects falls outside the scope of this document. Please refer to
the BACnet standard if you want to know more about them.

The definition of BACnet objects is provided by bacpypes3.

An object has properties. Those properties can be read-only, writable,
mandatory or optional. This is defined in the standard. Typically, the actual value of an object is
given by a property named ``presentValue``. Another property called ``relinquishDefault`` would hold the
value the object should give as a presentValue when all the priorities of the ``priorityArray``
are null. When you create an object, you must know which properties you must
add to the object and how you will interact with those properties and how they will interact with
one another.

This is a lot to know when you first want to create an object.

Models
------
To make this simpler, BAC0 offers models: functions that create an object with a good basis of
properties for its type. They are in ``BAC0.core.devices.local.factory``:

========================= ======================== ======================================
Model                     Object type              Defaults
========================= ======================== ======================================
``analog_input``          analogInput              name ``AI``, units ``percent``, presentValue 0
``analog_output``         analogOutput             name ``AO``, units ``percent``, presentValue 0
``analog_value``          analogValue              name ``AV``, units ``percent``, presentValue 0
``binary_input``          binaryInput              name ``BI``, presentValue ``inactive``
``binary_output``         binaryOutput             name ``BO``, presentValue ``inactive``
``binary_value``          binaryValue              name ``BV``, presentValue ``inactive``
``multistate_input``      multiStateInput          name ``MSI``, states ``Off``/``On``
``multistate_output``     multiStateOutput         name ``MSO``, states ``Off``/``On``
``multistate_value``      multiStateValue          name ``MSV``, states ``Off``/``On``
``temperature_input``     analogInput              name ``TEMP_INPUT``, units ``degreesCelsius``
``temperature_value``     analogValue              name ``TEMP_VALUE``, units ``degreesCelsius``
``humidity_input``        analogInput              name ``HUM_INPUT``, units ``percentRelativeHumidity``
``humidity_value``        analogValue              name ``HUM_VALUE``, units ``percentRelativeHumidity``
``character_string``      characterstringValue     name ``CS_VALUE``, presentValue ``""``
``date_value``            dateValue                name ``DATE_VALUE``, presentValue today
``datetime_value``        datetimeValue            name ``DATETIME_VALUE``, presentValue now
``trendlog``              trendLog                 name ``TREND_LOG``, see below
========================= ======================== ======================================

Every model accepts these keyword arguments:

- ``name``: object name. If the name is already used, BAC0 appends the instance (``AI-3``).
- ``instance``: object instance. By default, the first free instance for this object type is
  used (starting at 0). If the instance is taken, the next free one is used (with a warning).
- ``description``
- ``presentValue``: converted to the datatype of the object.
- ``properties``: dict of other properties, added to (or replacing) the defaults,
  ex. ``{"units": "degreesCelsius"}``. Values are given as bacpypes3 accepts them
  (ex. the name of an engineering unit).
- ``is_commandable``: True adds a ``priorityArray`` and a ``relinquishDefault``, so other
  devices can write to the object at a priority. Default False for every model.

Inputs (analog, binary, multistate) are created with ``outOfService`` support.

.. note::
    ``temperature_*`` and ``humidity_*`` replace the ``properties`` you pass with their own
    units: other properties given to them are not used.

Quick start: create a device and add local objects (async)
----------------------------------------------------------

Minimal example::

    import asyncio
    import BAC0
    from BAC0.core.devices.local.factory import (
        analog_input, binary_output, multistate_value, character_string, make_state_text,
    )

    async def main():
        async with BAC0.start(deviceId=1234, localObjName="MyDevice") as dev:
            # Declare objects
            analog_input(name="TW1", description="Water temperature 1",
                         properties={"units": "degreesCelsius"})
            binary_output(name="Night", description="Day/Night flag",
                          properties={"inactiveText": "day", "activeText": "night"})

            # State text for multistate
            lang_states = make_state_text(["en", "fr"])
            multistate_value(name="Language", description="Language for requests",
                             presentValue=1, properties={"stateText": lang_states})

            # A string other devices can write to
            new_objects = character_string(name="Application_Status",
                                           description="Health/status",
                                           presentValue="Normal", is_commandable=True)

            # Push all declared objects into the running application
            new_objects.add_objects_to_application(dev)

            # Update values at runtime
            dev["TW1"].presentValue = 21.5
            dev["Night"].presentValue = "active"
            await asyncio.sleep(60)

    asyncio.run(main())

How it works:

- Every model call adds its object to a list shared by all models.
  ``add_objects_to_application(bacnet)``, called on the result of any model, adds every object
  of that list to the BAC0 device. An object already in the device is skipped with a warning.
- To start a new list, call ``ObjectFactory.clear_objects()``
  (``from BAC0.core.devices.local.factory import ObjectFactory``).
- Access local objects by name with ``dev["Object_Name"]``, or by type and instance with
  ``dev[("analogInput", 0)]``. These are bacpypes3 objects: set their properties directly.

Updating values and flags
-------------------------
- Numeric objects: assign floats/ints to ``presentValue`` and optionally update ``statusFlags``.
- Strings: assign plain strings or ``CharacterString``. For datetimes, update the ``date`` and ``time`` fields of a ``DateTime`` presentValue.

Example helpers::

    from bacpypes3.primitivedata import Date, Time

    def update_float(dev, obj_name, value, flags):
        dev[obj_name].presentValue = float(value)
        dev[obj_name].statusFlags = flags  # e.g., [0, 0, 0, 0] for normal

    def update_datetime(dev, obj_name, ref):
        # ref is a datetime.datetime
        dev[obj_name].presentValue.date = Date(ref.date().isoformat())
        dev[obj_name].presentValue.time = Time(ref.time().isoformat())

A typical application declares its objects once, then updates them in a loop::

    async with BAC0.start() as dev:          # connection parameters from .env
        analog_input(name="Outside_Temp", properties={"units": "degreesCelsius"})
        new_objects = binary_input(name="Data_Alarm", description="Problem retrieving data")
        new_objects.add_objects_to_application(dev)

        while True:
            dev["Outside_Temp"].presentValue = await get_temperature()   # your code
            await asyncio.sleep(300)

TrendLog objects
-----------------
A local ``trendlog`` object exposes records that you add yourself ::

    from BAC0.core.devices.local.factory import trendlog
    new_objects = trendlog(name="hg1", description="Level log",
                           properties={"trendLog_datatype": "realValue"})
    new_objects.add_objects_to_application(dev)

    # Add a record (timestamp is a datetime.datetime) and update the log properties
    dev["hg1"]._local.add_data(timestamp, value)

``trendLog_datatype`` is the kind of value logged, as named in a BACnet log record
(``realValue`` by default, ``booleanValue``, ``enumeratedValue``, ``unsignedValue``,
``integerValue``...). The older names ``enumValue`` and ``signedValue`` still work but are
deprecated.

``add_data(timestamp, value, flags=StatusFlags([0, 0, 0, 0]), interval=None, update_after=True)``
keeps the last 250 records. With ``update_after=False``, call
``dev["hg1"]._local.update_properties()`` when you are done adding records.

Advanced: ObjectFactory
------------------------
The models use ``ObjectFactory``, which assembles required properties, commandability
(priorityArray, relinquishDefault) and optional features. While you can use it directly
(``ObjectFactory(AnalogValueObject, instance, name, properties=...)``), the models are the
recommended interface.

State Text
-----------
One important feature for multiState values is the state text property. This
define a text to shown in lieu of an integer. This adds a lot of clarity to
those objects. A device can tell a valve is "Open/Close", a fan is "Off/On", a
schedule is "Occupied/Unoccupied/Standby/NotSet". It brings a lot of value.

To define state text, use ``make_state_text`` with a list of states
then pass the result in the properties dict ::

    states = make_state_text(["Normal", "Alarm", "Super Emergency"])
    _new_object = multistate_value(
        description="An Alarm Value",
        properties={"stateText": states},
        name="BIG-ALARM",
        is_commandable=True,
    )


Engineering units
-----------------
Valid engineering units (bacpypes3 ``EngineeringUnits`` names) are :

    ampereSeconds
    ampereSquareHours
    ampereSquareMeters
    amperes
    amperesPerMeter
    amperesPerSquareMeter
    bars
    becquerels
    btus
    btusPerHour
    btusPerPound
    btusPerPoundDryAir
    candelas
    candelasPerSquareMeter
    centimeters
    centimetersOfMercury
    centimetersOfWater
    cubicFeet
    cubicFeetPerDay
    cubicFeetPerHour
    cubicFeetPerMinute
    cubicFeetPerSecond
    cubicMeters
    cubicMetersPerDay
    cubicMetersPerHour
    cubicMetersPerMinute
    cubicMetersPerSecond
    currency1
    currency10
    currency2
    currency3
    currency4
    currency5
    currency6
    currency7
    currency8
    currency9
    cyclesPerHour
    cyclesPerMinute
    days
    decibels
    decibelsA
    decibelsMillivolt
    decibelsVolt
    degreeDaysCelsius
    degreeDaysFahrenheit
    degreesAngular
    degreesCelsius
    degreesCelsiusPerHour
    degreesCelsiusPerMinute
    degreesFahrenheit
    degreesFahrenheitPerHour
    degreesFahrenheitPerMinute
    degreesKelvin
    degreesKelvinPerHour
    degreesKelvinPerMinute
    degreesPhase
    deltaDegreesFahrenheit
    deltaDegreesKelvin
    farads
    feet
    feetPerMinute
    feetPerSecond
    footCandles
    grams
    gramsOfWaterPerKilogramDryAir
    gramsPerCubicCentimeter
    gramsPerCubicMeter
    gramsPerGram
    gramsPerKilogram
    gramsPerLiter
    gramsPerMilliliter
    gramsPerMinute
    gramsPerSecond
    gramsPerSquareMeter
    gray
    hectopascals
    henrys
    hertz
    horsepower
    hours
    hundredthsSeconds
    imperialGallons
    imperialGallonsPerMinute
    inches
    inchesOfMercury
    inchesOfWater
    jouleSeconds
    joules
    joulesPerCubicMeter
    joulesPerDegreeKelvin
    joulesPerHours
    joulesPerKilogramDegreeKelvin
    joulesPerKilogramDryAir
    kiloBtus
    kiloBtusPerHour
    kilobecquerels
    kilograms
    kilogramsPerCubicMeter
    kilogramsPerHour
    kilogramsPerKilogram
    kilogramsPerMinute
    kilogramsPerSecond
    kilohertz
    kilohms
    kilojoules
    kilojoulesPerDegreeKelvin
    kilojoulesPerKilogram
    kilojoulesPerKilogramDryAir
    kilometers
    kilometersPerHour
    kilopascals
    kilovoltAmpereHours
    kilovoltAmpereHoursReactive
    kilovoltAmperes
    kilovoltAmperesReactive
    kilovolts
    kilowattHours
    kilowattHoursPerSquareFoot
    kilowattHoursPerSquareMeter
    kilowattHoursReactive
    kilowatts
    liters
    litersPerHour
    litersPerMinute
    litersPerSecond
    lumens
    luxes
    megaBtus
    megabecquerels
    megahertz
    megajoules
    megajoulesPerDegreeKelvin
    megajoulesPerKilogramDryAir
    megajoulesPerSquareFoot
    megajoulesPerSquareMeter
    megAVoltAmpereHours
    megAVoltAmpereHoursReactive
    megAVoltAmperes
    megAVoltAmperesReactive
    megAVolts
    megawattHours
    megawattHoursReactive
    megawatts
    megohms
    meters
    metersPerHour
    metersPerMinute
    metersPerSecond
    metersPerSecondPerSecond
    microSiemens
    microgramsPerCubicMeter
    microgramsPerLiter
    microgray
    micrometers
    microsieverts
    microsievertsPerHour
    milesPerHour
    milliamperes
    millibars
    milligrams
    milligramsPerCubicMeter
    milligramsPerGram
    milligramsPerKilogram
    milligramsPerLiter
    milligray
    milliliters
    millilitersPerSecond
    millimeters
    millimetersOfMercury
    millimetersOfWater
    millimetersPerMinute
    millimetersPerSecond
    milliohms
    milliseconds
    millisiemens
    millisieverts
    millivolts
    milliwatts
    minutes
    minutesPerDegreeKelvin
    months
    nanogramsPerCubicMeter
    nephelometricTurbidityUnit
    newton
    newtonMeters
    newtonSeconds
    newtonsPerMeter
    noUnits
    ohmMeterPerSquareMeter
    ohmMeters
    ohms
    pH
    partsPerBillion
    partsPerMillion
    pascalSeconds
    pascals
    perHour
    perMille
    perMinute
    perSecond
    percent
    percentObscurationPerFoot
    percentObscurationPerMeter
    percentPerSecond
    percentRelativeHumidity
    poundsForcePerSquareInch
    poundsMass
    poundsMassPerHour
    poundsMassPerMinute
    poundsMassPerSecond
    powerFactor
    psiPerDegreeFahrenheit
    radians
    radiansPerSecond
    revolutionsPerMinute
    seconds
    siemens
    siemensPerMeter
    sieverts
    squareCentimeters
    squareFeet
    squareInches
    squareMeters
    squareMetersPerNewton
    teslas
    therms
    tonHours
    tons
    tonsPerHour
    tonsRefrigeration
    usGallons
    usGallonsPerHour
    usGallonsPerMinute
    voltAmpereHours
    voltAmpereHoursReactive
    voltAmperes
    voltAmperesReactive
    volts
    voltsPerDegreeKelvin
    voltsPerMeter
    voltsSquareHours
    wattHours
    wattHoursPerCubicMeter
    wattHoursReactive
    watts
    wattsPerMeterPerDegreeKelvin
    wattsPerSquareFoot
    wattsPerSquareMeter
    wattsPerSquareMeterDegreeKelvin
    webers
    weeks
    years
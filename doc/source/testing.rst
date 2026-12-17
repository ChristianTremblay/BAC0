Testing DDC sequences
=====================

BAC0 is a BAS test tool. With it you can build test scripts and, using ``assert``,
check that the sequence of operation programmed in a controller behaves as expected.

Using assert
------------
Let's say your controller **sequence of operation** is really simple. Something like this::

    System stopped:
        When system is stopped, fan must be off,
        dampers must be closed, heater cannot operate.

    System started:
        When system starts, fan command will be on.
        Dampers will open to minimum position.
        If fan status turns on, heating sequence will start.

Assuming:
    * Controller is defined and its variable name is ``mycontroller``
    * Fan command = SF-C
    * Fan status = SF-S
    * Dampers command = MAD-O
    * Heater = RH-O
    * Occupancy command = OCC-SCHEDULE

System stopped test code::

    await mycontroller['OCC-SCHEDULE'].write(2)    # state number of "Unoccupied"
    await asyncio.sleep(10)
    assert await mycontroller['SF-C'].boolValue is False
    assert await mycontroller['MAD-O'].value == 0
    assert await mycontroller['RH-O'].value == 0

System started test code::

    await mycontroller['OCC-SCHEDULE'].write(1)    # state number of "Occupied"
    await asyncio.sleep(10)
    assert await mycontroller['OCC-SCHEDULE'].enumValue == 'Occupied'
    assert await mycontroller['SF-C'].boolValue is True

    # Simulate the fan status
    await mycontroller['SF-S'].sim('active')
    await asyncio.sleep(15)
    assert await mycontroller['MAD-O'].value == await mycontroller['MADMIN-POS'].value

    # Release the simulation
    await mycontroller['SF-S'].release('auto')

``await point.value`` reads the network and returns the value as decoded by bacpypes3 (a
number for analog points, a ``BinaryPV`` for binary points, the state number for multistate
points). ``await point.boolValue`` and ``await point.enumValue`` read the point and return a
boolean or the state text. ``point.write()`` writes the value as given: use the state number
for multistate points (``mycontroller['OCC-SCHEDULE'] = 'Occupied'`` converts the state text,
in the background).

Points can also be compared directly with their last value, ex.
``assert mycontroller['SF-C'] == True`` or ``assert mycontroller['ZN-T'] > 18``
(see :ref:`devices-and-points`).

You will use more precise conditions instead of a simple sleep: most likely you will read a
point value that tells you when the actual mode is active.

Using pytest
------------
pytest_ runs test files and reports every failure. With the ``pytest-asyncio`` plugin
(installed with ``pip install "BAC0[extras]"``), tests can be coroutines.

Example ``test_ahu.py``::

    import asyncio
    import pytest
    import pytest_asyncio
    import BAC0

    @pytest_asyncio.fixture(loop_scope="module", scope="module")
    async def controller():
        async with BAC0.start(ip="192.168.1.10/24") as bacnet:
            dev = await BAC0.device("2:5", 5, bacnet)
            yield dev
        # leaving "async with" disconnects BAC0 and saves the device

    @pytest.mark.asyncio(loop_scope="module")
    async def test_zone_temperature_is_valid(controller):
        assert await controller["ZN-T"].value > 0

    @pytest.mark.asyncio(loop_scope="module")
    async def test_stop_fan_and_check_status_is_off(controller):
        await controller["SF-C"].write("inactive", priority=8)
        await asyncio.sleep(5)
        assert await controller["SF-S"].boolValue is False

Run it with ::

    pytest test_ahu.py -v

Using tasks to automate simulation
----------------------------------

Polling
.......
By default, every point is read every 10 seconds. You can poll one point more often ::

    mycontroller['point_name'].poll(delay=5)

Or define a controller without polling and poll only some points ::

    mycontroller = await BAC0.device('2:5', 5, bacnet, poll=0)
    mycontroller['point_name'].poll(delay=5)

Match a value
.............
``match_value`` keeps a point at a value: every ``delay`` seconds (default 5), BAC0 reads the
point and, if it is different, writes it (an input is simulated, an output is overridden).
The value can be a function, called each time ::

    mycontroller['ZN-T'].match_value(21.5)
    mycontroller['OA-T'].match_value(lambda: get_outside_temperature())

    # Stop and release the point
    mycontroller['ZN-T'].match_value(21.5, delay=0)

Add ``use_last_value=True`` to compare with the last polled value instead of reading.

``match`` makes a point follow another one, typically a status following its command.
Every ``delay`` seconds (default 5), BAC0 reads both points and, when they differ, sets the
status to the command value (written, overridden or simulated, depending on the point type)::

    mycontroller['SF-S'].match(mycontroller['SF-C'])
    mycontroller['SF-S'].match(mycontroller['SF-C'], delay=0)   # stop

Custom function
...............
To run a long sequence while you keep working (in a notebook or the asyncio REPL), start
it as a task ::

    async def test_vernier():
        for each in range(0, 101):
            await controller['Vernier Sim'].sim(each)
            print(f'Sending : {each}')
            await asyncio.sleep(30)

    task = asyncio.create_task(test_vernier())

``controller.do(test_vernier)`` does the same (the function must be a coroutine function
without arguments).

.. _pytest : https://docs.pytest.org/

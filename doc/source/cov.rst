COV in BAC0
====================

BACnet supports a change of value (COV) mechanism that allows subscribing to a device point
to get notified when the value of this point changes.

In BAC0, you can subscribe to a COV from a point directly ::

    # subscribe for 90 seconds
    await device['AV'].subscribe_cov(lifetime=90)

or from the network itself ::

    bacnet.cov(address, objectID, lifetime=300, confirmed=False)

.. note::
    objectID is a tuple created with the object type as a string and the instance. For example
    analog input 1 would be : ``("analogInput", 1)``

Both start a background task that subscribes and then waits for notifications.
``subscribe_cov`` returns as soon as the task is created: it doesn't wait for the device to
accept the subscription. If the subscription fails, the error is written to the log.

Minimal async example
----------------------
This mirrors the pattern in tests/manual_test_cov.py, trimmed to essentials ::

    async with BAC0.start() as bacnet:
        # Connect to a remote device and get a point
        dev = await BAC0.device("192.168.1.50:47808", 1234, bacnet, poll=0)
        av = dev["AV"]

        # Subscribe to COV notifications for 90 seconds
        await av.subscribe_cov(lifetime=90)

        # Keep the program running to receive notifications
        await asyncio.sleep(90)

Confirmed COV
--------------
If the device to which you want to subscribe a COV supports it, it is possible to use
a ``confirmed`` COV. In this case, the device will wait for a confirmation that you
received the notification. The default in BAC0 is unconfirmed (confirmed=False).

To require confirmation, pass ``confirmed=True`` to subscribe_cov or bacnet.cov.

Lifetime
---------------
COV subscription duration is controlled by the ``lifetime`` argument (seconds). By default, this is
set to 900 seconds.

Callback
--------
It can be required to call a function when a COV notification is received. This is done by providing
the function as a callback to the subscription. The callback is called with two keyword
arguments, ``property_identifier`` and ``property_value``. It can be a normal function or a
coroutine function (awaited for a point subscription, started as a task for
``bacnet.cov``) ::

    def my_callback(property_identifier, property_value):
        print(f"{property_identifier}: {property_value}")

    await device['AV'].subscribe_cov(callback=my_callback)

    bacnet.cov('3:10', ("analogValue", 1), callback=my_callback)

A notification usually holds several properties (ex. ``presentValue`` and ``statusFlags``):
the callback is called once for each of them.

For a point subscription, BAC0 also adds each ``presentValue`` received to the point history
and stores ``statusFlags`` in ``point.properties.status_flags``. ``bacnet.cov`` only calls the
callback.

Canceling a subscription
------------------------
- Point-level: ``await device['AV'].cancel_cov()``
- Network-level: ``bacnet.cov`` logs the id of the subscription
  (``COV subscription for ... with id 3 started``). Running subscriptions are listed in
  ``bacnet.cov_tasks``, a dict ``{id: subscription}`` ::

    bacnet.cov_tasks
    bacnet.cancel_cov(3)

``bacnet.cov_tasks`` also contains the point-level subscriptions.

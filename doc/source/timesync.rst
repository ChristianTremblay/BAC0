Time Sync
==========
You can use BAC0 to send time synchronisation requests to the network ::

    bacnet.time_sync()                          # local broadcast, local time
    bacnet.time_sync('2:5')                     # to one device
    bacnet.time_sync('global')                  # global broadcast
    bacnet.time_sync('local')                   # local broadcast
    bacnet.time_sync(UTC=True)                  # UTC-Time-Synchronization, UTC time

The time sent is the current time of the computer running BAC0 (in UTC when ``UTC=True``).
You can also send a specific date and time ::

    from bacpypes3.basetypes import DateTime
    from bacpypes3.primitivedata import Date, Time

    _datetime = DateTime(date=Date('2019-08-05'), time=Time('16:45:00'))
    bacnet.time_sync('2:5', datetime=_datetime)

Time synchronization is an unconfirmed service: the function sends the request and returns.
The time sent is written to the log.

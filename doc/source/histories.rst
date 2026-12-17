Histories in BAC0
====================

Histories in BAC0 were first introduced as the result of every reading the software made on
each points, to keep trace of what was going on. It is different from the BACnet TrendLog object
that may be configured in a device to keep history records in the memory of the controller.

A value is added to the history of a point when:

- the device is polled (by default, every point every 10 seconds, see the ``poll`` argument of
  ``BAC0.device``)
- you read it with ``await point.value`` (numeric, binary and multistate points)
- a COV notification is received for a point subscription (see :doc:`cov`)

When the pandas library (https://pandas.pydata.org/) is installed, the history of a point is
a pandas Series. Without pandas, it is a dict ``{timestamp: value}``.

Access the contents of a point's history is very simple.::

    controller['pointName'].history

Example ::

    controller['Temperature'].history
    2017-03-30 12:50:46.514947    19.632507
    2017-03-30 12:50:56.932325    19.632507
    2017-03-30 12:51:07.336394    19.632507
    2017-03-30 12:51:17.705131    19.632507
    2017-03-30 12:51:28.111724    19.632507
    2017-03-30 12:51:38.497451    19.632507
    2017-03-30 12:51:48.874454    19.632507
    2017-03-30 12:51:59.254916    19.632507
    2017-03-30 12:52:09.757253    19.536366
    2017-03-30 12:52:20.204171    19.536366
    2017-03-30 12:52:30.593838    19.536366
    2017-03-30 12:52:40.421532    19.536366
    Name: Controller/Temperature, dtype: float64

Timestamps are timezone aware (local time). The Series also carries ``units``, ``states``
(``'analog'``, ``'binary'`` or ``'multistates'``), ``description`` and ``datatype``
attributes.

A DataFrame of many points (last values, no network read) ::

    controller[['ZN-T', 'ZN-SP']]
    controller.df(['ZN-T', 'ZN-SP'])

To empty the histories: ``controller['pointName'].clear_history()`` or
``controller.clear_histories()``.

.. note::
    **pandas** is an extensive data analysis tool, with a vast array of data manipulation operators.
    Exploring these is beyond the scope of this documentation.  Instead we refer you to the
    pandas website (https://pandas.pydata.org/).

History Size
--------------
By default, BAC0 provides an unlimited history_size per points (number of records). But it could be
useful in certain cases when the script will run for a long period of time and you want to keep
control over memory ::

    dev = await BAC0.device('2:4', 4, bacnet, history_size=2)
    # or after...
    dev.update_history_size(100)
    # or just on one point :
    dev['point'].properties.history_size = 30

Resampling data
---------------
One common task associated with point histories is preparing it for use with other tools.
This usually involves (as a first step) changing the frequency of the data samples - called
**resampling** in pandas terminology.

Since the point histories are standard pandas data structures (DataFrames, and Series), you can
manipulate the data with pandas operators, as follows.::

    import pandas as pd

    # Resample (mean over a period of 1 min)
    temp_pieces = pd.DataFrame({
        '102_ZN-T': local102['ZN-T'].history.resample('1min').mean(),
        '102_ZN-SP': local102['ZN-SP'].history.resample('1min').mean(),
        '104_ZN-T': local104['ZN-T'].history.resample('1min').mean(),
        '104_ZN-SP': local104['ZN-SP'].history.resample('1min').mean(),
    })

    # Fill missing values
    temp_pieces = temp_pieces.ffill().bfill()

    # Error between temperature and setpoint
    temp_pieces['Error_102'] = temp_pieces['102_ZN-T'] - temp_pieces['102_ZN-SP']
    temp_pieces['Error_104'] = temp_pieces['104_ZN-T'] - temp_pieces['104_ZN-SP']

    # Statistics
    temp_pieces[['Error_102', 'Error_104']].describe()

.. _trendlog:

TrendLog
========
BACnet TrendLog is an object that a controller may implement. Once configured, it'll keep in memory
a certain number of records for one particular point. Often though, as the controller memory may be
limited, we'll have access to a limited number of records and the interval between each record may
have been configured long enough to optimize the time frame coverage of the records. For example,
taking records every 10 minutes instead of every 2 minutes will give 5 times longer time interval.
Using a total of 2000 number of records, it will represent almost 14 days (10 min) vs less than 3 days
(2 min).

TrendLog objects of a device
----------------------------
When BAC0 builds a device, it also creates a TrendLog object for each trendLog of the device,
and reads its name, description, record count, buffer size and log interval ::

    device.trendlogs              # list of TrendLog objects
    list(device.trendlogs_names)  # their names
    trend = device['TL-ZN-T']     # find one by name
    trend.properties              # name, description, record_count, buffer_size, ...

A TrendLog can also be created manually from its instance ::

    trend = BAC0.TrendLog(1, device)
    await trend.update_properties()

Reading the records
-------------------
``await trend.history`` is meant to read the log buffer and return a pandas Series.

.. warning::
    In this version, ``await trend.history`` fails with ``ValueError: not enough values to
    unpack``: it asks ``readRange`` for ``trendLog:1``, a form ``readRange`` doesn't accept.
    Until this is fixed, read the log buffer with ``readRange`` and the
    ``trendLog 1`` form (two words) ::

        records = await bacnet.readRange(
            f"{device.properties.address} trendLog 1 logBuffer",
            range_params=('p', 1, None, None, 100),   # first 100 records
        )
        for record in records:
            print(record.timestamp, record.logDatum, record.statusFlags)

    See :doc:`read` for the ``range_params`` options.

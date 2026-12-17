.. _database:

Database
================
BAC0 uses two kinds of storage:

- **SQLite** files, written by ``device.save()``, hold the histories and the definition of a
  device so it can be reopened offline (see :doc:`savedevice`). This requires pandas.
- **InfluxDB** (v2 or v3) receives point values while BAC0 runs, for live dashboards
  (Grafana, InfluxDB UI). This is optional and configured with the ``db_params`` argument of
  ``BAC0.start()``.

Both can be used at the same time.

This is still a work in progress.

.. _database_influxdb:

InfluxDB
--------------------
BAC0 supports InfluxDB v2 OSS and InfluxDB v3. A typical setup is a Raspberry Pi or a Docker
container running InfluxDB, with Grafana_ to build dashboards.

Install the client library for your InfluxDB version ::

    pip install "influxdb-client[async]"   # InfluxDB v2
    pip install influxdb3-python           # InfluxDB v3

.. _database_influxdb_connection:

Connection
............
The connection information (server address, token, organization) is read from **environment
variables** by the InfluxDB client library. Put them in your ``.env`` file (see
:ref:`env-file`) or in the system environment.

InfluxDB v2 (read by ``InfluxDBClientAsync.from_env_properties()``) ::

    INFLUXDB_V2_URL=http://192.168.1.10:8086
    INFLUXDB_V2_ORG=my-org
    INFLUXDB_V2_TOKEN=123456789abcdefg
    # INFLUXDB_V2_TIMEOUT=
    # INFLUXDB_V2_VERIFY_SSL=
    # INFLUXDB_V2_SSL_CA_CERT=
    # INFLUXDB_V2_CONNECTION_POOL_MAXSIZE=
    # INFLUXDB_V2_AUTH_BASIC=
    # INFLUXDB_V2_PROFILERS=

InfluxDB v3 (read by ``InfluxDBClient3.from_env()``) ::

    INFLUX_HOST=192.168.1.10:8181
    INFLUX_ORG=my-org
    INFLUX_DATABASE=my_database
    INFLUX_TOKEN=123456789abcdefg

The ``.env~`` file at the root of the repository is a template with all these variables.

Then pass ``db_params`` to ``BAC0.start()``. For InfluxDB v2 ::

    _params = {"name": "InfluxDB",
               "version": 2,
               "bucket": "BAC0",
               "org": "my-org",
               }
    bacnet = BAC0.start(db_params=_params)

For InfluxDB v3 ::

    _params = {"name": "InfluxDB",
               "version": 3,
               "database": "BAC0",
               "table": "bac0_points",
               }
    bacnet = BAC0.start(db_params=_params)

=================== =========================================================================
Key                 Meaning
=================== =========================================================================
``name``            Must be ``"InfluxDB"`` (any case). Required.
``version``         ``2`` or ``3``: selects the client. Required (BAC0 fails to start without it).
``bucket``          v2: bucket to write to. Required for v2.
``org``             v2: organization used for writes.
``database``        v3: database to write to (sets ``INFLUX_DATABASE``). With v3, ``bucket``
                    is also accepted, with a warning, and used as the database.
``table``           v3: name of the table (measurement) that receives all points. Required for v3.
``write_interval``  Seconds between writes to InfluxDB (default 60).
=================== =========================================================================

.. note::
    ``url``, ``port`` and ``token`` keys in ``db_params`` are not used to connect: the client
    reads the environment variables above.

When BAC0 starts, it checks the connection in the background. A problem is written to the
log; BAC0 keeps running.

On Windows: gRPC DNS resolver
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

InfluxDB v3 uses gRPC for queries. On Windows, the gRPC DNS resolver may fail in some environments. Set::

    GRPC_DNS_RESOLVER=native

in your environment (for example in your ``.env`` file) to force gRPC to use the platform native resolver and avoid DNS errors when querying.

Host and port (v3)
^^^^^^^^^^^^^^^^^^

Give the port once, in ``INFLUX_HOST`` (ex. ``192.168.1.10:8181``). A host that already
includes a port combined with another port setting produces an invalid address
(ex. ``grpc+tcp://myhost:8181:443``).

Querying from your code
^^^^^^^^^^^^^^^^^^^^^^^
``bacnet.database`` is the BAC0 InfluxDB object. ``await bacnet.database._health()`` returns
True when the server answers. ``bacnet.database.query(query)`` is an async generator that
yields the records of a query (Flux for v2, SQL for v3) ::

    async for record in bacnet.database.query('SELECT * FROM "bac0_points" LIMIT 10'):
        print(record)

With v2, ``await bacnet.database.delete(predicate, value, start, stop, bucket)`` deletes data.

.. _database_influxdb_writing_cadence:

Writing cadence
........................
BAC0 batches point values in memory and writes them to InfluxDB on a periodic background task:

- Each new point value added to a history (polling, ``await point.value``, COV) is added to
  a batch in memory. This applies to every point of every device, as soon as ``db_params``
  is given.
- Every ``write_interval`` seconds, the batch is written to InfluxDB and emptied.
- If the write fails, the error is logged and the batch is kept for the next write.

.. note::
    Write options of the InfluxDB client (``batch_size``, ``flush_interval``, ``jitter_interval``,
    ``retry_interval``, ``max_retries``, ``max_retry_delay``, ``exponential_base``) can be given
    in ``db_params``, but they are not passed to the client in this version and have no effect.

Timestamp
..............
All timestamps in BAC0 are timezone aware. In-memory histories use the local time.
Timestamps sent to InfluxDB are converted to UTC. This is a requirement and makes things work
well with Grafana.

Data model
----------

Measurement (table)
...................
- **v2**: one measurement per point, named ``Device_{device_id}/{object}``, for example
  ``Device_5004/analogInput:1``. This makes all records IDs unique, as names could be duplicated.
- **v3**: all points go to a single table (the ``table`` key of ``db_params``). Points are
  identified by tags, and an extra ``id`` tag holds ``Device_{device_id}/{object}``.

Tags and fields
...............
Tags written with each value:

 * ``object_name``: name of the point (ex. ``ZN-T``)
 * ``name``: ``{device name}/{point name}``
 * ``description``
 * ``units_state``: units of measure, or state text for multistate and binary points
 * ``object``: object type and instance (ex. ``analogInput:1``)
 * ``device``: name of the controller
 * ``device_id``: device instance
 * ``id`` (v3 only): ``Device_{device_id}/{object}``
 * the tags of the point (``point.tags``, a list of ``(tag, value)`` tuples)

Two value fields are included:

 * ``value``: the numeric value (state number for multistate and binary points)
 * ``string_value``: a readable value (ex. ``21.500 degreesCelsius``, ``Occupied``)

This way, when working with binary or multistate, it's possible to use aggregation functions
using ``value``, and to display ``string_value`` (ex. Occupied instead of 1).

Viewing data and dashboards (Version 2)
----------------------------------------
You can explore data and build dashboards directly in the InfluxDB UI or in Grafana.

InfluxDB UI (Data Explorer)
............................
Build Flux queries by measurement or tags.

- Filter by a specific object instance (measurement)::

    from(bucket: "BAC0")
        |> range(start: -1h)
        |> filter(fn: (r) => r._measurement == "Device_5004/analogInput:1")
        |> filter(fn: (r) => r._field == "value")

- Filter all analog inputs for a device by tag::

    from(bucket: "BAC0")
        |> range(start: -1h)
        |> filter(fn: (r) => r.device_id == "5004")
        |> filter(fn: (r) => r.object =~ /analog/)
        |> filter(fn: (r) => r._field == "value")

Grafana
........
- Add InfluxDB 2.x as a data source (URL, org, token).
- Create panels using Flux queries like the examples above.

Tips
.....
- Ensure BAC0 devices are being polled so values update and get batched.
- For binary/multistate displays, plot ``string_value`` or map numeric ``value``.

Viewing data and dashboards (Version 3)
----------------------------------------
InfluxDB 3 does not include a built-in dashboard UI. Use Grafana to build dashboards.

- Install Grafana (Docker or package).
- Add a data source for "InfluxDB v3 / Flight SQL". If not listed, install the official InfluxDB v3/Flight SQL Grafana plugin.
- Configure the data source with your InfluxDB 3 host, TLS settings, database name, and token.
- Build panels using SQL queries against the table. Example patterns:

  - Numeric trend::

      SELECT time, value
      FROM bac0_points
      WHERE device_id = '4221' AND object_name = 'ZN-T'
      ORDER BY time

  - Binary/multistate::

      SELECT time, string_value AS state
      FROM bac0_points
      WHERE object_name = 'OCC'
      ORDER BY time

Grafana variable
................
To get all names in a variable (so it can be used in a dashboard query)::

    SELECT DISTINCT name FROM bac0_points

Then use it in a panel query::

    SELECT time, name, value
    FROM bac0_points
    WHERE name IN ('${Names:csv}') AND time > $__timeFrom and time < $__timeTo

.. note::
    Here, Names is the Grafana variable created above.

Compatibility note
..................
v2 writes one measurement per point; v3 writes one table for all points. When migrating
to v3, update dashboards and queries to filter by tags instead of by measurement name.

.. _Grafana: https://grafana.com/oss/

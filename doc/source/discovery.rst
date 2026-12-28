Network discovery and routing
=============================

Discovering devices on a network
*********************************
BACnet protocol relies on "Who-Is" and "I-Am" messages to search and find devices. Typically,
those are broadcast messages that are sent to the network so every device listening will be
able to answer to Who-Is requests by an I-Am.

Discovery should be done with care on large networks: a global broadcast makes every device
answer at the same time. This is why BAC0 asks for global broadcasts only when explicitly
told to do so.

Start a discovery with ::

    await bacnet._discover()

    # Options (all optional):
    await bacnet._discover(
        networks="known",          # 'known', a network number, or a list of network numbers
        limits=(0, 4194303),       # device instance range of the Who-Is
        global_broadcast=False,    # True: send a global broadcast Who-Is
        timeout=3,                 # seconds to wait for I-Am answers
        reset=False,               # True: clear discoveredDevices first
    )

``bacnet.discover(...)`` takes the same arguments (except ``timeout``) but only schedules the
discovery in the background and returns immediately.

What a discovery does, in order:

1. Sends a What-Is-Network-Number request to learn the local network number (not all
   networks have a device that answers).
2. Sends a Who-Is-Router-To-Network request as a local broadcast. If no router answers, the
   request is sent again as a global broadcast. The network numbers reached by those routers
   are added to the known networks.
3. If network numbers are known (learned above or given in ``networks``) and
   ``global_broadcast`` is False, a Who-Is is sent to each network (``network:*``).
4. Otherwise, one Who-Is is sent as a local broadcast, or as a global broadcast if
   ``global_broadcast=True``.

A discovery takes several seconds. With rich installed, on a terminal, a spinner shows the
current step while it runs (only when INFO messages are shown, see :doc:`logging`). In the
:doc:`dashboard`, the step shows in its activity bar.

Network numbers learned this way are kept in ``bacnet.known_network_numbers``.

Found devices are stored in ``bacnet.discoveredDevices``, a dict keyed by device identifier ::

    {'device,5004': {'object_instance': ObjectIdentifier(device,5004),
                     'address': Address(303:9),
                     'network_number': {303},
                     'vendor_id': 5,
                     'vendor_name': 'unknown'}}

Devices table
.............
BAC0 also provides a helper that reads the name and vendor of each discovered device and
prints a table (device instance, name, address, network, vendor), sorted by device
instance. Devices on the local network show ``local`` as network. It performs extra reads,
so it may be slow on large networks. The table is printed only when the ``rich`` package is
installed. ::

    await bacnet.devices

To get the information as a list of tuples
``(name, vendor_name, device_instance, address, network_numbers)`` instead ::

    lst = await bacnet._devices(_return_list=True)

Who-Is and Who-Has
..................
Lower level requests are also available. They return the answers received ::

    # Who-Is: local broadcast, or a specific address, or a remote network
    iams = await bacnet.who_is()
    iams = await bacnet.who_is('192.168.1.20')
    iams = await bacnet.who_is('3:*')          # all devices on network 3
    iams = await bacnet.who_is(low_limit=1000, high_limit=2000)

    # Who-Has: find the device that has an object
    ihaves = await bacnet.whohas(object_name='ZN-T')
    ihaves = await bacnet.whohas(object_id='analogInput:1', destination='3:*')

    # I-Am: announce BAC0 on the network
    bacnet.iam()

When BAC0 knows which router leads to a network, requests for that network
(ex. ``who_is('3:*')``) are sent to the router as unicast messages.

How BACnet/IP broadcast works (and why subnets matter)
******************************************************
BACnet/IP Who-Is and other discovery messages are broadcast at the IP layer on UDP/47808.

- Local broadcast: goes to your interface's broadcast address (derived from ip/mask) and is not routed by typical IP routers. Only devices on the same IP subnet will see it.
- Global broadcast: an IP-wide broadcast that many networks block and that still won't traverse most routed networks without BBMDs.
- IP routers do not forward broadcasts. To reach other IP subnets, BACnet/IP uses BBMDs.

Implications for discovery:

- Your BAC0 ip/mask must match the target subnet for local broadcast discovery to work. Example: if devices are on 192.168.10.0/24, running BAC0 on 192.168.11.10/24 won't see them with local broadcasts.
- If you're on a VPN with a TUN interface (different subnet), broadcasts will not reach the remote site. Use a BBMD or register as a Foreign Device (below).
- Prefer scoped discovery: use known network numbers and unicast to routers, or ask for router info, to avoid global storms on large sites.

Practical tips:

- Always provide the correct ip/mask when starting BAC0 (e.g., '192.168.10.15/24').
- If you don't know the subnet, start with local broadcast and then learn network numbers and routers, or use the BBMD/Foreign Device approach.

Use BAC0 on a different subnet (Foreign Device)
***********************************************
In some situations (like using BAC0 with a VPN using TUN) your BAC0 instance
will run on a different subnet than the BACnet/IP network.

BAC0 can register as a foreign device to a BBMD (BACnet Broadcast Management Device) that
will forward broadcast messages so they can traverse different subnets and reach BAC0. ::

    async with BAC0.start(
        ip="10.8.0.2/24",                # your VPN/TUN interface
        bbmdAddress="192.168.1.2:47808", # BBMD on site
        bbmdTTL=900                      # registration lifetime in seconds
    ) as bacnet:
        await bacnet._discover(global_broadcast=True)

Notes:

- The same parameters can come from the ``.env`` file (``BAC0_BBMD_ADDRESS``, ``BAC0_BBMD_TTL``).
- BAC0 registers when it starts. bacpypes3 renews the registration before the TTL expires.

Operate as a BBMD using a BDT
*****************************
If you need to interconnect multiple subnets, you can provide a Broadcast Distribution
Table (BDT) when starting BAC0. BAC0 then runs as a BBMD and distributes broadcasts to the
BDT peers. ::

    bdt = [
        "192.168.211.201:47808",
        "192.168.210.253:47808",
    ]
    async with BAC0.start(bdtable=bdt) as bacnet:
        await bacnet._discover()

Use foreign device registration when you're a client off-subnet; use a BDT when linking subnets for broadcast propagation.

Troubleshooting BBMD/FD:

- Verify the BBMD address and UDP port (default 47808) and that UDP is allowed between you and the BBMD.
- Confirm your BAC0 ip/mask matches your local interface, and that NAT/firewalls don't drop UDP 47808.
- If discovery still misses devices, combine with ``await bacnet.whois_router_to_network()`` and ``await bacnet.use_router(...)`` to add unicast routes for remote networks.

Routers
*******

Find routers
............
::

    # Who-Is-Router-To-Network (local broadcast, or a destination, or global broadcast)
    routers = await bacnet.whois_router_to_network()
    routers = await bacnet.whois_router_to_network(network=303)
    routers = await bacnet.whois_router_to_network(destination='192.168.1.2')
    routers = await bacnet.whois_router_to_network(global_broadcast=True)

    # Ask a router for its routing table (Initialize-Routing-Table)
    await bacnet.init_routing_table('192.168.1.2')

    # What-Is-Network-Number (local broadcast)
    net = await bacnet.what_is_network_number()

Routing Table
.............
Routes learned by the bacpypes3 stack can be displayed. ``routing_table`` is a property
(no ``await``, no parentheses) ::

    bacnet.routing_table
    {'192.168.211.3': Source Network: None | Address: 192.168.211.3 | Destination Networks: ... | Path: [...]}

It returns a dict with the router address as key. Each value shows the source network,
the router address, the destination networks reached through it and the path entries
(``(snet, dnet)`` and the router status) from the bacpypes3 router info cache.

Manually declare a router (use_router)
......................................
If auto-discovery doesn't find a path to a remote BACnet network, you can declare a router manually.

``use_router`` tells BAC0 which IP/Port routes to which destination network numbers (dnets). After registration, requests for those networks are sent to that router.

Signature: ``await bacnet.use_router((address, dnets[, snet]))``

- address: router IP and UDP port as a string (e.g., '192.168.1.2:47808') or an Address
- dnets: a single destination network number (int) or a list of ints
- snet (optional): source network number if you need to pin one

Examples::

    # One destination network
    await bacnet.use_router(("192.168.1.2:47808", 3))

    # Multiple destination networks
    await bacnet.use_router(("192.168.1.2:47808", [3, 5, 7]))

    # Provide a specific source network number
    await bacnet.use_router(("192.168.1.2:47808", 3, 1))

Notes:

- BAC0 first sends a Who-Is to the router address; if it doesn't answer, the mapping is not applied (a warning is logged).
- When applied, routes are added to the router info cache and to ``known_network_numbers``.
- This is session-scoped; restart to clear. There is no "remove router" helper.

.. _multiple-instances:

Multiple BAC0 instances on one machine
***************************************
BAC0 binds one BACnet/IP socket per instance. You cannot start two instances on the same IP
and same UDP port at once (BAC0 raises an ``InitializationError``). Options:

1) Add multiple IPs to the same network interface

- Assign distinct IP addresses on your NIC (same subnet or different, as needed).
- Start one BAC0 per IP, all using default port 47808. Broadcast discovery works across devices on that subnet.

2) Use a different BACnet/IP port (e.g., 47809) on the same IP

- Start the second instance on port 47809. This avoids the bind conflict and both instances can run.
- Important: in BACnet/IP, a different UDP port is considered a different BACnet network. Broadcast-based discovery will not cross ports. You must reference the remote device using its explicit ip:port.
- The same applies to the I-Am BAC0 sends when it starts: an instance on port 47809 broadcasts it to UDP/47809 (ex. ``192.168.1.255:47809``), so devices listening on 47808 don't receive it. Wireshark only decodes UDP/47808 as BACnet by default; use *Decode As... > BVLC* to see the traffic on another port.

You can specify a port in two ways:

- In the IP string: ``'192.168.1.10/24:47809'``
- Or as a named argument: ``BAC0.start(ip='192.168.1.10/24', port=47809)``

Example: two instances talking together on the same host. One instance acts as a small
local device, the other as the client. Because ports differ, use an explicit address with
port when creating the device::

    ADDRESS = '10.138.103.17/16'

    async with BAC0.start(ip=ADDRESS, deviceId=123) as bacnet:
        async with BAC0.start(ip=ADDRESS, port=47809, deviceId=456) as fake_device:
            # ... add local objects to fake_device ...

            # Discovery across ports won't work (different BACnet network)
            # await bacnet._discover()  # won't find fake_device

            # Explicitly point to ip:port to communicate
            dev = await BAC0.device("10.138.103.17:47809", 456, bacnet)
            value = await dev['AI'].value

Guidance:

- Prefer multiple IPs on the interface when you want discovery and normal BACnet/IP behavior (same port 47808).
- Use alternate ports when you only need explicit, point-to-point communication and accept that broadcast discovery won't cross ports.

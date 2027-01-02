#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# Copyright (C) 2015 by Christian Tremblay, P.Eng <christian.tremblay@servisys.com>
# Licensed under LGPLv3, see file LICENSE in this source tree.
#
"""
DashboardHelp.py - Commands shown by the interactive help of the dashboard.

Only data and search here (no Textual), so the commands can be tested against the
real API: tests/test_Dashboard.py checks that each one compiles, and that the
functions and arguments exist.

In the commands, ``dev`` is a device made with BAC0.device() and 'ZN-T' (or
'ZN-SP') one of its points.
"""

import typing as t


class HelpEntry(t.NamedTuple):
    topic: str
    command: str
    summary: str
    details: str = ""
    keywords: str = ""  # other words that find this entry


_READ_FORMAT = "Request: 'address objectType instance property [arrayIndex]'"
_BACKGROUND = "Runs in the background: errors are only in the BAC0 log."

_TOPICS: t.Dict[str, t.List[t.Tuple[str, ...]]] = {
    "Dashboard": [
        ("show(dev)", "Show the points of a device in the Points box",
         "You can also click a registered device in the Devices box. Then click a point (or Enter)\n"
         "to see its history in the History box and its BACnet properties in Results.\n"
         "Right-click a point (or w) to write a value, or to put it back to auto.",
         "properties history click write auto override simulate"),
        ("plot(dev['ZN-T'])", "Add points to the History box",
         "Several points: plot(dev['ZN-T'], dev['ZN-SP'])\nA click on a point in the Points box shows its history alone.", "graph chart trend"),
        ("unplot()", "Remove points from the History box",
         "All of them without argument, or unplot(dev['ZN-T'])", "graph chart"),
        ("clear()", "Clear the Results box", "Same as Ctrl+L."),
        ("help('text')", "Search this help",
         "Also: F1, or ?write in the command line. help(bacnet.read) gives the help of a function.",
         "search"),
        ("quit()", "Leave the dashboard", "Same as Ctrl+Q.", "exit stop"),
    ],
    "Find devices": [
        ("await bacnet._discover()", "Discover the networks and their devices",
         "Takes several seconds. The result is in the Devices box and in bacnet.discoveredDevices.\n"
         "Options: networks='known' (or a number, or a list), limits=(0, 4194303),\n"
         "global_broadcast=False, timeout=3, reset=False (True forgets the devices already found).",
         "whois scan search network"),
        ("await bacnet._discover(networks=[2, 3])", "Discover some networks",
         "A range of device instances: limits=(1000, 2000)", "whois scan"),
        ("await bacnet.devices", "Table of the discovered devices, with name and vendor",
         "No parentheses. Reads the name and vendor of each device: slow on a large network.", "list"),
        ("bacnet.discoveredDevices", "Devices found by the discovery (dict)"),
        ("bacnet.known_network_numbers", "Network numbers found by the discovery", "", "router"),
        ("await bacnet.who_is('2:*')", "Send a Who-Is and get the I-Am answers",
         "Address: '2:*' is all of network 2, '192.168.1.20' one device, none a local broadcast.\n"
         "Options: low_limit, high_limit, timeout.", "whois iam"),
        ("await bacnet.whohas(object_name='ZN-T')", "Find the devices that have an object",
         "By name, or with object_id='analogInput:1'. destination='3:*' asks only network 3.",
         "who-has ihave search"),
        ("await bacnet.whois_router_to_network()", "Find the routers and their networks"),
        ("bacnet.iam()", "Announce BAC0 on the network (I-Am)", "", "i-am"),
    ],
    "Connect to a device": [
        ("dev = await BAC0.device('2:5', 5005, bacnet, poll=10)",
         "Connect to a device and build its points",
         "Or right-click a discovered device in the Devices box (or press c).\n"
         "Address, device instance, bacnet. poll is the seconds between reads of all the points,\n"
         "0 to disable. Other options: object_list, history_size, backup_folder.\n"
         "Address: '2:5' is network 2, MAC 5. '192.168.1.20' is a BACnet/IP device.",
         "create add register controller"),
        ("bacnet.registered_devices", "Devices connected with BAC0.device()", "", "list"),
        ("await dev._disconnect()", "Disconnect a device",
         "Stops polling, saves the histories to a file and unregisters the device.\n"
         "To not save: save_on_disconnect=False", "remove close"),
        ("await dev.connect(network=bacnet)", "Reconnect a device to the network", "", "online"),
        ("await dev.bacnet_properties", "All the BACnet properties of the device object",
         "No parentheses. Read on the network each time."),
        ("await dev.read_property('objectName')", "Read a property of the device object",
         "For another object: await dev.read_property(('analogInput', 1, 'units'))"),
    ],
    "Read points": [
        ("dev.points", "Table of the points, with the last values",
         "Nothing is read on the network. Names only: list(dev.points_name)", "list"),
        ("dev['ZN-T'].lastValue", "Last value known (no network read)", "", "present"),
        ("await dev['ZN-T'].value", "Read the value of a point on the network",
         "No parentheses. A value read less than 5 seconds ago is reused.", "present"),
        ("await dev['ZN-T'].read_property('description')", "Read a property of a point"),
        ("await dev['ZN-T'].bacnet_properties", "All the BACnet properties of a point",
         "No parentheses. Kept after the first read: refresh with\n"
         "await dev['ZN-T'].update_bacnet_properties()"),
        ("dev[('analogInput', 1)]", "Find a point by object type and instance", "", "address"),
        ("dev.poll(delay=30)", "Change the polling delay of all the points",
         "dev.poll('stop') stops polling.", "refresh interval"),
        ("dev['ZN-T'].poll(delay=5)", "Poll one point", "dev['ZN-T'].poll('stop') stops it.",
         "refresh interval"),
    ],
    "Write, override, simulate": [
        ("await dev['ZN-SP'].write(22, priority=8)", "Write the value of a point at a priority",
         "Without priority: 16. Another property: write(5, prop='covIncrement')", "set command"),
        ("await dev['ZN-SP'].write('null', priority=8)", "Release what was written at a priority",
         "", "relinquish auto"),
        ("dev['ZN-SP'] = 22", "Write, override or simulate, depending on the kind of point",
         "Value (AV, BV, MV): writes at priority 16. Output: overrides at priority 8.\n"
         "Input: simulates (outOfService True).\n" + _BACKGROUND, "set assign"),
        ("dev['ZN-T'] = 'auto'", "Release an output override or an input simulation",
         "Not for value objects: write 'null' at the priority used.\n" + _BACKGROUND, "null"),
        ("await dev['VLV-O'].ovr(45)", "Override an output (priority 8)", "", "manual force"),
        ("await dev['VLV-O'].auto()", "Release an override (null at priority 8)",
         "release_ovr() releases priorities 1 and 8.", "manual"),
        ("await dev['ZN-T'].sim(23.5)", "Simulate an input", "Sets outOfService to True, then writes the value.",
         "out of service force"),
        ("await dev['ZN-T'].release('auto')", "Stop simulating an input",
         "Sets outOfService back to False.", "out of service"),
        ("await dev['VLV-O'].priority()", "Priority array of a point",
         "priority(8) gives only the value at priority 8."),
        ("await dev['VLV-O'].default(75)", "Write the relinquish default of a point"),
        ("dev.find_overrides()", "Look for overrides on all the points",
         "Runs in the background. Progress: dev.find_overrides_progress()\n"
         "Result: dev.properties.points_overridden", "manual"),
        ("dev.release_all_overrides()", "Release ALL the overrides of a device",
         "Writes null at priorities 1 and 8 of every overridden point, in the background.",
         "manual auto"),
        ("dev['ZN-T'].update_description('Zone temperature')", "Write the description of a point",
         _BACKGROUND, "text name"),
    ],
    "Recurring tasks (run a function every N seconds)": [
        ("async def my_task(): await dev['ZN-SP'].write(await dev['OAT'].value + 2)",
         "1. Write the function to repeat",
         "All the steps, one line at a time:\n"
         "  async def my_task(): await dev['ZN-SP'].write(await dev['OAT'].value + 2)\n"
         "  await my_task()\n"
         "  from BAC0.tasks.RecurringTask import RecurringTask\n"
         "  task = RecurringTask(my_task, delay=60, name='my_task')\n"
         "  task.start()\n"
         "Use async def, with await for each read or write: a def or a lambda can't talk to devices.\n"
         "Several actions: separate them with ; or write the function in a file (see below).",
         "create periodic loop repeat schedule automatic"),
        ("await my_task()", "2. Try it once",
         "Errors show here in Results. Once in a task, they are only in the BAC0 log.", "test run"),
        ("from BAC0.tasks.RecurringTask import RecurringTask", "3. Import RecurringTask (once)"),
        ("task = RecurringTask(my_task, delay=60, name='my_task')", "4. Create the task",
         "my_task without (): the task calls it. delay is the seconds between two runs, 5 or more\n"
         "(for less: minimum_delay=1). name is what the Tasks box shows: use a different one for\n"
         "each task. Starting a task replaces the running one with the same name.", "create periodic loop repeat"),
        ("task.start()", "5. Start it",
         "The first run is immediate. The Tasks box counts the runs. After an error, the task goes on:\n"
         "look at the BAC0 log. All the tasks stop when BAC0 disconnects.", "run begin"),
        ("task.stop()", "Stop a task", "task.start() starts it again.", "cancel end remove"),
        ("[each.stop() for each in list(bacnet.tasks) if each.name == 'my_task']",
         "Stop tasks by name",
         "When you don't have the variable anymore, ex. task is now another task.\n"
         "Don't stop the tasks of BAC0 (ping, cleanup).", "cancel end remove"),
        ("task = RecurringTask((my_task, dev), delay=60, name='my_task')",
         "Give an argument to the function",
         "A tuple: function, argument. Only one: for several, give a list or a dict.\n"
         "The function receives it: async def my_task(device): await device['ZN-SP'].write(22)",
         "parameter"),
        ("from mytasks import my_task", "Use a longer function, written in a file",
         "Here mytasks.py, in the current folder (start with python -m BAC0: the bac0 command doesn't\n"
         "look there) or next to your script. The function doesn't know dev or bacnet: give them as\n"
         "argument (see above). After a change in the file, restart Python.", "script import def"),
        ("async def my_task(): bacnet.log(f\"OAT is {await dev['OAT'].value}\", level='info')",
         "Write a message in the BAC0 log from a task",
         "print() doesn't show while the dashboard runs.", "print message"),
        ("bacnet.tasks", "List of the tasks, with their last and next run", "", "show"),
    ],
    "Requests without a device": [
        ("await bacnet.read('2:5 analogInput 1 presentValue')", "Read one property",
         _READ_FORMAT + "\nAddress: '2:5', '192.168.1.20' or '192.168.1.20:47809'", "raw rp"),
        ("await bacnet.readMultiple('2:5 analogInput 1 presentValue units')",
         "Read several properties in one request",
         "All the properties: '2:5 analogInput 1 all'\n"
         "Several objects: '2:5 analogInput:1 presentValue analogValue:2 presentValue'", "raw rpm"),
        ("await bacnet._write('2:5 analogValue 1 presentValue 100 - 8')", "Write one property",
         "Request: 'address objectType instance property value [index] [- priority]'\n"
         "Don't forget the - before the priority: without it, 8 is an array index.\n"
         "null as value releases the priority. The value can't contain spaces.", "raw wp set"),
        ("await bacnet.read_priority_array('2:5', 'analogValue', 1)", "Read a priority array"),
        ("await bacnet.sim('2:5 analogInput 1 presentValue 21.5')", "Simulate an input",
         "", "out of service"),
        ("await bacnet.release('2:5 analogInput 1 outOfService False')", "Stop simulating an input",
         "", "out of service"),
    ],
    "Change of value (COV)": [
        ("await dev['ZN-T'].subscribe_cov(lifetime=900)", "Subscribe to a point",
         "The values received go to the point and its history. lifetime is in seconds.\n"
         "Options: confirmed=False, callback=a function called with property_identifier\n"
         "and property_value.", "notification"),
        ("await dev['ZN-T'].cancel_cov()", "Cancel the subscription of a point", "", "unsubscribe stop"),
        ("bacnet.cov_tasks", "Subscriptions running, with their id", "", "list"),
        ("bacnet.cancel_cov(3)", "Cancel a subscription by its id", "", "unsubscribe stop"),
    ],
    "Histories and backups": [
        ("dev['ZN-T'].history", "History of a point",
         "Values read by BAC0 since the start (pandas Series, or a dict without pandas).", "trend"),
        ("dev[['ZN-T', 'ZN-SP']]", "Histories of several points in one table", "Needs pandas.",
         "dataframe trend"),
        ("dev['ZN-T'].clear_history()", "Empty the history of a point",
         "All the points: dev.clear_histories()"),
        ("dev.trendlogs", "TrendLog objects of the device", "", "history"),
        ("await dev['TL-ZN-T'].history", "Read the records of a TrendLog",
         "No parentheses. TL-ZN-T is the name of a trendLog object of the device.\n"
         "To plot it: click it, after the points in the Points box, or plot(dev['TL-ZN-T']).", "trend buffer plot"),
        ("await dev.save()", "Save the device and its histories to files",
         "Needs pandas. Another name: await dev.save(filename='before-changes')", "backup sql database"),
        ("dev = BAC0.load('Device_5005')", "Open a saved device, without network",
         "Then: await dev.connect()", "backup offline database"),
    ],
    "Schedules, time, maintenance": [
        ("schedule = await bacnet.read_weeklySchedule('2:5', 1)", "Read a weekly schedule",
         "Device address, instance of the schedule. Gives a dict that can be changed and written back.",
         "calendar"),
        ("bacnet.write_weeklySchedule('2:5', 1, schedule)", "Write a weekly schedule",
         "schedule is a dict like bacnet.schedule_example_analog.\n"
         "Doesn't wait for the answer: read it back to confirm.", "calendar"),
        ("bacnet.time_sync('2:5')", "Send the time of this computer to a device",
         "Without address: local broadcast. 'global': all the networks. UTC=True sends UTC.",
         "clock date"),
        ("bacnet.reinitialize(address='2:5', password='secret', state='warmstart')",
         "Restart a device (warmstart or coldstart)", "The controller restarts!", "reboot reset"),
    ],
}

ENTRIES: t.List[HelpEntry] = [
    HelpEntry(topic, *entry) for topic, entries in _TOPICS.items() for entry in entries
]


def search(text: str = "") -> t.List[HelpEntry]:
    """Entries that contain every word of text (any case); all of them without text."""
    words = text.lower().split()
    return [
        entry
        for entry in ENTRIES
        if all(
            word in f"{entry.topic} {entry.command} {entry.summary} {entry.keywords}".lower()
            for word in words
        )
    ]

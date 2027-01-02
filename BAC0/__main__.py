#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# Copyright (C) 2015 by Christian Tremblay, P.Eng <christian.tremblay@servisys.com>
# Licensed under LGPLv3, see file LICENSE in this source tree.
#
"""
python -m BAC0 (or the ``bac0`` command): start BAC0 and open the dashboard.

    python -m BAC0                          # connection from BAC0_* / .env
    python -m BAC0 --ip 192.168.1.10/24     # options win over the environment
    python -m BAC0 --no-discover            # don't look for devices when it opens

Ctrl+Q (or quit()) leaves the dashboard, disconnects BAC0 and ends the program.
"""

import argparse
import asyncio
import sys
import typing as t

# start() argument -> command line option (argparse dest)
START_OPTIONS = {
    "ip": "ip",
    "port": "port",
    "mask": "mask",
    "bbmdAddress": "bbmd_address",
    "bbmdTTL": "bbmd_ttl",
    "bdtable": "bdtable",
    "deviceId": "device_id",
    "localObjName": "name",
}


def parse_args(argv: t.Optional[t.Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m BAC0",
        description=(
            "Start BAC0 and open the terminal dashboard. Options not given are read "
            "from the BAC0_* environment variables (or a .env file), then defaults."
        ),
    )
    parser.add_argument("--ip", help="ex. 192.168.1.10/24 or 192.168.1.10/24:47809 (BAC0_IP)")
    parser.add_argument("--port", type=int, help="UDP port, default 47808 (BAC0_PORT)")
    parser.add_argument("--mask", type=int, help="subnet mask length, ex. 24 (BAC0_MASK)")
    parser.add_argument(
        "--bbmd-address",
        help="register as foreign device to this BBMD, ex. 192.168.1.2:47808 (BAC0_BBMD_ADDRESS)",
    )
    parser.add_argument("--bbmd-ttl", type=int, help="foreign device TTL in seconds (BAC0_BBMD_TTL)")
    parser.add_argument(
        "--bdtable",
        type=lambda value: [item.strip() for item in value.split(",") if item.strip()],
        help="act as BBMD with this table, comma-separated (BAC0_BDTABLE)",
    )
    parser.add_argument("--device-id", type=int, help="device instance of BAC0 (BAC0_DEVICEID)")
    parser.add_argument("--name", help="object name of BAC0 (BAC0_OBJECTNAME)")
    parser.add_argument(
        "--refresh", type=float, default=1.0, help="seconds between box refreshes (default 1)"
    )
    parser.add_argument(
        "--no-discover",
        dest="discover",
        action="store_false",
        help="don't look for the devices of the network when the dashboard opens",
    )
    parser.add_argument("--version", action="store_true", help="print the BAC0 version and exit")
    return parser.parse_args(argv)


def start_kwargs(args: argparse.Namespace) -> t.Dict[str, t.Any]:
    """Arguments for BAC0.start(): only the options given, so the environment fills the rest."""
    return {
        arg: getattr(args, dest)
        for arg, dest in START_OPTIONS.items()
        if getattr(args, dest) is not None
    }


async def main(args: argparse.Namespace) -> None:
    import BAC0

    async with BAC0.start(**start_kwargs(args)) as bacnet:
        await BAC0.dashboard(bacnet, {}, refresh=args.refresh, discover=args.discover)


def run(argv: t.Optional[t.Sequence[str]] = None) -> int:
    """Entry point of python -m BAC0 and of the bac0 command."""
    args = parse_args(argv)
    if args.version:
        from BAC0.infos import __version__

        print(f"BAC0 {__version__}")
        return 0

    from BAC0.scripts.Dashboard import INSTALL_HINT, TEXTUAL

    if not TEXTUAL:
        print(INSTALL_HINT, file=sys.stderr)
        return 1
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(run())

#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
python -m BAC0: command line options and start -> dashboard -> disconnect.
"""
import os
import sys

import pytest

import BAC0
from BAC0 import __main__ as cli
from BAC0.scripts import Dashboard


def _ip() -> str:
    ip = os.getenv("BAC0_TEST_IP")
    if ip:
        return ip
    if sys.platform == "darwin":
        from BAC0.core.functions.GetIPAddr import HostIP

        return HostIP().ip_address_subnet
    return "127.0.0.1/24"


def test_only_given_options_are_passed():
    """Options not given are left out, so start() reads them from the environment."""
    args = cli.parse_args([])
    assert cli.start_kwargs(args) == {}

    args = cli.parse_args(
        [
            "--ip", "192.168.1.10/24",
            "--port", "47809",
            "--bbmd-address", "192.168.1.2:47808",
            "--bbmd-ttl", "900",
            "--bdtable", "192.168.1.2/24, 10.0.0.1/24",
            "--device-id", "3056",
            "--name", "BAC0-Site-A",
            "--refresh", "2",
        ]
    )
    assert cli.start_kwargs(args) == {
        "ip": "192.168.1.10/24",
        "port": 47809,
        "bbmdAddress": "192.168.1.2:47808",
        "bbmdTTL": 900,
        "bdtable": ["192.168.1.2/24", "10.0.0.1/24"],
        "deviceId": 3056,
        "localObjName": "BAC0-Site-A",
    }
    assert args.refresh == 2.0
    # The dashboard discovers the devices by default
    assert args.discover is True
    assert cli.parse_args(["--no-discover"]).discover is False


def test_version(capsys):
    assert cli.run(["--version"]) == 0
    assert BAC0.version in capsys.readouterr().out


def test_without_textual(monkeypatch, capsys):
    monkeypatch.setattr(Dashboard, "TEXTUAL", False)
    assert cli.run([]) == 1
    assert "BAC0[tui]" in capsys.readouterr().err


@pytest.mark.asyncio(loop_scope="session")
async def test_main_starts_bac0_and_opens_dashboard(monkeypatch):
    opened = {}

    async def fake_dashboard(bacnet, namespace=None, *, refresh=1.0, discover=True):
        opened["bacnet"] = bacnet
        opened["started"] = bacnet._initialized
        opened["refresh"] = refresh
        opened["discover"] = discover

    monkeypatch.setattr(BAC0, "dashboard", fake_dashboard)
    args = cli.parse_args(["--ip", _ip(), "--port", "47823", "--name", "cli_test", "--refresh", "0.5", "--no-discover"])
    await cli.main(args)

    assert opened["started"] is True
    assert opened["bacnet"].localObjName == "cli_test"
    assert opened["refresh"] == 0.5
    assert opened["discover"] is False
    # Leaving the dashboard disconnects BAC0
    assert opened["bacnet"]._initialized is False

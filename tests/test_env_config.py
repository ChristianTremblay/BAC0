#!/usr/bin/env python
# -*- coding utf-8 -*-

"""
Test reading connect() arguments from environment variables
"""
import pytest

from BAC0.core.utils.env import CONNECT_ENV_VARS, connect_args_from_env


@pytest.fixture
def clean_env(monkeypatch):
    for var, _ in CONNECT_ENV_VARS.values():
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


def test_values_read_and_converted(clean_env):
    clean_env.setenv("BAC0_IP", "10.0.0.5/24")
    clean_env.setenv("BAC0_PORT", "47809")
    clean_env.setenv("BAC0_BBMD_TTL", "900")
    clean_env.setenv("BAC0_BDTABLE", "192.168.1.1/24, 10.0.0.1/24,")
    clean_env.setenv("BAC0_DEVICEID", "3056")
    args, used = connect_args_from_env(ip=None, port=None, bbmdTTL=None, bdtable=None, deviceId=None)
    assert args["ip"] == "10.0.0.5/24"
    assert args["port"] == 47809
    assert args["bbmdTTL"] == 900
    assert args["bdtable"] == ["192.168.1.1/24", "10.0.0.1/24"]
    assert args["deviceId"] == 3056
    assert used["port"] == "BAC0_PORT"


def test_given_argument_wins(clean_env):
    clean_env.setenv("BAC0_IP", "10.0.0.5/24")
    args, used = connect_args_from_env(ip="192.168.0.2/24")
    assert args["ip"] == "192.168.0.2/24"
    assert "ip" not in used


def test_empty_and_missing_ignored(clean_env):
    clean_env.setenv("BAC0_MASK", "  ")
    args, used = connect_args_from_env(mask=None)
    assert args["mask"] is None
    assert used == {}


def test_invalid_value(clean_env):
    clean_env.setenv("BAC0_PORT", "abc")
    with pytest.raises(ValueError, match="BAC0_PORT"):
        connect_args_from_env(port=None)

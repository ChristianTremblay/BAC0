#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# Copyright (C) 2015 by Christian Tremblay, P.Eng <christian.tremblay@servisys.com>
# Licensed under LGPLv3, see file LICENSE in this source tree.
#
"""
env.py - Read BAC0.connect() arguments from environment variables.

BAC0 loads a .env file from the current working directory at import, so
these variables can live there. An argument passed to connect() always
wins over the environment.

    BAC0_IP=192.168.1.10/24          (same format as the ip argument)
    BAC0_PORT=47808
    BAC0_MASK=24
    BAC0_BBMD_ADDRESS=192.168.1.1:47808
    BAC0_BBMD_TTL=900
    BAC0_BDTABLE=192.168.1.1/24,10.0.0.1/24   (comma-separated)
    BAC0_DEVICEID=3056
    BAC0_OBJECTNAME=BAC0
"""

import os
import typing as t


def _to_list(value: str) -> t.List[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


# argument name -> (environment variable, converter)
CONNECT_ENV_VARS: t.Dict[str, t.Tuple[str, t.Callable[[str], t.Any]]] = {
    "ip": ("BAC0_IP", str),
    "port": ("BAC0_PORT", int),
    "mask": ("BAC0_MASK", int),
    "bbmdAddress": ("BAC0_BBMD_ADDRESS", str),
    "bbmdTTL": ("BAC0_BBMD_TTL", int),
    "bdtable": ("BAC0_BDTABLE", _to_list),
    "deviceId": ("BAC0_DEVICEID", int),
    "localObjName": ("BAC0_OBJECTNAME", str),
}


def connect_args_from_env(
    **given: t.Any,
) -> t.Tuple[t.Dict[str, t.Any], t.Dict[str, str]]:
    """
    Fill the arguments that are None with values from the environment.

    Returns the updated arguments, and a dict {argument: env var name} of
    the ones that were taken from the environment (for logging).
    Raises ValueError if a variable can't be converted (ex. BAC0_PORT=abc).
    """
    result = dict(given)
    used: t.Dict[str, str] = {}
    for arg, (var, convert) in CONNECT_ENV_VARS.items():
        if result.get(arg) is not None:
            continue
        raw = os.getenv(var)
        if raw is None or raw.strip() == "":
            continue
        try:
            result[arg] = convert(raw.strip())
        except ValueError as error:
            raise ValueError(f"Invalid value for {var} ({raw!r}): {error}") from error
        used[arg] = var
    return result, used

#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# Copyright (C) 2015 by Christian Tremblay, P.Eng <christian.tremblay@servisys.com>
# Licensed under LGPLv3, see file LICENSE in this source tree.
#
"""
DashboardComplete.py - Tab completion of the dashboard command line (no Textual here).

Completes variables, attributes (``dev.po``) and names in brackets (``dev['ZN-``,
also dict keys). What is typed is never evaluated: objects are looked up without
running properties or ``__getitem__``, which could read the network.
"""

import ast
import builtins
import inspect
import os
import re
import typing as t

from ..core.devices.Device import Device
from . import DashboardHelp

# Private names worth showing without typing the underscore first (ex. _discover)
_DOCUMENTED = {
    name for entry in DashboardHelp.ENTRIES for name in re.findall(r"\.(_\w+)\(", entry.command)
}

_ITEM = r"\[\s*(?:'[^']*'|\"[^\"]*\"|\d+)\s*\]"
_CHAIN = rf"(?<![\w.\])])[^\W\d]\w*(?:\.\w+|{_ITEM})*"
_IN_BRACKETS = re.compile(
    rf"(?P<chain>{_CHAIN})\[\s*(?P<list>\[\s*(?:(?:'[^']*'|\"[^\"]*\")\s*,\s*)*)?$"
)
_ATTRIBUTE = re.compile(rf"(?P<chain>{_CHAIN})\.(?P<word>\w*)$")
# Not right after a closed string or bracket: a name can't start there
_NAME = re.compile(r"(?<![\w.'\")\]}])(?P<word>(?:[^\W\d]\w*)?)$")


class Completion(t.NamedTuple):
    start: int  # what is typed from here to the cursor gets replaced
    names: t.List[str]  # names to choose from
    closing: str = ""  # added after a complete name, ex. ']


def _open_string(text: str) -> t.Optional[int]:
    """Position of the quote of the string not closed at the end of text."""
    start = None
    index = 0
    while index < len(text):
        char = text[index]
        if start is None:
            if char in "'\"":
                start = index
        elif char == "\\":
            index += 1
        elif char == text[start]:
            start = None
        index += 1
    return start


def _items(obj: t.Any) -> t.Dict[t.Any, t.Any]:
    """What obj['name'] can give: points and trendLogs of a device, or a dict."""
    if isinstance(obj, Device):
        trends = [trend for _, trend in (getattr(obj, "_list_of_trendlogs", None) or {}).values()]
        items = {trend.properties.object_name: trend for trend in trends}
        items.update({point.properties.name: point for point in obj.points})
        return items
    if type(obj) is dict:
        return obj
    if isinstance(obj, (list, tuple)):
        return dict(enumerate(obj))
    return {}


def _lookup(chain: str, namespace: t.Mapping[str, t.Any]) -> t.Any:
    """Object of a chain like dev['ZN-T'].properties. LookupError if not known."""

    def visit(node: ast.AST) -> t.Any:
        if isinstance(node, ast.Name):
            return namespace[node.id]
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            return _items(visit(node.value))[node.slice.value]
        if isinstance(node, ast.Attribute):
            try:
                value = inspect.getattr_static(visit(node.value), node.attr)
            except AttributeError:
                raise LookupError(node.attr) from None
            if inspect.isdatadescriptor(value):  # a property: its value is not known
                raise LookupError(node.attr)
            return value
        raise LookupError(chain)

    return visit(ast.parse(chain, mode="eval").body)


def _match(word: str, names: t.Iterable[str]) -> t.List[str]:
    """Names that start with word (any case), or else that contain it."""
    ordered = sorted(set(names), key=lambda name: (name.startswith("_"), name.lower()))
    lower = word.lower()
    return [n for n in ordered if n.lower().startswith(lower)] or [
        n for n in ordered if lower in n.lower()
    ]


def _visible(word: str, names: t.Iterable[str]) -> t.List[str]:
    if word.startswith("_"):
        return list(names)
    return [name for name in names if not name.startswith("_") or name in _DOCUMENTED]


def complete(text: str, namespace: t.Mapping[str, t.Any]) -> Completion:
    """Completions at the end of text (the command line up to the cursor)."""
    nothing = Completion(len(text), [])
    try:
        quote = _open_string(text)
        if quote is not None:
            match = _IN_BRACKETS.search(text[:quote])
            if match is None:  # text in a string, ex. a request
                return nothing
            word = text[quote + 1 :]
            names = [
                name
                for name in _items(_lookup(match["chain"], namespace))
                # a name with a quote or a backslash would need escaping
                if isinstance(name, str) and text[quote] not in name and "\\" not in name
            ]
            return Completion(
                quote + 1, _match(word, names), text[quote] + ("" if match["list"] else "]")
            )
        match = _ATTRIBUTE.search(text)
        if match is not None:
            names = dir(_lookup(match["chain"], namespace))
        else:
            match = _NAME.search(text)
            if match is None:
                return nothing
            names = list(namespace)
            if match["word"]:
                names += ["await", *dir(builtins)]
        word = match["word"]
        return Completion(len(text) - len(word), _match(word, _visible(word, names)))
    except (LookupError, SyntaxError, TypeError):
        return nothing


def common_prefix(names: t.Sequence[str]) -> str:
    return os.path.commonprefix(list(names))

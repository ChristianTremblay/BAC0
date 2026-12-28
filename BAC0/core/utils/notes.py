# -*- coding: utf-8 -*-
"""
Notes and logger decorator to be used on class
This will add a "notes" object to the class and will allow
logging feature at the same time.
Goal is to be able to access quickly to important informations for
the web interface.
"""

import logging
import os
import sys
import typing as t

# --- standard Python modules ---
from collections import namedtuple
from datetime import datetime
from logging import Logger
from os.path import expanduser, join

# --- 3rd party modules ---
from ...core.utils.lookfordependency import rich_if_available, pandas_if_available
from weakref import WeakSet  # Avoid lingering refs to loggers
from logging.handlers import RotatingFileHandler  # Safer file logging

RICH, rich = rich_if_available()
if RICH:
    from rich.logging import RichHandler
    from rich.console import Console  # Use Console bound to desired stream
    from rich.highlighter import ReprHighlighter
    from rich.theme import Theme

    class BACnetHighlighter(ReprHighlighter):
        """
        rich's default highlighting (numbers, IP addresses, strings...) plus
        BACnet object identifiers: analogInput:1, analog-input:1, device,5004.
        """

        highlights = ReprHighlighter.highlights + [
            r"(?P<bacnet_object>\b[a-z]+(?:-[a-z]+|[A-Z][a-z]+)*[:,]\d+\b)",
        ]

    BAC0_THEME = Theme({"repr.bacnet_object": "bold cyan"})

    # One console per stream, shared by every BAC0 logger (and by tables
    # printed by BAC0), so output is not interleaved by competing consoles.
    STDOUT_CONSOLE = Console(file=sys.stdout, theme=BAC0_THEME)
    STDERR_CONSOLE = Console(file=sys.stderr, theme=BAC0_THEME)

    class BAC0RichHandler(RichHandler):
        """
        RichHandler that can print a rich renderable instead of the message:
        log with ``extra={"rich": renderable}``. The text message still goes to
        the other handlers (file, plain console), and levels apply as usual.
        """

        def emit(self, record: logging.LogRecord) -> None:
            renderable = getattr(record, "rich", None)
            if renderable is None:
                super().emit(record)
                return
            try:
                self.console.print(renderable)
            except Exception:
                self.handleError(record)

    def _rich_handler(console: "Console") -> logging.Handler:
        handler = BAC0RichHandler(
            console=console,
            log_time_format="%H:%M:%S",
            omit_repeated_times=True,
            rich_tracebacks=True,
            markup=False,
            highlighter=BACnetHighlighter(),
        )
        # RichHandler draws time, level and caller itself: message only.
        handler.setFormatter(logging.Formatter("{message}", style="{"))
        return handler

# Consistent handler names
FILE_HANDLER_NAME = "file_handler"
STDERR_HANDLER_NAME = "stderr"
STDOUT_HANDLER_NAME = "stdout"

_PANDAS, pd, _, _ = pandas_if_available()


class LogList:
    # Keep weak references to avoid memory leaks/duplicates on reloads
    LOGGERS: t.MutableSet[Logger] = WeakSet()


def convert_level(level):
    if level is None:
        return None
    # Accept ints directly
    if isinstance(level, int):
        return level
    # Accept strings and common aliases
    if isinstance(level, str):
        lv = level.strip().lower()
        aliases = {
            "debug": logging.DEBUG,
            "info": logging.INFO,
            "warning": logging.WARNING,
            "warn": logging.WARNING,
            "error": logging.ERROR,
            "critical": logging.CRITICAL,
            "fatal": logging.CRITICAL,
        }
        if lv in aliases:
            return aliases[lv]
    raise ValueError(
        "Wrong log level, use one of: debug, info, warning|warn, error, critical|fatal or an int"
    )


def update_log_level(
    level=None,
    *,
    log_file=None,
    stderr=None,
    stdout=None,
    logger=None,
    propagate=None,
    log_this=True,
):
    """
    Typical usage ::
        # Silence (use CRITICAL so not much messages will be sent)
        BAC0.log_level('silence')
        # Verbose
        BAC0.log_level('info')
        # Default, Info on console....but Warning in file
        BAC0.log_level(file='warning', stdout='info', stderr='critical')
        # Debug in file and console... this is a bad idea as the console will be filled
        BAC0.log_level(file='debug', stdout='debug', stderr='critical')

        # Preferably, debug in the file, keep console limited to info
        BAC0.log_level('debug')
        # OR
        BAC0.log_level(file='debug', stdout='info', stderr='critical')
        # Additionally, control the logger level (not just handlers) and propagation:
        # Set logger level for all BAC0 loggers
        BAC0.log_level(logger='warning')
        # Disable propagation to the root logger (useful in Docker)
        BAC0.log_level(propagate=False)

    Giving only one parameter will set file and console to the same level.
    I tend to keep stderr CRITICAL

    """
    update_log_file_lvl = False
    update_stderr_lvl = False
    update_stdout_lvl = False
    update_logger_lvl = False
    logger_lvl = None

    if level:
        logging.getLogger("BAC0_Root.BAC0.scripts.Base.Base").disabled = False
        if level.lower() == "silence":
            log_file_lvl = logging.CRITICAL
            stderr_lvl = logging.CRITICAL
            stdout_lvl = logging.CRITICAL
            logger_lvl = logging.CRITICAL
            update_log_file_lvl = True
            update_stderr_lvl = True
            update_stdout_lvl = True
            update_logger_lvl = True
            logging.getLogger("BAC0_Root.BAC0.scripts.Base.Base").disabled = True
        elif level.lower() == "default":
            log_file_lvl = logging.WARNING
            stderr_lvl = logging.CRITICAL
            stdout_lvl = logging.INFO
            logger_lvl = logging.INFO
            update_log_file_lvl = True
            update_stderr_lvl = True
            update_stdout_lvl = True
            update_logger_lvl = True
        elif level.lower() == "debug":
            log_file_lvl = logging.DEBUG
            stdout_lvl = logging.INFO
            logger_lvl = logging.DEBUG
            update_log_file_lvl = True
            update_stdout_lvl = True
            update_logger_lvl = True
        else:
            level = convert_level(level)
            log_file_lvl = level
            stdout_lvl = level
            logger_lvl = level
            update_log_file_lvl = True
            update_stdout_lvl = True
            update_logger_lvl = True

    else:
        if log_file:
            log_file_lvl = convert_level(log_file)
            update_log_file_lvl = True
        if stderr:
            stderr_lvl = convert_level(stderr)
            update_stderr_lvl = True
        if stdout:
            stdout_lvl = convert_level(stdout)
            update_stdout_lvl = True
        if logger:
            logger_lvl = convert_level(logger)
            update_logger_lvl = True

    # Choose Base as logger for this task
    if log_this:
        BAC0_logger = logging.getLogger("BAC0_Root.BAC0.scripts.Base.Base")

    for each in LogList.LOGGERS:
        if update_logger_lvl:
            if logger_lvl is not None:
                each.setLevel(logger_lvl)
                if log_this:
                    BAC0_logger.warning(
                        "Changed logger level of %s to %s",
                        each.name,
                        logging.getLevelName(logger_lvl),
                    )
            elif log_this:
                BAC0_logger.warning(
                    "Requested logger level change for %s but level was None", each.name
                )
        if propagate is not None:
            each.propagate = bool(propagate)
            if log_this:
                BAC0_logger.warning(
                    "Set propagate=%s for %s", each.propagate, each.name
                )
        for handler in each.handlers:
            if update_log_file_lvl and handler.get_name() == FILE_HANDLER_NAME:
                handler.setLevel(log_file_lvl)
                if log_this:
                    BAC0_logger.warning(
                        "Changed handler 'file' level to %s",
                        logging.getLevelName(log_file_lvl),
                    )
            elif update_stdout_lvl and handler.get_name() == STDOUT_HANDLER_NAME:
                handler.setLevel(stdout_lvl)
                if log_this:
                    BAC0_logger.warning(
                        "Changed handler 'stdout' level to %s",
                        logging.getLevelName(stdout_lvl),
                    )
            elif update_stderr_lvl and handler.get_name() == STDERR_HANDLER_NAME:
                handler.setLevel(stderr_lvl)
                if log_this:
                    BAC0_logger.warning(
                        "Changed handler 'stderr' level to %s",
                        logging.getLevelName(stderr_lvl),
                    )


def note_and_log(cls):
    """
    This will be used as a decorator on class to activate
    logging and store messages in the variable cls._notes
    This will allow quick access to events in the web app.
    A note can be added to cls._notes without logging if passing
    the argument log=false to function note()
    Something can be logged without addind a note using function log()
    """
    if hasattr(cls, "DEBUG_LEVEL"):
        if cls.DEBUG_LEVEL == "debug":
            file_level = logging.DEBUG
            console_level = logging.DEBUG
        elif cls.DEBUG_LEVEL == "info":
            file_level = logging.INFO
            console_level = logging.INFO
    else:
        file_level = logging.WARNING
        console_level = logging.INFO
    # Notes object
    cls._notes = namedtuple("_notes", ["timestamp", "notes"])
    cls._notes.timestamp = []
    cls._notes.notes = []

    # Defining log object
    cls.logname = f"{cls.__module__} | {cls.__name__}"
    cls._log = logging.getLogger(f"BAC0_Root.{cls.__module__}.{cls.__name__}")

    # Set level to debug so filter is done by handler
    cls._log.setLevel(logging.DEBUG)
    # Default to no propagation to avoid duplicate logs (e.g., in Docker)
    cls._log.propagate = False

    # Console Handler
    # Plain-text format (file, and console without rich). The logger name and
    # caller location replace the old "module | class | module" message prefix.
    formatter = logging.Formatter(
        "{asctime} - {levelname:<8}| {name} | {module}:{lineno} | {message}",
        style="{",
    )
    if RICH:
        ch: logging.Handler = _rich_handler(STDERR_CONSOLE)
        ch2: logging.Handler = _rich_handler(STDOUT_CONSOLE)
    else:
        ch = logging.StreamHandler(sys.stderr)
        ch2 = logging.StreamHandler(sys.stdout)
        ch.setFormatter(formatter)
        ch2.setFormatter(formatter)

    ch.set_name(STDERR_HANDLER_NAME)
    ch.setLevel(logging.CRITICAL)
    ch2.set_name(STDOUT_HANDLER_NAME)
    ch2.setLevel(console_level)

    # File Handler (rotating, UTF-8, delayed open)
    _PERMISSION_TO_WRITE = True
    logUserPath = expanduser("~")
    logSaveFilePath = join(logUserPath, ".BAC0")

    logFile = join(logSaveFilePath, "BAC0.log")
    try:
        if not os.path.exists(logSaveFilePath):
            os.makedirs(logSaveFilePath)
        fh = RotatingFileHandler(
            logFile, maxBytes=5_000_000, backupCount=3, encoding="utf-8", delay=True
        )
        fh.set_name(FILE_HANDLER_NAME)
        fh.setLevel(file_level)
        fh.setFormatter(formatter)
    except OSError:
        _PERMISSION_TO_WRITE = False

    # Add handlers the first time only...
    if not len(cls._log.handlers):
        if _PERMISSION_TO_WRITE:
            cls._log.addHandler(fh)
        cls._log.addHandler(ch)
        cls._log.addHandler(ch2)

    # Track logger without preventing GC
    LogList.LOGGERS.add(cls._log)

    def log_title(self, title, args=None, width=35):
        cls._log.debug("")
        cls._log.debug("#" * width)
        cls._log.debug(f"# {title}")
        cls._log.debug("#" * width)
        if args:
            cls._log.debug(f"{args!r}")
            cls._log.debug("#" * 35)

    def log_subtitle(self, subtitle, args=None, width=35):
        cls._log.debug("")
        cls._log.debug("=" * width)
        cls._log.debug(f"{subtitle}")
        cls._log.debug("=" * width)
        if args:
            cls._log.debug(f"{args!r}")
            cls._log.debug("=" * width)

    def log(
        self,
        note,
        *,
        level: t.Union[str, int] = logging.DEBUG,
        rich=None,
        _stacklevel=2,
    ):
        """
        Add a log entry...no note

        :param rich: optional rich renderable shown on a rich console in place
            of the text. The text is still used by the file and plain handlers.
        """
        if not note:
            raise ValueError("Provide something to log")
        if isinstance(level, str):
            level = convert_level(level)
        # stacklevel makes the record point at the caller of log()/note(),
        # not at this wrapper, so handlers show the real file and line.
        extra = {"rich": rich} if rich is not None else None
        cls._log.log(level, note, stacklevel=_stacklevel, extra=extra)

    def note(self, note, *, level=logging.INFO, log=True):
        """
        Add note to the object. By default, the note will also
        be logged
        :param note: (str) The note itself
        :param level: (logging.level)
        :param log: (boolean) Enable or disable logging of note
        """
        if not note:
            raise ValueError("Provide something to log")
        cls._notes.timestamp.append(datetime.now().astimezone())
        cls._notes.notes.append(f"{cls.logname} | {note}")
        if log:
            self.log(note, level=level, _stacklevel=3)

    @property
    def notes(self):
        """
        Retrieve notes list as a Pandas Series
        """
        if not _PANDAS:
            return dict(zip(self._notes.timestamp, self._notes.notes))
        return pd.Series(self._notes.notes, index=self._notes.timestamp)

    def clear_notes(self):
        """
        Clear notes object
        """
        cls._notes.timestamp = []
        cls._notes.notes = []

    # Add the functions to the decorated class
    cls.clear_notes = clear_notes
    cls.note = note
    cls.notes = notes
    cls.log = log
    cls.log_title = log_title
    cls.log_subtitle = log_subtitle
    return cls

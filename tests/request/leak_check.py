"""A leak check any test can import: no planted value in a log record or an exception.

Plant synthetic values where a credential or an account number would go, run the code
under test inside the check, and the check fails naming each value it found and where::

    from tests.request.leak_check import leak_check

    with leak_check(PLANTED_TOKEN, PLANTED_ACCOUNT_NUMBER) as check:
        client.do_something()
        check.inspect(obj)  # optional: an exception or any other object
    check.records  # the records captured, for presence assertions

While the block runs, the check sees every record of every logger at every level,
whatever levels or ``logging.disable`` the test or the caller set, after each logger's
filters. For each record it inspects the message template, each argument's ``str`` and
``repr``, and the text a plain ``logging.Formatter`` writes, traceback and stack included.
An exception leaving the block, or given to ``inspect``, is inspected with every exception
reached through its ``__cause__`` and ``__context__``, a suppressed context included: each
one's ``str`` and each of its ``args``' ``str`` and ``repr``. Any other object given to
``inspect`` has its ``str`` and ``repr`` inspected. The check also fails when it inspected
nothing: no record captured, and no exception or object inspected.

A clean exception leaving the block propagates as the same object, so pair the check with
``pytest.raises`` outside it::

    with pytest.raises(RequestRefusedError), leak_check(PLANTED_TOKEN):
        client.do_something()

or, with ``pytest.raises`` inside the block, pass ``excinfo.value`` to ``inspect``::

    with leak_check(PLANTED_TOKEN) as check:
        with pytest.raises(RequestRefusedError) as excinfo:
            client.do_something()
        check.inspect(excinfo.value)

Values are matched as case-sensitive substrings. Plant values made of letters, digits and
``-`` only, so their URL, JSON and form encodings equal them and an encoded copy can't slip
past the match. A logger created inside the block that doesn't propagate isn't captured.
It works the same in an async test: a plain ``with`` around ``await``s captures the records
of every task and thread while it is open. Run one check at a time: each restores the
logging state it found.
"""

import logging
import threading
from collections.abc import Iterator, Mapping
from types import TracebackType
from typing import Literal

_PLAIN = logging.Formatter("%(name)s %(levelname)s %(message)s")


def _parts(obj: object) -> Iterator[tuple[str, str]]:
    yield "str", str(obj)
    yield "repr", repr(obj)


def _chain(exc: BaseException) -> Iterator[tuple[BaseException, str]]:
    """Yield ``exc`` and every exception chained to it, each once, with its place."""
    seen: set[int] = set()
    pending: list[tuple[BaseException, str]] = [(exc, "raised")]
    while pending:
        current, place = pending.pop(0)
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield current, place
        if current.__cause__ is not None:
            pending.append((current.__cause__, f"cause of {place}"))
        if current.__context__ is not None:
            pending.append((current.__context__, f"context of {place}"))


class LeakCheck:
    """The check's context manager and handle; built by ``leak_check``.

    Attributes:
        planted: The values the check looks for.
    """

    def __init__(self, planted: tuple[str, ...]) -> None:
        """Hold the planted values; nothing is captured until the block is entered."""
        self.planted = planted
        self._findings: list[str] = []
        self._records: list[logging.LogRecord] = []
        self._inspected = 0
        self._lock = threading.Lock()
        self._handler = _CaptureHandler(self)
        self._handled: list[logging.Logger] = []
        self._levels: list[tuple[logging.Logger, int]] = []
        self._disable = logging.NOTSET

    @property
    def records(self) -> list[logging.LogRecord]:
        """The records captured in the block, in order; a copy, readable after the block."""
        with self._lock:
            return list(self._records)

    def inspect(self, obj: object) -> None:
        """Inspect an exception with its chain, or any other object's ``str`` and ``repr``.

        Args:
            obj: The exception or object to inspect.
        """
        with self._lock:
            self._inspected += 1
        if isinstance(obj, BaseException):
            self._inspect_exception(obj)
        else:
            for part, text in _parts(obj):
                self._look(text, f"{type(obj).__name__} {part}")

    def __enter__(self) -> "LeakCheck":
        """Lower every level to the lowest, clear ``logging.disable`` and start capturing."""
        manager = logging.root.manager
        loggers = [
            logger for logger in manager.loggerDict.values() if isinstance(logger, logging.Logger)
        ]
        self._disable = manager.disable
        self._levels = [(logging.root, logging.root.level)]
        self._levels += [(logger, logger.level) for logger in loggers]
        for logger, level in self._levels:
            if logger is logging.root or level > 1:
                logger.setLevel(1)
        logging.disable(logging.NOTSET)
        self._handled = [logging.root, *(logger for logger in loggers if not logger.propagate)]
        for logger in self._handled:
            logger.addHandler(self._handler)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> Literal[False]:
        """Restore the logging state, inspect a leaving exception, then fail on any finding.

        Returns:
            ``False``, so a leaving exception propagates as the same object.

        Raises:
            AssertionError: A planted value was found, or the check inspected nothing.
        """
        try:
            for logger in self._handled:
                logger.removeHandler(self._handler)
            for logger, level in self._levels:
                logger.setLevel(level)
        finally:
            logging.disable(self._disable)
        if exc is not None:
            self._inspected += 1
            self._inspect_exception(exc)
        if self._findings:
            found = "\n".join(f"- {finding}" for finding in self._findings)
            raise AssertionError(f"planted values found:\n{found}")
        if not self._records and not self._inspected:
            raise AssertionError("the leak check inspected nothing: no record, no exception")
        return False

    def _inspect_exception(self, exc: BaseException) -> None:
        for current, place in _chain(exc):
            where = f"{type(current).__name__} ({place})"
            self._look(str(current), f"{where} str")
            for i, arg in enumerate(current.args):
                for part, text in _parts(arg):
                    self._look(text, f"{where} args[{i}] {part}")

    def _inspect_record(self, record: logging.LogRecord) -> None:
        where = f"record of {record.name} at {record.levelname}"
        self._look(str(record.msg), f"{where} message")
        args = record.args
        items = args.items() if isinstance(args, Mapping) else enumerate(args or ())
        for key, arg in items:
            for part, text in _parts(arg):
                self._look(text, f"{where} argument {key} {part}")
        try:
            formatted = _PLAIN.format(record)
        except Exception as exc:
            with self._lock:
                self._findings.append(f"{where} can't be formatted: {type(exc).__name__}")
            return
        self._look(formatted, f"{where} formatted text")

    def _look(self, text: str, place: str) -> None:
        found = [f"{value!r} in {place}" for value in self.planted if value in text]
        if found:
            with self._lock:
                self._findings += found

    def _capture(self, record: logging.LogRecord) -> None:
        with self._lock:
            self._records.append(record)
        self._inspect_record(record)


class _CaptureHandler(logging.Handler):
    """Hands each record it gets to its check, at every level."""

    def __init__(self, check: LeakCheck) -> None:
        super().__init__(logging.NOTSET)
        self._check = check

    def emit(self, record: logging.LogRecord) -> None:
        self._check._capture(record)


def leak_check(*planted: str) -> LeakCheck:
    """Return a check that fails when a planted value appears in a record or an exception.

    Use it as ``with leak_check(*planted) as check:``; the module docstring says what it
    inspects and how to pair it with ``pytest.raises``.

    Args:
        *planted: The synthetic values to look for, each non-empty.

    Returns:
        The check, to enter with ``with``.

    Raises:
        ValueError: No value, or an empty one, was given.
    """
    if not planted:
        msg = "leak_check needs at least one planted value"
        raise ValueError(msg)
    if any(not value for value in planted):
        msg = "leak_check's planted values must be non-empty"
        raise ValueError(msg)
    return LeakCheck(planted)

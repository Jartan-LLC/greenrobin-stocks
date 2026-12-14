"""The caller date and time input rule: a day is a calendar day, an instant has a time zone.

A method that sends a caller's date or time to Robinhood passes it through one of two
checks first, before its own checks and before any request, so a refusal always comes
before anything is sent. It calls a check only on a value the caller gave: an optional
argument left as ``None`` is the method's to skip, since both checks refuse ``None``.
Neither check sends a request or reads the clock.

:func:`check_day` is for an argument that names a calendar day, such as the day of a
market's hours or an option's expiration date. It accepts a ``datetime.date`` or a
``str`` written ``YYYY-MM-DD`` in ASCII digits, with nothing around it, that names a day
that exists, and hands back the built-in ``datetime.date``. The method writes
:func:`day_text` of it into the request.

- A ``datetime`` raises the built-in ``TypeError``: the day it falls on depends on the
  time zone it is read in, so the caller passes its ``.date()`` or a string instead.
- Any other type, ``bool`` and ``int`` included, raises the built-in ``TypeError``
  naming the argument.
- A string in another form, or naming a day that doesn't exist, raises the built-in
  ``ValueError`` naming the argument.

:func:`check_instant` is for an argument that names a point in time, such as the
earliest update an order-history read covers. It hands back the text to send:

- A ``datetime`` with a time zone is converted to UTC and written
  ``YYYY-MM-DDTHH:MM:SSZ``, with its microseconds as six digits after the seconds
  (``.ffffff``) only when they aren't zero. One that falls outside the years 1 to 9999
  once in UTC raises the built-in ``ValueError``.
- A naive ``datetime`` raises the built-in ``TypeError``: the moment it names depends on
  the time zone it is read in.
- A ``datetime.date`` means midnight UTC that day, written ``YYYY-MM-DDT00:00:00Z``.
- A ``str`` is sent as given, surrounding whitespace removed, so a caller may pass any
  form Robinhood reads; an empty or blank string raises the built-in ``ValueError``.
- Any other type, ``bool`` and ``int`` included, raises the built-in ``TypeError``
  naming the argument.

A date in a response is read by :func:`parse_day` too, so the two day rules can't drift
apart. Timestamps in responses follow their own rule, in
:mod:`greenrobin_stocks._models.value_fields`.

>>> check_day("2026-11-20", "date")
datetime.date(2026, 11, 20)
>>> day_text(check_day(datetime.date(2026, 11, 20), "date"))
'2026-11-20'
>>> check_day(datetime.datetime(2026, 11, 20, 9, 30), "date")  # doctest: +ELLIPSIS
Traceback (most recent call last):
    ...
TypeError: date must be a datetime.date or a str written YYYY-MM-DD, not datetime; ...
>>> eastern = datetime.timezone(datetime.timedelta(hours=-5))
>>> check_instant(datetime.datetime(2026, 11, 20, 9, 30, tzinfo=eastern), "start_date")
'2026-11-20T14:30:00Z'
>>> check_instant(datetime.date(2026, 11, 20), "start_date")
'2026-11-20T00:00:00Z'
"""

import datetime
import re

_DAY_PATTERN = re.compile("([0-9]{4})-([0-9]{2})-([0-9]{2})")


def check_day(value: object, name: str) -> datetime.date:
    """Check one caller-supplied calendar day and return it as a ``datetime.date``.

    Args:
        value: The day the caller passed.
        name: The argument's name as the caller knows it, such as ``"expiration_date"``;
            every error message shows it.

    Returns:
        The built-in ``datetime.date`` of that day.

    Raises:
        TypeError: ``value`` is a ``datetime``, or any type other than ``datetime.date``
            and ``str``.
        ValueError: ``value`` is a string not written ``YYYY-MM-DD`` in ASCII digits, or
            naming a day that doesn't exist.

    Example:
        >>> check_day("2028-02-29", "date")
        datetime.date(2028, 2, 29)
        >>> check_day("2026-02-29", "date")
        Traceback (most recent call last):
            ...
        ValueError: date must be a calendar day written YYYY-MM-DD, not '2026-02-29'
    """
    if isinstance(value, datetime.datetime):
        msg = (
            f"{_day_type_message(name, value)}; the day a datetime falls on depends on its time "
            "zone, so pass its .date() or a string"
        )
        raise TypeError(msg)
    if isinstance(value, datetime.date):
        # The base class's own methods, so a subclass gives the built-in date of its day.
        return datetime.date.fromordinal(datetime.date.toordinal(value))
    if not isinstance(value, str):
        raise TypeError(_day_type_message(name, value))
    day = parse_day(value)
    if day is None:
        msg = f"{name} must be a calendar day written YYYY-MM-DD, not {str.__repr__(value)}"
        raise ValueError(msg)
    return day


def parse_day(text: str) -> datetime.date | None:
    """Read ``text`` as a day written ``YYYY-MM-DD``, the form a response date takes too.

    Args:
        text: The string to read.

    Returns:
        The day, or ``None`` when ``text`` isn't exactly ``YYYY-MM-DD`` in ASCII digits or
        names a day that doesn't exist.

    Example:
        >>> parse_day("2028-02-29")
        datetime.date(2028, 2, 29)
        >>> parse_day("2026-02-29") is None
        True
    """
    match = _DAY_PATTERN.fullmatch(text)
    if match is None:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return datetime.date(year, month, day)
    except ValueError:
        # date() refuses a day that doesn't exist, such as 2026-02-29.
        return None


def day_text(day: datetime.date) -> str:
    """Write a day as ``YYYY-MM-DD``, for a request.

    Args:
        day: A ``datetime.date``, such as one :func:`check_day` returned.

    Returns:
        The day, its year written with four digits.

    Example:
        >>> day_text(datetime.date(2026, 1, 2))
        '2026-01-02'
    """
    return datetime.date.isoformat(day)


def check_instant(value: object, name: str) -> str:
    """Check one caller-supplied point in time and return the text to send.

    Args:
        value: The time the caller passed.
        name: The argument's name as the caller knows it, such as ``"start_date"``;
            every error message shows it.

    Returns:
        For a ``datetime``, the UTC time written ``YYYY-MM-DDTHH:MM:SSZ``, with
        ``.ffffff`` after the seconds when its microseconds aren't zero; for a
        ``datetime.date``, midnight UTC that day in the same form; for a ``str``, the
        string with surrounding whitespace removed.

    Raises:
        TypeError: ``value`` is a naive ``datetime``, or any type other than
            ``datetime.datetime``, ``datetime.date`` and ``str``.
        ValueError: ``value`` is a ``datetime`` outside the years 1 to 9999 once in UTC,
            or an empty or blank string.

    Example:
        >>> moment = datetime.datetime(2026, 11, 20, 14, 30, 0, 250000, tzinfo=datetime.UTC)
        >>> check_instant(moment, "start_date")
        '2026-11-20T14:30:00.250000Z'
        >>> check_instant(" 2026-11-20T14:30:00-05:00 ", "start_date")
        '2026-11-20T14:30:00-05:00'
    """
    if isinstance(value, datetime.datetime):
        return _instant_text(value, name)
    if isinstance(value, datetime.date):
        return f"{day_text(value)}T00:00:00Z"
    if not isinstance(value, str):
        msg = (
            f"{name} must be a datetime with a time zone, a datetime.date or a str, "
            f"not {type(value).__name__}"
        )
        raise TypeError(msg)
    text = str.strip(value)
    if not text:
        msg = f"{name} must not be empty or blank"
        raise ValueError(msg)
    return text


def _day_type_message(name: str, value: object) -> str:
    return f"{name} must be a datetime.date or a str written YYYY-MM-DD, not {type(value).__name__}"


def _instant_text(value: datetime.datetime, name: str) -> str:
    # A datetime is aware only when its utcoffset() isn't None, whatever its tzinfo.
    if datetime.datetime.utcoffset(value) is None:
        msg = (
            f"{name} must be a datetime with a time zone, not a naive datetime; the moment "
            "a naive datetime names depends on the time zone it is read in, so give it a "
            "tzinfo, or pass a string"
        )
        raise TypeError(msg)
    try:
        utc = datetime.datetime.astimezone(value, datetime.UTC)
    except OverflowError:
        msg = f"{name} must fall within the years 1 to 9999 in UTC"
        raise ValueError(msg) from None
    naive_utc = datetime.datetime.replace(utc, tzinfo=None)
    return f"{datetime.datetime.isoformat(naive_utc)}Z"

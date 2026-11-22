"""The text, id, state, boolean, date and timestamp kinds, and an area's own conversions.

Each specifier declares a field of its kind on a ``Model`` and is declared to return the
kind's value type or ``None``, so a type checker checks the field's annotation against it.
Every pattern is matched against the whole string with ASCII digits only. A value a kind
can't read raises ``UnreadableFieldError`` naming the field and the kind, never the value.
"""

import datetime
import enum
import re
from collections.abc import Callable
from typing import Any, TypeVar

from greenrobin_stocks._models.model import FieldKind, kind_field
from greenrobin_stocks._models.time_input import parse_day

_S = TypeVar("_S", bound=enum.Enum)
_T = TypeVar("_T")

_HEX = "[0-9a-fA-F]"
# The one id form: callers put an id read into an id field, or one checked against this
# form, in a URL path, so a looser form would let a path segment such as ".." through.
ID_REGEX = f"{_HEX}{{8}}-{_HEX}{{4}}-{_HEX}{{4}}-{_HEX}{{4}}-{_HEX}{{12}}"
_ID_PATTERN = re.compile(ID_REGEX)
_TIMESTAMP_PATTERN = re.compile(
    "([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})"
    r"(?:\.([0-9]{1,9}))?"
    "(?:(Z)|([+-])([0-9]{2}):([0-9]{2}))"
)
_MAX_OFFSET_HOURS = 23
_MAX_OFFSET_MINUTES = 59


def _read_text(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError
    return value


_TEXT = FieldKind("a string", _read_text)


def text_field() -> str | None:
    """Declare a text field: a JSON string, read as the ``str`` sent.

    Any other value can't be read (``expected a string``): a number, a boolean, an object
    or a list. ``" "`` is present and reads ``" "``.

    Returns:
        The field's declaration, for a class attribute annotated ``str | None``.
    """
    return kind_field(_TEXT)


def _read_id(value: object) -> str:
    if not isinstance(value, str) or not _ID_PATTERN.fullmatch(value):
        raise ValueError
    return value


_ID = FieldKind("a hyphenated UUID", _read_id)


def id_field() -> str | None:
    """Declare an id field: a hyphenated UUID, read as the ``str`` sent.

    The id is 8-4-4-4-12 hexadecimal digits in either case, and reads exactly as sent, so it
    compares equal to the string Robinhood uses. Anything else can't be read
    (``expected a hyphenated UUID``): no hyphens, braces, a ``urn:uuid:`` prefix, another
    length or a number.

    Returns:
        The field's declaration, for a class attribute annotated ``str | None``.

    Example:
        >>> from greenrobin_stocks._models.base import Model, build, id_field
        >>> class Order(Model):
        ...     id: str | None = id_field()
        >>> build(Order, {"id": "0F8FAD5B-D9CB-469F-A165-70867728950E"}).id
        '0F8FAD5B-D9CB-469F-A165-70867728950E'
    """
    return kind_field(_ID)


def _state_declaration_error(states: object) -> str | None:
    if not (isinstance(states, type) and issubclass(states, enum.Enum)):
        return f"{states!r} is not an enum.Enum subclass"
    for member in states:
        if not isinstance(member.value, str):
            return f"{states.__name__}.{member.name}'s value is not a str"
    if len(states.__members__) != len(states):
        return f"{states.__name__} has two names for one value"
    return None


def state_field(states: type[_S]) -> _S | None:
    """Declare a state field: a string, read as the member of ``states`` with that value.

    The string must equal a member's value exactly; any other string, in another case
    included, or a value that isn't a string can't be read
    (``expected one of the <states> values``). The members are looked up by value
    directly, so a ``_missing_`` hook on ``states`` never widens what is accepted.

    Args:
        states: The ``enum.Enum`` subclass whose members are the field's states, each
            with a distinct ``str`` value. Anything else raises ``TypeError`` naming the
            class and field when the model class is defined.

    Returns:
        The field's declaration, for a class attribute annotated ``<states> | None``.

    Example:
        >>> import enum
        >>> from greenrobin_stocks._models.base import Model, build, state_field
        >>> class OrderState(enum.Enum):
        ...     FILLED = "filled"
        ...     CANCELLED = "cancelled"
        >>> class Order(Model):
        ...     state: OrderState | None = state_field(OrderState)
        >>> build(Order, {"state": "filled"}).state
        <OrderState.FILLED: 'filled'>
    """
    error = _state_declaration_error(states)
    members: dict[str, _S] = {} if error else {member.value: member for member in states}

    def read_state(value: object) -> _S:
        if not isinstance(value, str):
            raise TypeError
        return members[value]

    name = getattr(states, "__name__", repr(states))
    return kind_field(FieldKind(f"one of the {name} values", read_state, error))


def _read_boolean(value: object) -> bool:
    if type(value) is not bool:
        raise TypeError
    return value


_BOOLEAN = FieldKind("true or false", _read_boolean)


def boolean_field() -> bool | None:
    """Declare a boolean field: a JSON ``true`` or ``false``, read as the ``bool``.

    Anything else can't be read (``expected true or false``), ``"true"``, ``0`` and ``1``
    included.

    Returns:
        The field's declaration, for a class attribute annotated ``bool | None``.

    Example:
        >>> from greenrobin_stocks._models.base import Model, build, boolean_field
        >>> class Order(Model):
        ...     cancelled: bool | None = boolean_field()
        >>> build(Order, {"cancelled": False}).cancelled
        False
    """
    return kind_field(_BOOLEAN)


def _read_date(value: object) -> datetime.date:
    day = parse_day(value) if isinstance(value, str) else None
    if day is None:
        raise ValueError
    return day


_DATE = FieldKind("a date (YYYY-MM-DD)", _read_date)


def date_field() -> datetime.date | None:
    """Declare a date field: a ``YYYY-MM-DD`` string, read as a ``datetime.date``.

    Anything else can't be read (``expected a date (YYYY-MM-DD)``): a day that doesn't
    exist, another format, a timestamp or a number. A field named ``date`` is annotated
    ``datetime.date | None``, since the field's own name would shadow ``date``.

    Returns:
        The field's declaration, for a class attribute annotated ``datetime.date | None``.

    Example:
        >>> import datetime
        >>> from greenrobin_stocks._models.base import Model, build, date_field
        >>> class Dividend(Model):
        ...     date: datetime.date | None = date_field()
        >>> build(Dividend, {"date": "2026-11-16"}).date
        datetime.date(2026, 11, 16)
    """
    return kind_field(_DATE)


def _read_timestamp(value: object) -> datetime.datetime:
    match = _TIMESTAMP_PATTERN.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError
    year, month, day, hour, minute, second, fraction, utc, sign, hours, minutes = match.groups()
    zone = datetime.UTC if utc else _offset(sign, int(hours), int(minutes))
    microsecond = int((fraction or "")[:6].ljust(6, "0"))
    return datetime.datetime(
        int(year),
        int(month),
        int(day),
        int(hour),
        int(minute),
        int(second),
        microsecond,
        tzinfo=zone,
    )


def _offset(sign: str, hours: int, minutes: int) -> datetime.timezone:
    # timezone alone would read +05:75 as +06:15.
    if hours > _MAX_OFFSET_HOURS or minutes > _MAX_OFFSET_MINUTES:
        raise ValueError
    offset = datetime.timedelta(hours=hours, minutes=minutes)
    return datetime.timezone(-offset if sign == "-" else offset)


_TIMESTAMP = FieldKind("a timestamp with a time zone", _read_timestamp)


def timestamp_field() -> datetime.datetime | None:
    """Declare a timestamp field: an ISO 8601 timestamp with a zone, read as an aware datetime.

    The form is ``YYYY-MM-DDTHH:MM:SS``, then optionally ``.`` and 1 to 9 digits, then
    ``Z`` or an offset ``±HH:MM`` (hours up to 23, minutes up to 59). The datetime keeps the
    offset sent, ``Z`` reading as ``datetime.UTC``. Digits past the microsecond are dropped,
    not rounded; ``.raw`` keeps them. A timestamp without a zone, a date alone or a number
    can't be read (``expected a timestamp with a time zone``).

    Returns:
        The field's declaration, for a class attribute annotated
        ``datetime.datetime | None``.

    Example:
        >>> import datetime
        >>> from greenrobin_stocks._models.base import Model, build, timestamp_field
        >>> class Order(Model):
        ...     created_at: datetime.datetime | None = timestamp_field()
        >>> order = build(Order, {"created_at": "2026-11-16T09:30:00.123456789-05:00"})
        >>> order.created_at.isoformat()
        '2026-11-16T09:30:00.123456-05:00'
    """
    return kind_field(_TIMESTAMP)


def converted_field(convert: Callable[[Any], _T]) -> _T | None:
    """Declare a field an area reads with its own conversion.

    For a field no other kind reads, an area writes the conversion in its own files: a
    callable that takes the present value as received and returns the field's value, or
    raises any ``Exception`` for a value it can't read. The field's annotation names the
    callable's result type with ``None``. The base applies the same rules as to every kind:
    a field missing, ``null`` or ``""`` reads ``None`` without calling it, and a value it
    can't read raises ``UnreadableFieldError`` naming the field
    (``expected a value <callable> accepts``), without the value or the callable's own
    error. A bug in the callable, such as an ``AttributeError``, is reported the same way,
    so test the callable on its own.

    Args:
        convert: The area's conversion. Its ``__qualname__``, else its type's, names it in
            the error message.

    Returns:
        The field's declaration, for a class attribute annotated ``<result type> | None``.

    Example:
        >>> from fractions import Fraction
        >>> from greenrobin_stocks._models.base import Model, build, converted_field
        >>> def read_ratio(value: str) -> Fraction:
        ...     return Fraction(value)
        >>> class Split(Model):
        ...     ratio: Fraction | None = converted_field(read_ratio)
        >>> build(Split, {"ratio": "3/4"}).ratio
        Fraction(3, 4)
        >>> build(Split, {"ratio": "three quarters"})
        Traceback (most recent call last):
        ...
        greenrobin_stocks._models.errors.UnreadableFieldError: Split.ratio: expected a value read_ratio accepts
    """
    name = getattr(convert, "__qualname__", None) or type(convert).__qualname__
    return kind_field(FieldKind(f"a value {name} accepts", convert))

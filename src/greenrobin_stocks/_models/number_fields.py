"""The number and count kinds: exact ``Decimal`` numbers and whole ``int`` counts.

A number reads every digit Robinhood wrote, whatever the caller's decimal context: no
conversion here rounds, traps or signals under it, and a value that isn't finite is refused.

A response string must use ASCII digits, with no whitespace or underscores, since anything
else means the response isn't what the library expects. A response float is read: inside a
client call, a float the answer decode paired with its exact twin reads as that twin, every
digit as written; any other float reads by its shortest repr. Numbers a caller sends follow
their own rule, in :mod:`greenrobin_stocks._models.numeric_input`.
"""

import re
from decimal import Context, Decimal, InvalidOperation, localcontext

from greenrobin_stocks._core.decode_scope import twin_of
from greenrobin_stocks._models.model import FieldKind, kind_field

# ASCII digits only: Decimal alone also reads "1_000", " 5 " and non-ASCII digits.
_NUMBER_PATTERN = re.compile(r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?")

# The response bound, against an exponent that would build millions of digits: int() of
# "1E+999999" takes about 15 s, and writing or rounding it builds every digit too. At the
# bound, int() and quantize take under 0.1 ms. It is on the exponent, not the digit count:
# a whole number has at most 1001 digits, but a long fractional value reads, since its
# digits are already in the response, so working with them costs no more than reading it.
# A caller's numbers have their own, tighter bound, in numeric_input.
_MAX_EXPONENT = 1000

# Decimal() reads a string exactly under any context, but an exponent past the largest
# Decimal signals InvalidOperation, which would set the flag in the caller's context.
_CONTEXT = Context(traps=[InvalidOperation])


def _read_number(value: object) -> Decimal:
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, bool):
        raise TypeError
    elif isinstance(value, int):
        number = Decimal(value)
    elif isinstance(value, float):
        # A float the answer decode paired reads as its exact twin. Ceiling: a float a routine
        # computes before build is unpaired and reads by its shortest repr, today's precision;
        # a field found reading one moves that routine to pass the decoded leaf.
        twin = twin_of(value)
        # The float's shortest repr is the number as written, not its binary value.
        number = Decimal(repr(value)) if twin is None else twin
    elif isinstance(value, str):
        if _NUMBER_PATTERN.fullmatch(value) is None:
            raise ValueError
        with localcontext(_CONTEXT):
            number = Decimal(value)
    else:
        raise TypeError
    # NaN and infinities as sent: a float, or a Decimal kept as is.
    if not number.is_finite():
        raise ValueError
    # adjusted() is the power of ten of the first digit, so a zero such as "0E-999999"
    # is bounded too.
    if abs(number.adjusted()) > _MAX_EXPONENT:
        raise ValueError
    return number


def _read_count(value: object) -> int:
    # _read_number's exponent bound keeps int() fast: at most 1001 digits before the point.
    number = _read_number(value)
    # int() and == are exact; % and quantize would raise under a small precision.
    count = int(number)
    if number != count:
        raise ValueError
    return count


_NUMBER = FieldKind("a decimal number", _read_number)
_COUNT = FieldKind("a whole number", _read_count)


def number_field() -> Decimal | None:
    """Declare a number field, read as an exact ``Decimal`` with every digit as written.

    Reads a decimal string such as ``"123.4500"`` or ``"1E-7"``, an ``int``, a finite
    ``Decimal``, or a finite ``float`` by its written form, so ``0.1`` reads
    ``Decimal("0.1")``, never the float's binary value. The exponent, in scientific
    notation, must be from -1000 to 1000. Any other value, such as ``"1,000"``, ``NaN`` or a
    boolean, can't be read (``expected a decimal number``).

    Returns:
        The field's declaration, for a class attribute annotated ``Decimal | None``.

    Example:
        >>> from decimal import Decimal
        >>> from greenrobin_stocks._models.base import Model, build, number_field
        >>> class Quote(Model):
        ...     bid: Decimal | None = number_field()
        ...     ask: Decimal | None = number_field()
        >>> quote = build(Quote, {"bid": "123.4500", "ask": 0.1})
        >>> quote.bid
        Decimal('123.4500')
        >>> quote.ask
        Decimal('0.1')
    """
    return kind_field(_NUMBER)


def count_field() -> int | None:
    """Declare a count field, such as a volume, read as a whole ``int``.

    Reads what ``number_field`` reads, when its value is integral: ``"1234.000000"``,
    ``1234.0`` and ``Decimal("1234.00")`` all read ``1234``. A fractional part
    (``"1234.5"``), or any value ``number_field`` refuses, such as ``"1E+1001"``, can't be
    read (``expected a whole number``).

    Returns:
        The field's declaration, for a class attribute annotated ``int | None``.

    Example:
        >>> from greenrobin_stocks._models.base import Model, build, count_field
        >>> class Volume(Model):
        ...     volume: int | None = count_field()
        >>> build(Volume, {"volume": "1234.000000"}).volume
        1234
    """
    return kind_field(_COUNT)

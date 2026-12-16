"""The caller numeric-input rule: every number sent to Robinhood is exact or refused.

A method that sends a caller's number to Robinhood passes it through :func:`check_number`
first, before its own checks (increments, signs, limits) and before any request, so a
refusal always comes before anything is sent. It calls the rule only on a value the
caller gave: an optional argument left as ``None`` is the method's to skip, since the
rule refuses ``None``. It writes :func:`plain_decimal` of the checked value into the
request body or query.

The rule accepts a ``Decimal``, a ``str`` that reads as a finite decimal number (as
``Decimal`` reads it: surrounding whitespace, a sign, an exponent and digit underscores
included), and any integral type other than ``bool``. It hands back the built-in
``Decimal`` equal to the value, with its digits, sign and exponent kept and nothing
rounded, whatever the caller's decimal context.

- ``bool``, ``float`` and every other type raise the built-in ``TypeError``, whose
  message names the argument and the types accepted; for a ``float`` it also says to pass
  the number as a ``str`` or as a ``Decimal`` built from one.
- A string that doesn't read as a finite number, or a non-finite ``Decimal``, raises the
  built-in ``ValueError`` naming the argument.
- A number that, written out in full, has more than 100 digits before or after the
  decimal point raises the built-in ``ValueError`` naming the argument:
  :func:`plain_decimal` writes every digit, so ``"1E+999999999"`` would take a billion
  characters. :func:`plain_decimal` refuses such a number itself too, so one that didn't
  come through the rule can't stall it either.

A float is refused because a caller can always pass a ``str`` or a ``Decimal`` instead,
and may write it any way ``Decimal`` reads. Response values follow their own rule, in
:mod:`greenrobin_stocks._models.number_fields`.

>>> check_number(Decimal("0.38"), "limit_price")
Decimal('0.38')
>>> check_number("0.3800", "limit_price")
Decimal('0.3800')
>>> check_number(5, "quantity")
Decimal('5')
>>> check_number(0.38, "limit_price")  # doctest: +ELLIPSIS
Traceback (most recent call last):
    ...
TypeError: limit_price must be a Decimal, a str or an int, not float; ...
>>> plain_decimal(check_number("1E+3", "quantity"))
'1000'
"""

import math
import numbers
import operator
from decimal import (
    MAX_EMAX,
    MIN_EMIN,
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    InvalidOperation,
    localcontext,
)

# Reading a string, the one step here whose result depends on the context, runs in a copy
# of this context (``localcontext`` copies it), never in the caller's: a caller's context
# that doesn't trap InvalidOperation would let a malformed string read as NaN, and the
# read would set its flags. Every field is set, so the module default context can't
# change it either.
_CONTEXT = Context(
    prec=28,
    rounding=ROUND_HALF_EVEN,
    Emin=MIN_EMIN,
    Emax=MAX_EMAX,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation],
)
_MAX_DIGITS = 100
_SIZE_LIMIT = Decimal(f"1E+{_MAX_DIGITS}")


def check_number(value: object, name: str) -> Decimal:
    """Check one caller-supplied number and return its exact ``Decimal``.

    Args:
        value: The number the caller passed.
        name: The argument's name as the caller knows it, such as ``"limit_price"``;
            every error message shows it.

    Returns:
        The built-in ``Decimal`` equal to ``value``, its digits, sign and exponent kept.

    Raises:
        TypeError: ``value`` is a ``bool``, a ``float`` or any type other than
            ``Decimal``, ``str`` or an integral type.
        ValueError: ``value`` is a string that doesn't read as a finite decimal number,
            a non-finite ``Decimal``, or a number with more than 100 digits before or
            after the decimal point.

    Example:
        >>> check_number("1.50", "limit_price")
        Decimal('1.50')
        >>> check_number("abc", "amount")
        Traceback (most recent call last):
            ...
        ValueError: amount must be a finite decimal number, not 'abc'
    """
    if isinstance(value, Decimal | str):
        return _check_size(_read_exact(value, name), name)
    if isinstance(value, bool) or not isinstance(value, numbers.Integral):
        raise _type_error(name, value)
    try:
        # ``Decimal()`` refuses a type only registered as integral; its ``int`` is exact.
        integer = operator.index(value)
    except Exception:
        # A registered type that can't give its ``int`` is refused like any other type.
        raise _type_error(name, value) from None
    return _check_size(Decimal(integer), name)


def plain_decimal(value: Decimal) -> str:
    """Write a finite number in fixed-point notation, for a request.

    Args:
        value: A finite ``Decimal``, such as one :func:`check_number` returned.

    Returns:
        Every digit of ``value``, with no exponent and no rounding, trailing zeros and
        the sign kept. It reads back as an equal ``Decimal``.

    Raises:
        ValueError: ``value`` isn't finite, or has more than 100 digits before or after
            the decimal point; :func:`check_number` refuses both already.

    Example:
        >>> plain_decimal(Decimal("1E+3"))
        '1000'
        >>> plain_decimal(Decimal("1E-7"))
        '0.0000001'
        >>> plain_decimal(Decimal("1.50"))
        '1.50'
    """
    name = "a number to write"
    # Before _check_size, which would call an infinity too long and can't compare a NaN.
    if not value.is_finite():
        raise _value_error(name, value)
    return format(_check_size(value, name), "f")


def _type_error(name: str, value: object) -> TypeError:
    message = f"{name} must be a Decimal, a str or an int, not {type(value).__name__}"
    if isinstance(value, float):
        if math.isfinite(value):
            text = float.__repr__(value)
            message += (
                f"; to pass this number exactly, pass it as a string, {text!r}, "
                f"or as a Decimal built from a string, Decimal({text!r})"
            )
        else:
            message += "; pass the number as a string, or as a Decimal built from a string"
    return TypeError(message)


def _read_exact(value: Decimal | str, name: str) -> Decimal:
    with localcontext(_CONTEXT):
        try:
            result = Decimal(value)
        except InvalidOperation:
            raise _value_error(name, value) from None
        # NaN, sNaN and Infinity read without any signal.
        if not result.is_finite():
            raise _value_error(name, value)
    return result


def _exceeds_size(number: Decimal) -> bool:
    """Tell whether ``number`` has more than 100 digits before or after the decimal point.

    ``_check_size``'s bound on a number a caller sends. A number read from a response has its
    own bound, on its exponent, in :mod:`greenrobin_stocks._models.number_fields`.

    Args:
        number: A finite ``Decimal``.

    Returns:
        Whether ``number``, written out in full, has more than 100 digits on a side.

    Example:
        >>> _exceeds_size(Decimal("1E+100"))
        True
        >>> _exceeds_size(Decimal("9" * 100 + "." + "9" * 100))
        False
    """
    exponent = number.as_tuple().exponent
    # A finite number's exponent is an int; the check only narrows the type.
    places = -exponent if isinstance(exponent, int) else 0
    return number.copy_abs() >= _SIZE_LIMIT or places > _MAX_DIGITS


def _check_size(number: Decimal, name: str) -> Decimal:
    if _exceeds_size(number):
        # The value isn't shown: an int this long would fill the message.
        msg = f"{name} must have at most {_MAX_DIGITS} digits on each side of the decimal point"
        raise ValueError(msg)
    return number


def _value_error(name: str, value: Decimal | str) -> ValueError:
    # The base classes' own methods, so a subclass can't change the message or raise.
    shown = str.__repr__(value) if isinstance(value, str) else Decimal.__repr__(value)
    return ValueError(f"{name} must be a finite decimal number, not {shown}")

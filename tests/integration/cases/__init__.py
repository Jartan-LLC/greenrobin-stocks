"""The live suite's read cases, one module per library area.

Each module declares module-level ``CASES: tuple[ReadCase, ...]``, the read cases of its
area, and ``NEVER_CALL: tuple[NeverCall, ...]``, the area's public methods the suite never
calls, both from ``tests.integration.registry``. A module is named for its area:
``sessions``, ``market_data``, ``accounts``, ``banking``, ``options``, ``stock_orders``,
``option_orders``, ``crypto``, ``documents``, and ``client`` for the core's methods; later
``futures``, ``streaming``, ``crypto_trading_api`` and ``ipo``.
"""

from typing import TypeVar, cast

_T = TypeVar("_T")


def given(value: _T | None) -> _T:
    """Pass on a field a source case read, for a method that requires it.

    Args:
        value: The field, possibly ``None``.

    Returns:
        ``value`` unchanged: a ``None`` still reaches the method, whose own argument check
        then fails the case.
    """
    return cast("_T", value)

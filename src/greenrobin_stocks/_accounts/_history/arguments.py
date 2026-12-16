"""The portfolio history's ``span``: its values and their check.

The values are defined once, as a ``Literal``, and shared by the methods' annotation and the
check below. The methods' docstrings list them, and a test holds that list to ``SPANS``.
"""

from typing import Final, Literal, get_args

from greenrobin_stocks._orders.choices import check_choice

# No 5year: in the reads so far, Robinhood answered it with one day's chart labelled 5year.
Span = Literal["day", "week", "month", "3month", "ytd", "year", "all"]

SPANS: Final[tuple[str, ...]] = get_args(Span)


def check_history_arguments(span: object) -> str:
    """Refuse a ``span`` outside its list.

    Membership is exact: no trimming and no case folding.

    Args:
        span: The caller's ``span``.

    Returns:
        The member of ``SPANS`` equal to ``span``.

    Raises:
        TypeError: ``span`` isn't a ``str``, ``None`` included.
        ValueError: ``span`` is a ``str`` outside its list.
    """
    return check_choice(span, "span", SPANS)

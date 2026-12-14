"""The portfolio history's ``span``: its values and their check.

The values are defined once, as a ``Literal``, and shared by the methods' annotation and the
check below. The methods' docstrings list them, and a test holds that list to ``SPANS``.
"""

from typing import Final, Literal, get_args

# No 5year: in the reads so far, Robinhood answered it with one day's chart labelled 5year.
Span = Literal["day", "week", "month", "3month", "ytd", "year", "all"]

SPANS: Final[tuple[str, ...]] = get_args(Span)


def check_history_arguments(span: object) -> str:
    """Refuse a ``span`` outside its list.

    Membership is exact: no trimming and no case folding, and a value that isn't a ``str``,
    ``None`` included, is in no list.

    Args:
        span: The caller's ``span``.

    Returns:
        ``span``, unchanged.

    Raises:
        ValueError: ``span`` is outside its list.
    """
    if not isinstance(span, str) or span not in SPANS:
        listed = ", ".join(repr(item) for item in SPANS)
        msg = f"span must be one of {listed}, not {span!r}"
        raise ValueError(msg)
    return span

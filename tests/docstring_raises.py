"""Read a docstring's ``Raises:`` section: each entry's text, or the exceptions it names.

``raised`` serves the names-only structural checks; ``entries`` serves the exact pins of a
safety sentence an entry states, such as "nothing is sent", and reads ``Args`` too;
``text_at`` serves a pin whose sentence stands in the docstring or in one entry;
``failure_entries`` and ``has_section`` serve the R-6 and R-9 check of
``tests/test_failure_raises.py``. The ``PLACEMENT_`` entries are the account entries every stock
order placement's ``Raises:`` states, pinned by the stock placement and tax-lot docstring tests.
``STOCK_PLACEMENT_REQUEST_FAILED`` is the whole ``RequestFailedError`` entry of every stock order
placement, the tax-lot sell included. Its may-have-been-placed warning, like the option placement
docstrings, links the error guide's "When an order may have been placed" section by
``MAY_HAVE_BEEN_PLACED_FRAGMENT``, the anchor
``tests/request/test_request_failure_docs.py`` holds to the section's heading.
"""

import builtins
import inspect
import re
from collections.abc import Callable

import greenrobin_stocks

# An entry of a Google-style section: its name at the section's first indent, then its text.
# The stars let an ``Args`` entry name ``*args`` or ``**kwargs``.
ENTRY = re.compile(r"^    (\*{0,2}\w+):(.*)$")

# The words each placement's ValueError entry ends with, in the cancels' wording, and its other
# two entries whole.
PLACEMENT_UNLISTED_NUMBER = (
    "an account number that isn't one of the listed accounts; no order is sent."
)
PLACEMENT_UNEXPECTED_RESPONSE = (
    "A page of the account listing isn't a page of results, or links off Robinhood's hosts; "
    "or another read before the order's POST answered with something other than what was "
    "asked for; no order is sent. After the POST, a reply that can't be read as an order, or "
    "holds no order id, raises it too, and the order may have been placed: see "
    "``RequestFailedError``."
)
PLACEMENT_UNREADABLE_FIELD = (
    "A read before the order's POST answered with a value that can't be read, such as an "
    "account with no URL or no number; no order is sent."
)
MAY_HAVE_BEEN_PLACED_FRAGMENT = "when-an-order-may-have-been-placed"
# On one line, as ``entries`` gives it.
STOCK_PLACEMENT_REQUEST_FAILED = (
    "A request failed. After some failures, such as a timeout or a 5xx, the order may have been "
    "placed: the error then says so, and its ``ref_id`` holds the ``ref_id`` sent. Find the order "
    "in the account it was sent to, with ``find_stock_orders(ref_id=..., account_number=...)``, "
    "before placing it again; don't rely on Robinhood deduplicating a resent ``ref_id``. The "
    "Error handling page gives the full rules: "
    "https://jartan-llc.github.io/greenrobin-stocks/error-handling.html"
    f"#{MAY_HAVE_BEEN_PLACED_FRAGMENT}"
)


def entries(function: Callable[..., object], section: str = "Raises") -> dict[str, str]:
    """Each entry of ``function``'s ``section``, by name, its text on one line.

    Fails naming the function when its docstring has no such section.
    """
    lines = (inspect.getdoc(function) or "").splitlines()
    assert f"{section}:" in lines, f"{function.__qualname__} has no {section} section"
    found: dict[str, list[str]] = {}
    name = ""
    for line in lines[lines.index(f"{section}:") + 1 :]:
        if line and not line.startswith(" "):
            break
        entry = ENTRY.match(line)
        if entry is not None:
            name = entry.group(1)
            found[name] = [entry.group(2)]
        elif name:
            found[name].append(line)
    return {name: " ".join(" ".join(parts).split()) for name, parts in found.items()}


def text_at(function: Callable[..., object], where: str) -> str:
    """``function``'s whole docstring if ``where`` is ``"docstring"``, else its entry ``where``.

    Either comes on one line, as ``entries`` gives an entry.
    """
    if where == "docstring":
        return " ".join((inspect.getdoc(function) or "").split())
    return entries(function)[where]


def raised(function: Callable[..., object]) -> set[type[BaseException]]:
    """The exceptions ``function``'s ``Raises:`` section names, from the package or builtins."""
    return {_named(name) for name in entries(function)}


def failure_entries(function: Callable[..., object]) -> dict[str, str]:
    """Each ``Raises:`` entry naming a ``RequestFailedError`` kind, by name, as ``entries`` gives.

    A kind is ``RequestFailedError`` or a subclass, which ``except RequestFailedError`` catches.
    A docstring with no ``Raises:`` section has none.
    """
    if not has_section(function):
        return {}
    return {
        name: text
        for name, text in entries(function).items()
        if issubclass(_named(name), greenrobin_stocks.RequestFailedError)
    }


def has_section(function: Callable[..., object], section: str = "Raises") -> bool:
    """Whether ``function``'s docstring has ``section``, which ``entries`` requires."""
    return f"{section}:" in (inspect.getdoc(function) or "").splitlines()


def _named(name: str) -> type[BaseException]:
    return getattr(greenrobin_stocks, name, None) or getattr(builtins, name)

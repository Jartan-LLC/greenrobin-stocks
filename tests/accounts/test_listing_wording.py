"""One wording per listing-error case across the methods of both clients that read the listing.

The Raises sections of the account, banking, stock-order, option-order, option, document and
order-export methods, and those slots' client docstring sections, repeat the account listing's
failures: a page of the listing that isn't a page of results, and a listed entry that isn't a
JSON object. Each copy is found by its structure, a clause naming a listing page or a listed
entry, and every copy of one case must read alike, so a rewording lands in every copy or fails
here. The copies are held to each other, not to a pinned phrase. A copy naming neither the
listing nor its entries isn't found, and a case no docstring spells out any more has no copies
to disagree.
"""

import re
from collections.abc import Callable, Iterable
from types import ModuleType

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    _accounts,
    _banking,
    _documents,
    _option_orders,
    _options,
    _order_export,
    _stock_orders,
)
from tests.client.reference_page_support import words
from tests.docstring_raises import entries

pytestmark = pytest.mark.unit

# The slots whose methods read the account listing and repeat its failures.
SLOTS = [_accounts, _banking, _documents, _option_orders, _options, _order_export, _stock_orders]
LISTING = re.compile(r"\blist(?:ed|ing)\b")
ENTRY = re.compile(r"\bentry\b")
PAGE = re.compile(r"\bpage\b")
SENTENCE_END = re.compile(r"[.;](?:\s+|$)")
JOINER = re.compile(r"^(?:or|and) ")


def in_slot(klass: type, slot: ModuleType) -> bool:
    return klass.__module__ == slot.__name__ or klass.__module__.startswith(f"{slot.__name__}.")


def method_names(slot: ModuleType, mixin: type) -> set[str]:
    """The public methods ``slot``'s mixin ``mixin`` adds to a client, by name."""
    return {
        name
        for klass in mixin.__mro__
        if in_slot(klass, slot)
        for name, member in vars(klass).items()
        if not name.startswith("_") and callable(member)
    }


def raises_texts(functions: Iterable[Callable[..., object]]) -> list[str]:
    """Each ``Raises:`` entry's text of ``functions``."""
    return [text for function in functions for text in entries(function).values()]


def listing_texts() -> list[str]:
    """The slots' methods' ``Raises:`` entries on both clients, and their ``CLIENT_DOC``."""
    names = sorted(name for slot in SLOTS for name in method_names(slot, slot.SyncMethods))
    methods = [getattr(cls, name) for cls in (Client, AsyncClient) for name in names]
    return raises_texts(methods) + [slot.CLIENT_DOC for slot in SLOTS]


def normalized(part: str) -> str:
    """``part`` without its leading joiner or capital, as one copy reads."""
    part = JOINER.sub("", part.strip())
    return part[:1].lower() + part[1:]


def spellings(texts: Iterable[str]) -> dict[str, set[str]]:
    """Every spelling of the listing-page case and of the listed-entry case in ``texts``.

    Each text is read by sentence and semicolon-separated part. A listing-page
    copy is a part whose first clause names a page and the listing, kept with the clauses after
    it ("..., or links off ..."); a listed-entry copy is the one clause naming an entry and the
    listing.
    """
    found: dict[str, set[str]] = {"page": set(), "entry": set()}
    for text in texts:
        for part in filter(str.strip, SENTENCE_END.split(words(text))):
            clauses = normalized(part).split(", ")
            if PAGE.search(clauses[0]) and LISTING.search(clauses[0]):
                found["page"].add(", ".join(clauses))
            found["entry"].update(
                normalized(clause)
                for clause in clauses
                if ENTRY.search(clause) and LISTING.search(clause)
            )
    return found


@pytest.mark.parametrize("slot", SLOTS, ids=[slot.__name__ for slot in SLOTS])
def test_both_clients_have_the_same_slot_methods(slot: ModuleType):
    assert method_names(slot, slot.SyncMethods) == method_names(slot, slot.AsyncMethods)


def test_each_listing_case_has_one_spelling_across_both_clients():
    found = spellings(listing_texts())

    assert all(len(copies) <= 1 for copies in found.values()), found


def test_a_second_spelling_of_either_case_is_caught():
    def planted() -> None:
        """Read something.

        Raises:
            UnexpectedResponseError: A page of the listing isn't one, or links elsewhere.
            UnreadableFieldError: A value is unreadable, or a listing entry isn't an object.
        """

    def planted_again() -> None:
        """Read something else.

        Raises:
            UnexpectedResponseError: A page of the account listing isn't a page of results.
            UnreadableFieldError: A value is unreadable, or a listed entry isn't a JSON object.
        """

    found = spellings(raises_texts([planted, planted_again]))

    assert {case: len(copies) for case, copies in found.items()} == {"page": 2, "entry": 2}, found

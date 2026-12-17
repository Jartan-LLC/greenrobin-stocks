"""The option-order rules are written once, in the clients' docstrings, and the methods point there.

The slot's ``CLIENT_DOC`` holds the rules the placement and spread methods share; each method
keeps what differs, its safety warnings and its Raises names. The checks read the runtime
docstrings, whitespace collapsed, never the source text.
"""

import inspect
import re
from collections import Counter

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _option_orders
from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._option_orders import (
    OPTION_ORDERS_URL,
    OptionOrder,
    _history,
    list_option_order_items,
)
from tests.docstring_raises import entries
from tests.option_orders.placement.support import (
    AFTER_THE_POST,
    MARKET_METHODS,
    METHODS as SINGLE_LEG_METHODS,
)
from tests.option_orders.spreads.support import METHOD_NAMES as SPREAD_METHODS

pytestmark = pytest.mark.unit

CLIENTS = pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
# Every method that places an option order.
PLACING = SINGLE_LEG_METHODS + SPREAD_METHODS
POINTER = "option-order rules"
# A sentence ends at ., ? or ! followed by whitespace and a capital, a quote, a backtick or "(".
SENTENCE_END = re.compile(r"(?<=[.?!])\s+(?=[A-Z`\"(])")
SECTION_HEADER = re.compile(r"^[A-Z][a-z]+( [a-z]+)?:$")
# The shortest sentence the copy check looks for; shorter ones are common phrases.
LEAST_WORDS = 8
# The safety sentence each placing method's RequestFailedError entry states, the crypto orders'.
RESEND_RULE = (
    "The order's POST is never resent after a timeout, a lost connection or any answer but a "
    "401, which gets one resend, with the same ``ref_id``, once the session is renewed."
)


def words(text: str) -> str:
    return " ".join(text.split())


def sentences(text: str) -> list[str]:
    return [sentence for sentence in SENTENCE_END.split(words(text)) if sentence]


def slot_methods(mixin: type, core: type) -> list[str]:
    """The public methods the slot's mixin adds to the core base."""
    return sorted(
        name
        for name in set(dir(mixin)) - set(dir(core))
        if not name.startswith("_") and callable(getattr(mixin, name))
    )


def copied_sentences(section: str, docstrings: dict[str, str]) -> list[tuple[str, str]]:
    """Each (docstring name, sentence) where a long sentence of ``section`` is copied."""
    long = [sentence for sentence in sentences(section) if len(sentence.split()) >= LEAST_WORDS]
    return [
        (name, sentence)
        for name, doc in docstrings.items()
        for sentence in long
        if sentence in words(doc)
    ]


def body_paragraphs(doc: str) -> list[str]:
    """The docstring's paragraphs before its first section, each on one line."""
    found: list[str] = []
    for paragraph in doc.split("\n\n"):
        if SECTION_HEADER.match(paragraph.splitlines()[0]):
            break
        found.append(words(paragraph))
    return found


def doc(cls: type, name: str) -> str:
    return inspect.getdoc(getattr(cls, name)) or ""


# The section renders once in each client's docstring


@CLIENTS
def test_the_section_appears_once_in_each_clients_docstring(cls: type):
    section = words(_option_orders.CLIENT_DOC)

    assert section
    assert words(inspect.getdoc(cls) or "").count(section) == 1


# No method copies a sentence of the section


def test_no_option_order_method_copies_a_sentence_of_the_section():
    docstrings = {
        f"{mixin.__name__}.{name}": doc(mixin, name)
        for mixin, core in (
            (_option_orders.SyncMethods, SyncCore),
            (_option_orders.AsyncMethods, AsyncCore),
        )
        for name in slot_methods(mixin, core)
    }

    assert set(PLACING) <= {name.split(".")[1] for name in docstrings}
    assert copied_sentences(_option_orders.CLIENT_DOC, docstrings) == []


def test_the_copy_check_reports_a_copied_sentence():
    copied = next(
        sentence
        for sentence in sentences(_option_orders.CLIENT_DOC)
        if len(sentence.split()) >= LEAST_WORDS
    )
    stand_in = f"Place a stand-in order.\n\nIt says:\n{copied}\n\nArgs:\n    symbol: A symbol."

    assert copied_sentences(_option_orders.CLIENT_DOC, {"stand_in": stand_in}) == [
        ("stand_in", copied)
    ]


# No paragraph is copied between the placing methods but the day-order expiry warning


def test_no_body_paragraph_appears_in_two_placing_methods():
    counts = Counter(
        paragraph
        for name in PLACING
        for paragraph in body_paragraphs(doc(Client, name))
        if "expires at the close" not in paragraph
    )

    assert [paragraph for paragraph, count in counts.items() if count > 1] == []


@pytest.mark.parametrize("name", PLACING)
def test_each_args_entry_is_one_sentence(name: str):
    found = entries(getattr(Client, name), "Args")

    assert {entry: text for entry, text in found.items() if len(sentences(text)) != 1} == {}


@pytest.mark.parametrize("name", PLACING)
def test_each_raises_entry_is_one_sentence_beside_its_safety_sentences(name: str):
    found = entries(getattr(Client, name))
    del found["RequestFailedError"]
    found["UnexpectedResponseError"] = found["UnexpectedResponseError"].replace(AFTER_THE_POST, "")

    assert {entry: text for entry, text in found.items() if len(sentences(text)) != 1} == {}


# Each placing method states its safety warnings


@CLIENTS
@pytest.mark.parametrize("name", MARKET_METHODS)
def test_each_market_method_warns_that_an_unfilled_order_expires_at_the_close(cls: type, name: str):
    warnings = [
        paragraph
        for paragraph in body_paragraphs(doc(cls, name))
        if "expires at the close" in paragraph
    ]

    assert len(warnings) == 1
    assert 'refuses ``"gtc"``' in warnings[0]


@CLIENTS
@pytest.mark.parametrize("name", PLACING)
def test_each_placing_methods_request_failed_entry_states_the_resend_rule(cls: type, name: str):
    assert RESEND_RULE in entries(getattr(cls, name))["RequestFailedError"]


def test_the_section_says_orders_match_option_type_exactly_beside_the_lookup_it_shares():
    lookup = next(
        paragraph
        for paragraph in body_paragraphs(_option_orders.CLIENT_DOC)
        if "as ``get_option_instrument_data`` does" in paragraph
    )
    notes = [
        sentence
        for sentence in sentences(lookup)
        if "``option_type``" in sentence and "exactly" in sentence and "trim" in sentence
    ]

    assert len(notes) == 1


# The section and each placing method name the option-order rules


def test_the_sections_first_sentence_names_the_option_order_rules():
    assert POINTER in sentences(_option_orders.CLIENT_DOC)[0]


@CLIENTS
@pytest.mark.parametrize("name", PLACING)
def test_each_placing_method_points_to_the_option_order_rules(cls: type, name: str):
    assert POINTER in words(doc(cls, name))


# The slot's root keeps the names other areas import


def test_the_slot_root_keeps_the_order_names_other_areas_import():
    assert OPTION_ORDERS_URL is _history.OPTION_ORDERS_URL
    assert OptionOrder is _history.OptionOrder
    assert OptionOrder is greenrobin_stocks.OptionOrder
    assert list_option_order_items is _history.list_option_order_items

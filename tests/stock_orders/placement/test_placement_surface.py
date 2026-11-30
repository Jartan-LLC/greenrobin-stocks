"""Placement's surface: docstrings, the reference page, no records or state, and module rules."""

import importlib.util
import inspect
import logging
import re
from pathlib import Path

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    DefaultAccountError,
    IncompleteResponseError,
    LoginRequiredError,
    RequestFailedError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import REMOVED_NAMES, AsyncCore, SyncCore
from greenrobin_stocks._stock_orders import _placement
from greenrobin_stocks._stock_orders._placement import methods
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import build_page, sections, words
from tests.conftest import HttpMock
from tests.docstring_raises import raised
from tests.harness import HarnessRun
from tests.stock_orders.docstring_entries import entries
from tests.stock_orders.placement.support import CALLS, METHODS, answer_placement

pytestmark = pytest.mark.unit

PLACEMENT_DIR = Path(_placement.__file__).parent
MODULES = sorted(PLACEMENT_DIR.glob("*.py"))
METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)

# The safety warning every RequestFailedError entry states: the may-have-been-placed note with
# where to look.
EVERY_METHOD = [
    'carries the note "The order may have been placed, so read the open orders and the recent '
    'order history before placing it again."',
    "The recent order history is get_all_stock_orders; an order that filled is no longer open, "
    "so the open orders alone won't show it.",
]
# The day-order expiry warning, in its paragraph.
GFD_ONLY = [
    "time_in_force is gfd (good for the day); this method refuses gtc (good till cancelled), so a "
    "market order that hasn't filled expires at the close."
]
LIMIT_EXPIRY = [
    "With gfd an order that hasn't filled expires at the close; pass gtc to keep it open."
]
STOP_EXPIRY = [
    "With gfd an order that hasn't filled expires at the close, so a protective stop must pass gtc "
    "to stay in place."
]

RULES: dict[str, list[str]] = {
    "order_buy_market": GFD_ONLY,
    "order_sell_market": GFD_ONLY,
    "order_buy_fractional_by_quantity": GFD_ONLY,
    "order_sell_fractional_by_quantity": GFD_ONLY,
    "order_buy_fractional_by_price": GFD_ONLY,
    "order_sell_fractional_by_price": GFD_ONLY,
    "order_buy_limit": LIMIT_EXPIRY,
    "order_sell_limit": LIMIT_EXPIRY,
    "order_buy_stop_loss": STOP_EXPIRY,
    "order_sell_stop_loss": STOP_EXPIRY,
    "order_buy_stop_limit": STOP_EXPIRY,
    "order_sell_stop_limit": STOP_EXPIRY,
    "order_buy_trailing_stop": STOP_EXPIRY,
    "order_sell_trailing_stop": STOP_EXPIRY,
    "order_trailing_stop": STOP_EXPIRY,
    "order": STOP_EXPIRY,
}
RAISES: set[type[BaseException]] = {
    LoginRequiredError,
    TypeError,
    ValueError,
    DefaultAccountError,
    UnknownSymbolError,
    IncompleteResponseError,
    RequestFailedError,
    UnreadableFieldError,
}

# Each Raises entry refused before the order is sent, with the sentence saying so.
REFUSED_BEFORE_SENDING = {
    "LoginRequiredError": "; nothing is sent.",
    "TypeError": "; nothing is sent.",
    "ValueError": "; no order is sent.",
    "DefaultAccountError": "; no order is sent.",
    "UnknownSymbolError": "; no order is sent.",
    "IncompleteResponseError": "; no order is sent.",
    "UnreadableFieldError": "; no order is sent.",
}
# These refuse every value before the first request; the others can refuse a price off the
# instrument's tick, which is read first.
CHECKED_BEFORE_ANY_REQUEST = [
    "order_buy_market",
    "order_sell_market",
    "order_buy_fractional_by_quantity",
    "order_sell_fractional_by_quantity",
    "order_buy_fractional_by_price",
    "order_sell_fractional_by_price",
]


def doc(cls: type, name: str) -> str:
    return words(inspect.getdoc(getattr(cls, name)) or "")


def test_the_rules_cover_every_method():
    assert sorted(RULES) == sorted(METHODS)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_the_rules_that_apply_to_its_method(cls: type, name: str):
    text = doc(cls, name)

    for rule in RULES[name]:
        assert words(rule) in text, rule


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_request_failed_entry_warns_the_order_may_have_been_placed(cls: type, name: str):
    entry = words(entries(getattr(cls, name))["RequestFailedError"])

    for warning in EVERY_METHOD:
        assert words(warning) in entry, warning


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_raises_section_names_each_error_a_placement_raises(cls: type, name: str):
    assert raised(getattr(cls, name)) == RAISES


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_entry_refused_before_sending_says_nothing_was_sent(cls: type, name: str):
    found = entries(getattr(cls, name))
    expected = dict(REFUSED_BEFORE_SENDING)
    if name in CHECKED_BEFORE_ANY_REQUEST:
        expected["ValueError"] = "; nothing is sent."

    for entry, sentence in expected.items():
        assert sentence in found[entry], entry


@pytest.mark.parametrize("name", METHODS)
def test_the_twins_docstrings_are_equal(name: str):
    assert getattr(Client, name).__doc__ == getattr(AsyncClient, name).__doc__


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("placement"), "greenrobin_stocks"))


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_reference_page_documents_each_method_with_its_rules_under_both_clients(
    page: dict[str, str], client: str
):
    section = page[f"greenrobin_stocks.{client}"]
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}

    for name in METHODS:
        begin = starts[name]
        end = min((start for start in starts.values() if start > begin), default=len(section))
        text = words(section[begin:end])
        for rule in RULES[name]:
            assert words(rule) in text, (name, rule)


# No records of the sub-package's own, nothing remembered


def test_a_placement_and_a_refusal_emit_no_record_of_placements_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, harness_run: HarnessRun
):
    caplog.set_level(logging.DEBUG)
    slots_before = dict(harness_run.client._state._slots)
    answer_placement(http)

    client.order_buy_limit("OCGN", 10, "0.3800")
    with pytest.raises(ValueError, match=r"^quantity"):
        client.order_buy_limit("OCGN", "2.5", "0.3800")

    assert [r for r in caplog.records if within(r.name, _placement.__name__)] == []
    assert harness_run.client._state._slots == slots_before
    assert len(http.calls) == 4


def test_the_sub_package_exports_nothing_and_adds_no_client_docs_or_hook():
    assert _placement.__all__ == []
    assert _placement.CLIENT_DOC == ""
    assert not hasattr(_placement, "construct")


def test_the_mixins_derive_from_the_core_bases():
    assert issubclass(_placement.SyncMethods, SyncCore)
    assert issubclass(_placement.AsyncMethods, AsyncCore)
    assert _placement.SyncMethods is methods.SyncMethods
    assert _placement.AsyncMethods is methods.AsyncMethods


def test_the_calls_place_every_method():
    assert [name for name, _, _ in CALLS] == list(METHODS)


# No removed 3.4.16 name at module level


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_module_level_name_is_a_removed_3_4_16_name(path: Path):
    module = importlib.import_module(f"{_placement.__name__}.{path.stem}")
    if path.stem == "__init__":
        module = _placement

    assert sorted(set(vars(module)) & set(REMOVED_NAMES)) == []


# Imports: the named providers, the sub-package's own modules, nothing else

ALLOWED_PACKAGES = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.numeric_input",
    # UnreadableFieldError, which the pipeline's account-URL guard raises.
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._market_data",
    "greenrobin_stocks._accounts",
    "greenrobin_stocks._stock_orders._history",
    "greenrobin_stocks._stock_orders._placement",
)


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_each_module_imports_only_the_named_providers(path: Path):
    for name in imported(path):
        if within(name, "greenrobin_stocks"):
            assert any(within(name, allowed) for allowed in ALLOWED_PACKAGES), name
        assert name.split(".")[-1] not in ("orders", "globals"), name


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_module_catches_an_exception(path: Path):
    assert not re.search(r"^\s*except\b", path.read_text(encoding="utf-8"), re.MULTILINE)

"""Placement's surface: docstrings, the reference page, no records or state, and module rules."""

import ast
import importlib.util
import inspect
import logging
import re
from pathlib import Path
from types import ModuleType

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    DefaultAccountError,
    IncompleteResponseError,
    LoginRequiredError,
    RequestFailedError,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import REMOVED_NAMES, AsyncCore, SyncCore, check_members
from greenrobin_stocks._stock_orders import _placement
from greenrobin_stocks._stock_orders._placement import (
    generic_methods,
    market_methods,
    priced_methods,
    trailing_methods,
)
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import words
from tests.conftest import HttpMock
from tests.docstring_raises import (
    PLACEMENT_UNEXPECTED_RESPONSE,
    PLACEMENT_UNLISTED_NUMBER,
    PLACEMENT_UNREADABLE_FIELD,
    entries,
    raised,
)
from tests.harness import HarnessRun
from tests.stock_orders.placement.support import CALLS, METHODS, answer_placement

pytestmark = pytest.mark.unit

PLACEMENT_DIR = Path(_placement.__file__).parent
MODULES = sorted(PLACEMENT_DIR.glob("*.py"))
METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)
ORDER_METHOD = re.compile(r"^\s+(?:async )?def order(?:_\w+)?\(", re.MULTILINE)

# Each order-kind module and its methods, in the order _placement's mixins derive from them.
GROUPS = {
    market_methods: {
        "order_buy_market",
        "order_buy_fractional_by_quantity",
        "order_buy_fractional_by_price",
        "order_sell_market",
        "order_sell_fractional_by_quantity",
        "order_sell_fractional_by_price",
    },
    priced_methods: {
        "order_buy_limit",
        "order_buy_stop_loss",
        "order_buy_stop_limit",
        "order_sell_limit",
        "order_sell_stop_loss",
        "order_sell_stop_limit",
    },
    trailing_methods: {
        "order_buy_trailing_stop",
        "order_sell_trailing_stop",
        "order_trailing_stop",
    },
    generic_methods: {"order"},
}
KIND_MODULES = tuple(GROUPS)

# The may-have-been-placed warning every RequestFailedError entry states: the note, then where
# to look.
MAY_HAVE_BEEN_PLACED = [
    'carries the note "The order may have been placed, so read the open orders and the recent '
    'order history before placing it again."',
    "The recent order history is get_all_stock_orders, called with the account_number the order "
    "was placed with; an order that filled is no longer open, so the open orders alone won't "
    "show it.",
]
# The day-order expiry warnings, each in its paragraph.
GFD_ONLY_EXPIRY = [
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

DAY_ORDER_EXPIRY: dict[str, list[str]] = {
    "order_buy_market": GFD_ONLY_EXPIRY,
    "order_sell_market": GFD_ONLY_EXPIRY,
    "order_buy_fractional_by_quantity": GFD_ONLY_EXPIRY,
    "order_sell_fractional_by_quantity": GFD_ONLY_EXPIRY,
    "order_buy_fractional_by_price": GFD_ONLY_EXPIRY,
    "order_sell_fractional_by_price": GFD_ONLY_EXPIRY,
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
    UnexpectedResponseError,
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
    "UnexpectedResponseError": "; no order is sent.",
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


def test_the_expiry_warnings_cover_every_method():
    assert sorted(DAY_ORDER_EXPIRY) == sorted(METHODS)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_its_day_order_expiry_warning(cls: type, name: str):
    text = doc(cls, name)

    for sentence in DAY_ORDER_EXPIRY[name]:
        assert words(sentence) in text, sentence


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_request_failed_entry_warns_the_order_may_have_been_placed(cls: type, name: str):
    entry = words(entries(getattr(cls, name))["RequestFailedError"])

    for warning in MAY_HAVE_BEEN_PLACED:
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


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_the_account_entries(cls: type, name: str):
    found = entries(getattr(cls, name))

    assert found["ValueError"].endswith(PLACEMENT_UNLISTED_NUMBER)
    assert found["UnexpectedResponseError"] == PLACEMENT_UNEXPECTED_RESPONSE
    assert found["UnreadableFieldError"] == PLACEMENT_UNREADABLE_FIELD


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_reference_page_states_each_day_order_expiry_warning_under_both_clients(
    reference_page: dict[str, str], client: str
):
    section = reference_page[f"greenrobin_stocks.{client}"]
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}

    for name in METHODS:
        begin = starts[name]
        end = min((start for start in starts.values() if start > begin), default=len(section))
        text = words(section[begin:end])
        for sentence in DAY_ORDER_EXPIRY[name]:
            assert words(sentence) in text, (name, sentence)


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
    assert _placement.SyncMethods.__bases__ == tuple(m.SyncMethods for m in KIND_MODULES)
    assert _placement.AsyncMethods.__bases__ == tuple(m.AsyncMethods for m in KIND_MODULES)


def test_the_calls_place_every_method():
    assert [name for name, _, _ in CALLS] == list(METHODS)


# The order-kind modules, composed and checked at import


def order_methods(mixin: type) -> set[str]:
    return {name for name in vars(mixin) if name == "order" or name.startswith("order_")}


def test_the_groups_cover_every_method_once():
    names = [name for group in GROUPS.values() for name in group]

    assert sorted(names) == sorted(METHODS)


@pytest.mark.parametrize("module", KIND_MODULES, ids=lambda m: m.__name__.rsplit(".")[-1])
def test_each_kind_module_holds_its_group_and_the_twins(module: ModuleType):
    assert issubclass(module.SyncMethods, SyncCore)
    assert issubclass(module.AsyncMethods, AsyncCore)
    assert order_methods(module.SyncMethods) == GROUPS[module]
    assert order_methods(module.AsyncMethods) == GROUPS[module]


def test_only_the_kind_modules_define_order_methods():
    defining = {
        path.stem for path in MODULES if ORDER_METHOD.search(path.read_text(encoding="utf-8"))
    }

    assert defining == {module.__name__.rsplit(".")[-1] for module in KIND_MODULES}


class DuplicateLimit(SyncCore):
    def order_buy_limit(self) -> None: ...


class SampleMethods(SyncCore):
    pass


def test_a_method_two_mixins_define_fails_naming_it_and_both_owners():
    mixins = [*(m.SyncMethods for m in KIND_MODULES), DuplicateLimit]

    with pytest.raises(TypeError) as raised:
        check_members(SampleMethods, SyncCore, mixins)

    message = str(raised.value)
    assert "'order_buy_limit'" in message
    assert f"{priced_methods.__name__}.SyncMethods" in message
    assert f"{__name__}.DuplicateLimit" in message


def test_the_shipped_composition_passes_its_member_check():
    check_members(_placement.SyncMethods, SyncCore, [m.SyncMethods for m in KIND_MODULES])
    check_members(_placement.AsyncMethods, AsyncCore, [m.AsyncMethods for m in KIND_MODULES])


def called_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def test_the_sub_package_checks_both_mixins_members_at_import():
    tree = ast.parse((PLACEMENT_DIR / "__init__.py").read_text(encoding="utf-8"))
    calls = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and called_name(node.value) == "check_members"
    ]

    assert [ast.unparse(call.args[0]) for call in calls] == ["SyncMethods", "AsyncMethods"]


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
    # The order machinery every order area shares.
    "greenrobin_stocks._orders",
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

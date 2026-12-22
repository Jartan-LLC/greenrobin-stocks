"""The tax-lot sell's surface: signature, convention, docstring, slot fit and module rules.

The sub-package's own members and files only.
"""

import ast
import importlib
import importlib.util
import inspect
import logging
import re
import typing
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    DefaultAccountError,
    IncompleteResponseError,
    LoginRequiredError,
    RequestFailedError,
    StockOrder,
    TaxLotToSell,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import REMOVED_NAMES, AsyncCore, SyncCore
from greenrobin_stocks._stock_orders import _tax_lots
from greenrobin_stocks._stock_orders._tax_lots import methods
from tests.client.imports_support import imported, within
from tests.client.reference_page_support import words
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import (
    PLACEMENT_UNEXPECTED_RESPONSE,
    PLACEMENT_UNLISTED_NUMBER,
    PLACEMENT_UNREADABLE_FIELD,
    entries,
    raised,
)
from tests.harness import HarnessRun
from tests.stock_orders.tax_lots.support import LOTS, SYMBOL, WHOLE_LOTS, answer_sale

pytestmark = pytest.mark.unit

NAME = "order_sell_tax_lot"
TAX_LOTS_DIR = Path(_tax_lots.__file__).parent
MODULES = sorted(TAX_LOTS_DIR.glob("*.py"))
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
MIXINS = [
    pytest.param(methods.SyncMethods, id="SyncMethods"),
    pytest.param(methods.AsyncMethods, id="AsyncMethods"),
]

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = inspect.Parameter.KEYWORD_ONLY
EMPTY = inspect.Parameter.empty

# (symbol, lots, *, limit_price=None, account_number=None, time_in_force="gfd",
# market_hours="regular_hours", ref_id=None).
SIGNATURE = [
    ("symbol", POSITIONAL, EMPTY),
    ("lots", POSITIONAL, EMPTY),
    ("limit_price", KEYWORD, None),
    ("account_number", KEYWORD, None),
    ("time_in_force", KEYWORD, "gfd"),
    ("market_hours", KEYWORD, "regular_hours"),
    ("ref_id", KEYWORD, None),
]


def described(method: object) -> list[tuple[str, object, object]]:
    parameters = list(inspect.signature(method).parameters.values())[1:]  # pyright: ignore[reportArgumentType] -- a method read with getattr
    return [(p.name, p.kind, p.default) for p in parameters]


# The signature, the convention, parity


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_method_has_the_signature_on_both_clients(cls: type):
    assert described(getattr(cls, NAME)) == SIGNATURE


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_annotations_resolve_to_the_contracts_types(cls: type):
    assert typing.get_type_hints(getattr(cls, NAME)) == {
        "symbol": str,
        "lots": Sequence[TaxLotToSell],
        "limit_price": Decimal | str | int | None,
        "account_number": str | None,
        "time_in_force": str,
        "market_hours": str,
        "ref_id": str | None,
        "return": StockOrder,
    }


def test_the_async_twin_is_a_coroutine_and_the_sync_one_isnt():
    assert inspect.iscoroutinefunction(getattr(AsyncClient, NAME))
    assert not inspect.iscoroutinefunction(getattr(Client, NAME))


@pytest.mark.parametrize(
    ("cls", "mixin"),
    [
        pytest.param(Client, methods.SyncMethods, id="Client"),
        pytest.param(AsyncClient, methods.AsyncMethods, id="AsyncClient"),
    ],
)
def test_each_clients_method_is_this_sub_packages(cls: type, mixin: type):
    assert getattr(cls, NAME) is vars(mixin)[NAME]


@pytest.mark.parametrize("mixin", MIXINS)
def test_the_method_follows_the_convention(mixin: type):
    assert_follows_convention(getattr(mixin, NAME))


@pytest.mark.parametrize(
    "options",
    [
        ("0.3900",),
        ("0.3900", None),
        ("0.3900", None, "gtc"),
        ("0.3900", None, "gtc", "regular_hours"),
    ],
    ids=["limit_price", "account_number", "time_in_force", "market_hours"],
)
def test_an_option_passed_by_position_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, options: tuple[object, ...]
):
    answer_sale(http)

    with pytest.raises(TypeError, match="positional argument"):
        getattr(client, NAME)(SYMBOL, WHOLE_LOTS, *options)

    assert http.calls == []


# The docstring

# The day-order expiry warning, in its paragraph.
DAY_ORDER_EXPIRY = [
    "With gfd a limit sell that hasn't filled expires at the close; pass gtc to keep it open.",
]
# The RequestFailedError entry's may-have-been-placed warning, which Sphinx renders in its own
# layout.
MAY_HAVE_BEEN_PLACED = [
    'carries the note "The order may have been placed, so read the open orders and the recent '
    'order history before placing it again; its ref_id is <ref_id>." and its ref_id holds the '
    "ref_id sent.",
    "The recent order history is get_all_stock_orders, called with the account_number the order "
    "was placed with; an order that filled is no longer open, so the open orders alone won't "
    "show it.",
]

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


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_docstring_states_the_day_order_expiry_warning(cls: type):
    text = words(inspect.getdoc(getattr(cls, NAME)) or "")

    for sentence in DAY_ORDER_EXPIRY:
        assert words(sentence) in text, sentence


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_request_failed_entry_warns_the_order_may_have_been_placed(cls: type):
    entry = words(entries(getattr(cls, NAME))["RequestFailedError"])

    for warning in MAY_HAVE_BEEN_PLACED:
        assert words(warning) in entry, warning


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_raises_section_names_each_error_a_tax_lot_sell_raises(cls: type):
    assert raised(getattr(cls, NAME)) == {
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


@pytest.mark.parametrize("cls", CLIENTS)
def test_each_entry_refused_before_sending_says_nothing_was_sent(cls: type):
    found = entries(getattr(cls, NAME))

    for entry, sentence in REFUSED_BEFORE_SENDING.items():
        assert sentence in found[entry], entry


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_docstring_states_the_account_entries(cls: type):
    found = entries(getattr(cls, NAME))

    assert found["ValueError"].endswith(PLACEMENT_UNLISTED_NUMBER)
    assert found["UnexpectedResponseError"] == PLACEMENT_UNEXPECTED_RESPONSE
    assert found["UnreadableFieldError"] == PLACEMENT_UNREADABLE_FIELD


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)
METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_reference_page_states_the_day_order_expiry_warning_under_both_clients(
    reference_page: dict[str, str], client: str
):
    section = reference_page[f"greenrobin_stocks.{client}"]
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}

    begin = starts[NAME]
    end = min((start for start in starts.values() if start > begin), default=len(section))
    text = words(section[begin:end])
    for sentence in DAY_ORDER_EXPIRY:
        assert words(sentence) in text, sentence


# The slot's shape, nothing remembered, no record of its own


def test_the_sub_package_exports_only_the_lot_type_and_adds_no_client_docs_or_hook():
    assert _tax_lots.__all__ == ["TaxLotToSell"]
    assert _tax_lots.CLIENT_DOC == ""
    assert not hasattr(_tax_lots, "construct")


def test_the_mixins_derive_from_the_core_bases_and_are_the_packages():
    assert issubclass(_tax_lots.SyncMethods, SyncCore)
    assert issubclass(_tax_lots.AsyncMethods, AsyncCore)
    assert _tax_lots.SyncMethods is methods.SyncMethods
    assert _tax_lots.AsyncMethods is methods.AsyncMethods


@pytest.mark.parametrize("mixin", MIXINS)
def test_the_mixins_hold_exactly_the_one_public_method(mixin: type):
    assert [name for name in vars(mixin) if not name.startswith("_")] == [NAME]


def test_a_sale_and_a_refusal_emit_no_record_of_their_own_and_remember_nothing(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, harness_run: HarnessRun
):
    caplog.set_level(logging.DEBUG)
    slots_before = dict(harness_run.client._state._slots)
    attributes_before = set(vars(harness_run.client))
    answer_sale(http)

    client.order_sell_tax_lot(SYMBOL, LOTS)
    with pytest.raises(ValueError, match=r"^lots is empty"):
        client.order_sell_tax_lot(SYMBOL, [])

    assert [r for r in caplog.records if within(r.name, _tax_lots.__name__)] == []
    assert harness_run.client._state._slots == slots_before
    assert set(vars(harness_run.client)) == attributes_before
    assert len(http.calls) == 4


# Module rules: no removed 3.4.16 name, imports, no except, the one size noqa


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_module_level_name_is_a_removed_3_4_16_name(path: Path):
    module = (
        _tax_lots
        if path.stem == "__init__"
        else importlib.import_module(f"{_tax_lots.__name__}.{path.stem}")
    )

    assert sorted(set(vars(module)) & set(REMOVED_NAMES)) == []


ALLOWED_PACKAGES = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._inputs.numeric_input",
    "greenrobin_stocks._orders.increments",
    "greenrobin_stocks._orders.ids",
    "greenrobin_stocks._stock_orders._placement",
    "greenrobin_stocks._stock_orders._history",
    "greenrobin_stocks._stock_orders._tax_lots",
)
# Tax lots send no request: from the request slot they take only the JSONValue alias, from
# its root module by that exact name, never a submodule.
REQUEST_ROOT = "greenrobin_stocks._request"
REQUEST_NAMES = {"JSONValue"}


def request_root_names(path: Path) -> set[str]:
    """The names ``path`` imports from the request slot's root module.

    Importing the module itself counts as importing every name it has.
    """
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module == REQUEST_ROOT:
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module == "greenrobin_stocks":
            names.update("*" for alias in node.names if alias.name == "_request")
        elif isinstance(node, ast.Import):
            names.update("*" for alias in node.names if alias.name == REQUEST_ROOT)
    return names


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_each_module_imports_only_the_named_providers(path: Path):
    for name in imported(path):
        if within(name, "greenrobin_stocks"):
            assert name == REQUEST_ROOT or any(
                within(name, allowed) for allowed in ALLOWED_PACKAGES
            ), name
    assert request_root_names(path) <= REQUEST_NAMES


def test_the_lot_fields_take_json_value_from_the_request_root():
    assert request_root_names(TAX_LOTS_DIR / "lots.py") == REQUEST_NAMES


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_module_catches_an_exception(path: Path):
    assert not re.search(r"^\s*except\b", path.read_text(encoding="utf-8"), re.MULTILINE)


SIZE_NOQA = re.compile(r"noqa: [^\n]*\b(PLR0911|PLR0912|PLR0913|PLR0915|PLR0917|C901)\b")
METHOD_NOQA = "# noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)"


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_the_only_size_noqa_is_the_methods_argument_count(path: Path):
    lines = [
        line for line in path.read_text(encoding="utf-8").splitlines() if SIZE_NOQA.search(line)
    ]

    if path.name == "methods.py":
        assert len(lines) == 2
        assert all(f"def {NAME}(  {METHOD_NOQA}" in line for line in lines), lines
    else:
        assert lines == []

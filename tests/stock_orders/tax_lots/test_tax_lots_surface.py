"""The tax-lot sell's surface: signature, convention, docstring, slot fit and module rules.

The sub-package's own members and files only.
"""

import importlib
import importlib.util
import inspect
import logging
import re
import typing
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, StockOrder
from greenrobin_stocks._core import REMOVED_NAMES, AsyncCore, SyncCore
from greenrobin_stocks._stock_orders import _tax_lots
from greenrobin_stocks._stock_orders._tax_lots import methods
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import build_page, sections, words
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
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
# market_hours="regular_hours").
SIGNATURE = [
    ("symbol", POSITIONAL, EMPTY),
    ("lots", POSITIONAL, EMPTY),
    ("limit_price", KEYWORD, None),
    ("account_number", KEYWORD, None),
    ("time_in_force", KEYWORD, "gfd"),
    ("market_hours", KEYWORD, "regular_hours"),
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
        "lots": Sequence[Mapping[str, object]],
        "limit_price": Decimal | str | int | None,
        "account_number": str | None,
        "time_in_force": str,
        "market_hours": str,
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

PROSE = [
    "lots holds the lots to sell, each a mapping with exactly two keys: open_lot_id, the lot's "
    "open_lot_id as get_tax_lots returns it, and quantity, the number of shares to sell from "
    "that lot.",
    "The order's quantity is the sum of the lots' quantities, exact.",
    "Without limit_price the order is a market sell; with it, a limit sell at that price or "
    "better.",
    "A market sell takes gfd, the default, and gtc is refused for it; a limit sell takes either.",
    "With gfd a limit sell that hasn't filled expires at the close; pass gtc to keep it open.",
    "A market sell is refused in any other session before anything is sent, since the library "
    "sends only limit orders outside regular hours.",
    "A limit sell, or a sell outside regular hours, takes whole shares in each lot: a fractional "
    "lot quantity is refused, even when the lots' total is whole.",
    "A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the "
    "instrument has a min_tick_size, a price is also a whole multiple of it.",
    "A price off its increment is refused with ValueError and never rounded.",
    "With no account_number, the order goes to the account Robinhood marks as the default; "
    "DefaultAccountError is raised when the listing marks none or several.",
    "Each argument is checked on its own before anything is sent. The check that needs "
    "the instrument's tick runs after that read and before the order is sent.",
    "Robinhood, not the library, refuses a lot that isn't open, is another stock's, or lacks "
    "the quantity asked",
    "The order Robinhood accepted, as a StockOrder.",
]
# The Args and Raises entries, which Sphinx renders in its own layout.
SECTIONS = [
    "LoginRequiredError: The client isn't logged in; nothing is sent.",
    "TypeError: symbol or account_number isn't a str; lots isn't a list or tuple, or an entry "
    "isn't a mapping; an open_lot_id isn't a str; or a number is a float, a bool or another "
    "refused type; nothing is sent.",
    "ValueError: The symbol is empty or holds a comma; lots is empty, an entry lacks open_lot_id "
    "or quantity or has another key, or an open_lot_id is blank or in two entries;",
    "a lot's quantity has more than 6 decimal places, or is fractional on a limit sell or "
    "outside regular hours; time_in_force is gtc without limit_price; market_hours isn't "
    "regular_hours without limit_price; the price is off its increment or the instrument's tick.",
    "DefaultAccountError: Without account_number, the listing marks none or several accounts "
    "as the default; no order is sent.",
    "UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.",
    "RequestFailedError: A request failed, the order's one POST included: RequestRefusedError "
    "gives Robinhood's status and body. A failure of the POST after it was sent, such as a 5xx, "
    'a read or write timeout or a dropped connection, carries the note "The order may have been '
    'placed, so read the open orders and the recent order history before placing it again." in '
    "__notes__; a 4xx refusal and a POST never sent, such as a refused connection, carry none. "
    "A success reply to the POST that can't be read as an order, or has no order id, raises "
    "UnexpectedResponseError with the status and the reply as body, its message ending with the "
    "same advice. Only a 401 resends the POST, once, with the same body and ref_id, after the "
    "session is renewed. The recent order history is get_all_stock_orders; an order that filled "
    "is no longer open, so the open orders alone won't show it.",
    "UnreadableFieldError: A read before the order's POST answered with a value a field can't "
    "read; no order is sent.",
]


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_docstring_states_each_rule_of_a_tax_lot_sell(cls: type):
    text = words(inspect.getdoc(getattr(cls, NAME)) or "")

    for rule in [*PROSE, *SECTIONS]:
        assert words(rule) in text, rule


def test_the_twins_docstrings_are_equal():
    assert getattr(Client, NAME).__doc__ == getattr(AsyncClient, NAME).__doc__


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)
METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("tax_lots"), "greenrobin_stocks"))


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_reference_page_documents_the_method_with_its_rules_under_both_clients(
    page: dict[str, str], client: str
):
    section = page[f"greenrobin_stocks.{client}"]
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}

    begin = starts[NAME]
    end = min((start for start in starts.values() if start > begin), default=len(section))
    text = words(section[begin:end])
    for rule in PROSE:
        assert words(rule) in text, rule


# The slot's shape, nothing remembered, no record of its own


def test_the_sub_package_exports_nothing_and_adds_no_client_docs_or_hook():
    assert _tax_lots.__all__ == []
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
    "greenrobin_stocks._models.numeric_input",
    "greenrobin_stocks._stock_orders._placement",
    "greenrobin_stocks._stock_orders._history",
    "greenrobin_stocks._stock_orders._tax_lots",
)
# The JSONValue alias's one definition: the only name taken from the request slot.
REQUEST_VALUES = "greenrobin_stocks._request.values"


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_each_module_imports_only_the_named_providers(path: Path):
    for name in imported(path):
        if within(name, "greenrobin_stocks"):
            assert name == REQUEST_VALUES or any(
                within(name, allowed) for allowed in ALLOWED_PACKAGES
            ), name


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

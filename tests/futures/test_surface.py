"""The futures reads' public surface: names, parameters, exports, the guard.

Every assertion is about this package's own names. The whole-surface test
(``tests/client/test_surface.py``) also checks every method and exported class here against
the convention, and the two clients' parity, with no edit.
"""

import dataclasses
import importlib
import inspect
import pkgutil
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    GreenrobinStocksError,
    IncompleteResponseError,
    LoginRequiredError,
    MultipleProductAccountsError,
    RequestFailedError,
    UnexpectedResponseError,
    UnknownContract,
    UnknownContractError,
    UnreadableFieldError,
    _futures,
)
from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._futures._reads import (
    checks,
    event_contract_routines,
    futures_requests,
    futures_routines,
)
from tests.conftest import HttpMock
from tests.docstring_raises import entries
from tests.futures.support import check_raises_exactly, on_client

pytestmark = pytest.mark.unit

ID = "f0f0f0f0-0000-4000-8000-000000000001"

# Each read method built, with its leading parameter.
METHODS = {
    "get_futures_contract": "symbol",
    "get_futures_contract_by_id": "contract_id",
    "get_futures_contracts": None,
    "get_futures_quote": "symbol",
    "get_futures_quote_by_id": "contract_id",
    "get_futures_quotes_by_id": "contract_ids",
    "get_event_contract_quote_by_id": "contract_id",
    "get_event_contract_quotes_by_id": "contract_ids",
}
# The account reads: each method takes no parameter.
ACCOUNT_METHODS = (
    "load_futures_profile",
    "get_all_futures_positions",
    "get_all_futures_orders",
    "get_futures_pnl",
    "load_event_contract_profile",
    "get_all_event_contract_positions",
    "get_all_event_contract_orders",
)
# What each read method's Raises section names, exactly.
Raised = set[type[BaseException]]
_READ_RAISES: Raised = {
    LoginRequiredError,
    RequestFailedError,
    TypeError,
    ValueError,
    UnreadableFieldError,
}
_LISTING_RAISES: Raised = _READ_RAISES | {UnexpectedResponseError}
_LOOKUP_RAISES: Raised = _LISTING_RAISES | {IncompleteResponseError, UnknownContractError}
_QUOTES_RAISES: Raised = _READ_RAISES | {UnexpectedResponseError}
METHOD_RAISES: dict[str, Raised] = {
    "get_futures_contract": _LOOKUP_RAISES,
    "get_futures_contract_by_id": _LOOKUP_RAISES,
    "get_futures_contracts": _LISTING_RAISES,
    "get_futures_quote": _LOOKUP_RAISES,
    "get_futures_quote_by_id": _QUOTES_RAISES | {UnknownContractError},
    "get_futures_quotes_by_id": _QUOTES_RAISES,
    "get_event_contract_quote_by_id": _QUOTES_RAISES | {UnknownContractError},
    "get_event_contract_quotes_by_id": _QUOTES_RAISES,
}
_PROFILE_RAISES: Raised = {
    LoginRequiredError,
    MultipleProductAccountsError,
    RequestFailedError,
    UnexpectedResponseError,
    UnreadableFieldError,
}
_ACCOUNT_READ_RAISES: Raised = _PROFILE_RAISES | {IncompleteResponseError}
ACCOUNT_RAISES: dict[str, Raised] = {
    "load_futures_profile": _PROFILE_RAISES,
    "get_all_futures_positions": _ACCOUNT_READ_RAISES,
    "get_all_futures_orders": _ACCOUNT_READ_RAISES,
    "get_futures_pnl": _ACCOUNT_READ_RAISES,
    "load_event_contract_profile": _PROFILE_RAISES,
    "get_all_event_contract_positions": _ACCOUNT_READ_RAISES,
    "get_all_event_contract_orders": _ACCOUNT_READ_RAISES,
}
EXPORTS = {
    "UnknownContractError": "exception",
    "UnknownContract": "type",
    "FuturesContract": "model",
    "FuturesQuote": "model",
    "EventContractQuote": "model",
    "FuturesAccount": "model",
    "FuturesPosition": "model",
    "FuturesOrder": "model",
    "FuturesPnl": "model",
    "EventContractAccount": "model",
    "EventContractPosition": "model",
    "EventContractOrderLeg": "model",
    "EventContractOrder": "model",
}
# Names of reads no known endpoint serves: no futures lookup of several symbols; for event
# contracts no lookup, listing or symbol form.
ABSENT_METHODS = (
    "get_futures_quotes",
    "get_event_contract_contract",
    "get_event_contract_contract_by_id",
    "get_event_contract_contracts",
    "get_event_contract_quote",
    "get_event_contract_quotes",
    # One order isn't shown for either product, P&L not for event contracts; no
    # open-orders read: the event-contract filter isn't shown, and which futures states are
    # open isn't.
    "get_futures_order_info",
    "get_event_contract_order_info",
    "get_event_contract_pnl",
    "get_all_open_futures_orders",
    "get_all_open_event_contract_orders",
)
ABSENT_EXPORTS = (
    "EventContract",
    "FuturesAmount",
    "FuturesOrderLeg",
    "FuturesRealizedPnl",
    "EventContractTickRange",
    "FuturesTickRange",
    "UnknownContractOrderError",
    "EventContractPnl",
)
ABSENT_ROUTINES = {
    futures_routines: ("read_futures_quotes", "read_futures_order"),
    event_contract_routines: (
        "read_event_contract_contract",
        "read_event_contract_contract_by_id",
        "read_event_contract_contracts",
        "read_event_contract_quote",
        "read_event_contract_quotes",
        "event_contract_price_ticks",
        "event_contract_quantity_step",
        "read_event_contract_order",
        "read_event_contract_pnl",
    ),
}
# The routines the futures orders import from the reads.
SHARED_ROUTINES = {
    futures_routines: (
        "read_futures_contract",
        "read_futures_contract_by_id",
        "read_futures_orders",
    ),
    futures_requests: ("resolve_futures_account",),
    event_contract_routines: ("resolve_event_contract_account", "read_event_contract_orders"),
}
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


# Names and parameters, the same on both clients


@pytest.mark.parametrize("name", METHODS)
def test_each_method_is_on_both_clients_with_the_same_parameters(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert inspect.signature(sync).parameters == inspect.signature(coroutine).parameters


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_takes_its_leading_parameter_and_no_info(cls: type, name: str):
    parameters = list(inspect.signature(getattr(cls, name)).parameters.values())[1:]

    leading = METHODS[name]
    if leading is not None:
        assert parameters[0].name == leading
        assert parameters[0].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        assert parameters[0].default is inspect.Parameter.empty
    assert "info" not in {p.name for p in parameters}
    assert "account_number" not in {p.name for p in parameters}


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_listing_criteria_are_keyword_only_and_optional(cls: type[Client] | type[AsyncClient]):
    parameters = list(inspect.signature(cls.get_futures_contracts).parameters.values())[1:]

    assert [(p.name, p.kind, p.default) for p in parameters] == [
        ("contract_ids", inspect.Parameter.KEYWORD_ONLY, None),
        ("product_ids", inspect.Parameter.KEYWORD_ONLY, None),
    ]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_documents_what_it_raises(cls: type, name: str):
    check_raises_exactly(getattr(cls, name), METHOD_RAISES[name])


def test_each_read_method_has_its_raises_set():
    assert list(METHOD_RAISES) == list(METHODS)
    assert list(ACCOUNT_RAISES) == list(ACCOUNT_METHODS)


def _lists_one_more() -> None:
    """Stand in for a method whose Raises lists one exception more than expected.

    Raises:
        TypeError: Stands in.
        ValueError: Stands in.
        KeyError: The one more.
    """


def _lists_one_fewer() -> None:
    """Stand in for a method whose Raises leaves one expected exception out.

    Raises:
        TypeError: Stands in.
    """


@pytest.mark.parametrize(
    ("function", "differing"),
    [
        pytest.param(_lists_one_more, r"extra \['KeyError'\], missing \[\]", id="extra"),
        pytest.param(_lists_one_fewer, r"extra \[\], missing \['ValueError'\]", id="missing"),
    ],
)
def test_the_exact_raises_check_fails_on_a_different_list(
    function: Callable[..., object], differing: str
):
    with pytest.raises(AssertionError, match=f"^{function.__qualname__} Raises: {differing}$"):
        check_raises_exactly(function, {TypeError, ValueError})


# The refused characters, as the check's docstring lists them, follow the check


def _refused_sentence() -> str:
    """What ``checked_identifier`` refuses, built from its tuples in its docstring's words."""
    # The docstring names the backslash in words, first; every other character in its order.
    refused = sorted(checks._REFUSED, key=lambda character: character != "\\")
    named = ["a backslash" if c == "\\" else f"``{c}``" for c in refused]
    listed = f"{', '.join(named[:-1])} or {named[-1]}"
    dots = " or ".join(f"``{segment}``" for segment in checks._DOT_SEGMENTS)
    return f"holds whitespace, a control character, {listed}, or is {dots}"


def _collapsed(doc: str | None) -> str:
    return " ".join((doc or "").split())


def test_the_check_lists_what_it_refuses():
    assert _refused_sentence() in _collapsed(inspect.getdoc(checks.checked_identifier))


@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_each_account_method_is_on_both_clients_with_no_parameter(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert list(inspect.signature(sync).parameters) == ["self"]
    assert list(inspect.signature(coroutine).parameters) == ["self"]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_each_account_method_documents_what_it_raises(cls: type, name: str):
    check_raises_exactly(getattr(cls, name), ACCOUNT_RAISES[name])


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", ACCOUNT_METHODS)
def test_each_account_method_names_several_accounts_and_an_unreadable_listing(cls: type, name: str):
    found = entries(getattr(cls, name))
    product = "futures" if "futures" in name else "event-contract"

    assert f"several {product} accounts" in found["MultipleProductAccountsError"]
    assert "a page" in found["UnexpectedResponseError"].lower()
    assert "account entry isn't an object" in found["UnexpectedResponseError"]


@pytest.mark.parametrize(
    "routine",
    [futures_routines.read_futures_orders, event_contract_routines.read_event_contract_orders],
)
def test_the_orders_routines_take_the_account_and_no_open_only_flag(routine: Callable[..., Any]):
    assert list(inspect.signature(routine).parameters) == ["state", "account"]


# Own classes exported; the names of reads not built absent


@pytest.mark.parametrize("name", EXPORTS)
def test_each_class_is_exported_from_the_slot_and_the_package(name: str):
    assert name in greenrobin_stocks.__all__
    assert name in _futures.__all__
    value = getattr(greenrobin_stocks, name)
    assert isinstance(value, type)
    assert value is getattr(_futures, name)
    assert inspect.getdoc(value)


def test_the_exception_derives_from_the_base_only():
    assert UnknownContractError.__bases__ == (GreenrobinStocksError,)


def test_the_report_is_a_frozen_dataclass():
    assert dataclasses.is_dataclass(UnknownContract)
    assert [f.name for f in dataclasses.fields(UnknownContract)] == [
        "product",
        "contract_id",
    ]
    with pytest.raises(dataclasses.FrozenInstanceError):
        UnknownContract("futures", contract_id=ID).product = "x"  # type: ignore[misc]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", ABSENT_METHODS)
def test_an_unbuilt_method_is_absent(cls: type, name: str):
    assert not hasattr(cls, name)


@pytest.mark.parametrize("name", ABSENT_EXPORTS)
def test_an_unbuilt_class_is_absent(name: str):
    assert name not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, name)


@pytest.mark.parametrize(
    ("module", "name"), [(m, n) for m, names in ABSENT_ROUTINES.items() for n in names]
)
def test_an_unbuilt_routine_is_absent(module: Any, name: str):
    assert not hasattr(module, name)


@pytest.mark.parametrize(
    ("module", "name"), [(m, n) for m, names in SHARED_ROUTINES.items() for n in names]
)
def test_each_shared_routine_exists_and_is_private(module: Any, name: str):
    assert inspect.isfunction(getattr(module, name))
    assert name not in greenrobin_stocks.__all__


def test_the_futures_name_header_and_account_read_share_one_module():
    home = futures_requests.__name__

    assert futures_routines.resolve_futures_account.__module__ == home
    assert futures_routines.PRODUCT is futures_requests.PRODUCT
    assert dict(futures_requests.HEADERS) == {"Rh-Contract-Protected": "true"}
    assert [m.__name__ for m in _futures_modules() if hasattr(m, "HEADERS")] == [home]


def test_the_futures_header_is_named_only_where_it_is_bound_and_in_the_event_contract_note():
    package = Path(greenrobin_stocks.__file__).parent

    naming = sorted(
        path.relative_to(package).as_posix()
        for path in package.rglob("*.py")
        if "Rh-Contract-Protected" in path.read_text(encoding="utf-8")
    )

    assert naming == [
        "_futures/_reads/event_contract_routines.py",
        "_futures/_reads/futures_requests.py",
    ]


# No own name is a name 3.4.16 exported


def _futures_modules() -> list[ModuleType]:
    names = [m.name for m in pkgutil.walk_packages(_futures.__path__, f"{_futures.__name__}.")]
    return [_futures, *(importlib.import_module(name) for name in names)]


def test_no_module_level_name_under_the_slot_is_a_removed_name():
    defined: set[str] = {name for module in _futures_modules() for name in vars(module)}

    assert defined & set(REMOVED_NAMES) == set()
    assert {*METHODS, *ACCOUNT_METHODS, *EXPORTS} & set(REMOVED_NAMES) == set()


# The guard: every method refuses a client not logged in, before any request

CALLS: list[Any] = [
    pytest.param(on_client(lambda c: c.get_futures_contract("ESZ26")), id="get_futures_contract"),
    pytest.param(
        on_client(lambda c: c.get_futures_contract_by_id(ID)), id="get_futures_contract_by_id"
    ),
    pytest.param(
        on_client(lambda c: c.get_futures_contracts(contract_ids=ID)), id="get_futures_contracts"
    ),
    pytest.param(on_client(lambda c: c.get_futures_quote("ESZ26")), id="get_futures_quote"),
    pytest.param(on_client(lambda c: c.get_futures_quote_by_id(ID)), id="get_futures_quote_by_id"),
    pytest.param(
        on_client(lambda c: c.get_futures_quotes_by_id([ID])), id="get_futures_quotes_by_id"
    ),
    pytest.param(
        on_client(lambda c: c.get_event_contract_quote_by_id(ID)),
        id="get_event_contract_quote_by_id",
    ),
    pytest.param(
        on_client(lambda c: c.get_event_contract_quotes_by_id([ID])),
        id="get_event_contract_quotes_by_id",
    ),
    *(
        pytest.param(on_client(lambda c, n=name: getattr(c, n)()), id=name)
        for name in ACCOUNT_METHODS
    ),
]


def test_the_guard_covers_every_method():
    assert [param.id for param in CALLS] == [*METHODS, *ACCOUNT_METHODS]


@pytest.mark.parametrize("call", CALLS)
def test_each_method_needs_a_logged_in_client(
    logged_out_client: Client, http: HttpMock, call: Callable[[Client], object]
):
    with pytest.raises(
        LoginRequiredError, match=r"needs a logged-in client: call login\(\) first$"
    ):
        call(logged_out_client)

    assert http.calls == []


# The exception and the report name what was asked


def test_the_exception_for_a_symbol():
    error = UnknownContractError(product="futures", symbol="ESZ26")

    assert (error.product, error.symbol, error.contract_id) == ("futures", "ESZ26", None)
    assert error.args == ("no futures contract has the symbol 'ESZ26'",)


def test_the_exception_for_an_id():
    error = UnknownContractError(product="event contracts", contract_id=ID)

    assert (error.product, error.symbol, error.contract_id) == ("event contracts", None, ID)
    assert error.args == (f"no event contract has the id {ID!r}",)


@pytest.mark.parametrize(
    "arguments", [{}, {"symbol": "ESZ26", "contract_id": ID}], ids=["neither", "both"]
)
def test_the_exception_for_a_missing_contract_takes_exactly_one_value(
    arguments: dict[str, Any],
):
    with pytest.raises(
        TypeError, match=r"^give exactly one of symbol and contract_id for a missing contract$"
    ):
        UnknownContractError(product="futures", **arguments)

"""The position, event and history methods' surface on both clients."""

import datetime
import inspect
import re
from collections.abc import Sequence
from decimal import Decimal
from inspect import Parameter
from pathlib import Path
from typing import Any, Literal, Unpack

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    OptionAggregatePosition,
    OptionAggregatePositionLeg,
    OptionEvent,
    OptionHistoricalBar,
    OptionHistoricalsKeywords,
    OptionPosition,
)
from greenrobin_stocks._options import _positions
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import entries, raised
from tests.options.positions.fixtures import CONTRACT

pytestmark = pytest.mark.unit

POSITIONAL = Parameter.POSITIONAL_OR_KEYWORD
REQUIRED = Parameter.empty
ACCOUNT: list[tuple[str, object, object, object]] = [
    ("account_number", Parameter.KEYWORD_ONLY, None, str | Sequence[str] | None)
]
# Each method's parameters after self, as (name, kind, default, annotation), and its result.
METHODS: dict[str, tuple[list[tuple[str, object, object, object]], object]] = {
    "get_all_option_positions": (ACCOUNT, list[OptionPosition]),
    "get_open_option_positions": (ACCOUNT, list[OptionPosition]),
    "get_aggregate_positions": (ACCOUNT, list[OptionAggregatePosition]),
    "get_aggregate_open_positions": (ACCOUNT, list[OptionAggregatePosition]),
    "get_events": ([("symbol", POSITIONAL, REQUIRED, str), *ACCOUNT], list[OptionEvent]),
    "get_option_historicals": (
        [
            ("symbol", POSITIONAL, REQUIRED, str),
            ("expiration_date", POSITIONAL, REQUIRED, str | datetime.date),
            ("strike_price", POSITIONAL, REQUIRED, Decimal | str | int),
            ("option_type", POSITIONAL, REQUIRED, str),
            ("options", Parameter.VAR_KEYWORD, REQUIRED, Unpack[OptionHistoricalsKeywords]),
        ],
        list[OptionHistoricalBar],
    ),
}
POSITION_READS = [
    "get_all_option_positions",
    "get_open_option_positions",
    "get_aggregate_positions",
    "get_aggregate_open_positions",
]
ACCOUNT_READS = [*POSITION_READS, "get_events"]
SIZE_RULES = re.compile(r"noqa[^\n]*\b(PLR0911|PLR0912|PLR0913|PLR0915)\b")


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("mixin", [_positions.SyncMethods, _positions.AsyncMethods])
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_on_both_clients(name: str):
    sync_method = getattr(Client, name)
    async_method = getattr(AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert inspect.iscoroutinefunction(async_method)
    assert not inspect.iscoroutinefunction(sync_method)


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_the_contract_parameters_and_result(name: str):
    parameters, result = METHODS[name]
    signature = inspect.signature(getattr(Client, name))

    assert [(p.name, p.kind, p.default, p.annotation) for p in signature.parameters.values()][
        1:
    ] == parameters
    assert "info" not in signature.parameters
    assert signature.return_annotation == result


@pytest.mark.parametrize("name", POSITION_READS)
def test_a_read_refuses_info_and_a_positional_account_number(
    name: str, client: Client, http: HttpMock
):
    read: Any = getattr(client, name)

    with pytest.raises(TypeError):
        read(info="x")
    with pytest.raises(TypeError):
        read("511111111")

    assert http.calls == []


def test_events_refuse_info_and_a_positional_account_number(client: Client, http: HttpMock):
    with pytest.raises(TypeError):
        client.get_events("AAPL", info="x")  # pyright: ignore[reportCallIssue]
    with pytest.raises(TypeError):
        client.get_events("AAPL", "511111111")  # pyright: ignore[reportCallIssue]

    assert http.calls == []


def test_historicals_refuse_info_and_a_positional_interval(client: Client, http: HttpMock):
    with pytest.raises(TypeError):
        client.get_option_historicals("AAPL", *CONTRACT, info="x")  # pyright: ignore[reportCallIssue]
    with pytest.raises(TypeError):
        client.get_option_historicals("AAPL", *CONTRACT, "day")  # pyright: ignore[reportCallIssue]

    assert http.calls == []


def test_the_keyword_class_has_three_optional_keys_typed_by_their_lists():
    assert OptionHistoricalsKeywords.__optional_keys__ == {"interval", "span", "bounds"}
    assert OptionHistoricalsKeywords.__required_keys__ == frozenset()
    assert OptionHistoricalsKeywords.__annotations__ == {
        "interval": Literal["5minute", "10minute", "hour", "day", "week"],
        "span": Literal["day", "week", "year", "5year"],
        "bounds": Literal["extended", "regular", "trading"],
    }


@pytest.mark.parametrize(
    "obj",
    [
        OptionPosition,
        OptionAggregatePosition,
        OptionAggregatePositionLeg,
        OptionHistoricalBar,
        OptionHistoricalsKeywords,
        *(getattr(mixin, name) for name in METHODS for mixin in (Client, AsyncClient)),
    ],
    ids=str,
)
def test_each_method_and_class_is_documented(obj: object):
    assert inspect.getdoc(obj)


@pytest.mark.parametrize(
    "obj", [Client.get_option_historicals, OptionHistoricalsKeywords], ids=["method", "class"]
)
def test_the_historicals_documentation_names_each_value_and_default(obj: object):
    doc = inspect.getdoc(obj)
    assert doc is not None
    for value in (
        "5minute",
        "10minute",
        "hour",
        "day",
        "week",
        "year",
        "5year",
        "extended",
        "regular",
        "trading",
    ):
        assert f"``{value!r}``".replace("'", '"') in doc, value
    for name, default in (("interval", "hour"), ("span", "week"), ("bounds", "regular")):
        # A key's own line, ``- ``name``:`` in the method's list, ``name:`` in Attributes.
        line = rf"^\s*(- ``)?{name}(``)?: .*, default ``\"{default}\"``;"
        assert re.search(line, doc, re.MULTILINE), name


@pytest.mark.parametrize(
    "path", sorted(Path(_positions.__file__).parent.glob("*.py")), ids=lambda p: p.name
)
def test_no_module_silences_a_size_rule(path: Path):
    assert SIZE_RULES.search(path.read_text(encoding="utf-8")) is None


# The account reads' docstrings

LISTING_RAISES = {
    "LoginRequiredError",
    "TypeError",
    "ValueError",
    "DefaultAccountError",
    "UnreadableFieldError",
    "UnexpectedResponseError",
    "RequestFailedError",
}
RAISES: dict[str, set[str]] = {
    **dict.fromkeys(POSITION_READS, LISTING_RAISES),
    "get_events": {*LISTING_RAISES, "UnknownSymbolError", "IncompleteResponseError"},
}
ACCOUNT_ARG = (
    "The account or accounts to read (a ``str``, or a sequence of ``str``); ``None`` "
    "reads the default account."
)
RETURNS_ORDER = (
    "in the order of the accounts given, each account's records in Robinhood's order; "
    "``[]`` when there is none."
)
SUMMARY = re.compile(
    r"^Read the default account's [a-z ]+, or those of the account or accounts given\.$"
)


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", ACCOUNT_READS)
def test_each_account_read_names_the_exceptions_it_raises(cls: type, name: str):
    assert {exception.__name__ for exception in raised(getattr(cls, name))} == RAISES[name]


@pytest.mark.parametrize("name", METHODS)
def test_each_async_docstring_equals_its_sync_twin(name: str):
    assert inspect.getdoc(getattr(AsyncClient, name)) == inspect.getdoc(getattr(Client, name))


@pytest.mark.parametrize("name", ACCOUNT_READS)
def test_each_account_read_documents_the_default_and_the_accounts_given(name: str):
    method = getattr(Client, name)
    doc = inspect.getdoc(method) or ""

    assert entries(method, "Args")["account_number"] == ACCOUNT_ARG
    assert RETURNS_ORDER in " ".join(doc.split())
    assert "every account" not in doc


@pytest.mark.parametrize("name", POSITION_READS)
def test_each_position_read_says_which_accounts_it_covers(name: str):
    doc = " ".join((inspect.getdoc(getattr(Client, name)) or "").split())

    assert "The read covers the default account, or the account or accounts given:" in doc


# The open reads' summaries never named the accounts read, so they stay.
@pytest.mark.parametrize(
    "name", ["get_all_option_positions", "get_aggregate_positions", "get_events"]
)
def test_the_summary_names_the_default_and_the_accounts_given(name: str):
    summary = (inspect.getdoc(getattr(Client, name)) or "").splitlines()[0]

    assert SUMMARY.match(summary), summary


def test_the_events_case_of_an_unreadable_account_is_stated():
    case = (
        "an event's ``account`` isn't an account URL whose number is ASCII letters and digits, "
        'absent, null and ``""`` included'
    )

    assert case in entries(Client.get_events)["UnexpectedResponseError"]


@pytest.mark.parametrize(
    ("name", "record"),
    [
        ("get_all_option_positions", "position"),
        ("get_open_option_positions", "position"),
        ("get_aggregate_positions", "strategy"),
        ("get_aggregate_open_positions", "strategy"),
    ],
)
def test_each_position_read_states_its_account_check(name: str, record: str):
    assert entries(getattr(Client, name))["UnexpectedResponseError"].endswith(
        f", or a {record} is of an account not asked for, or names none."
    )

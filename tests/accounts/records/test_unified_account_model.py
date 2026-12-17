"""The unified account's models: typed from the recorded shape only, and its edge cases.

``RECORDED_PATHS`` holds the paths and JSON types recorded from live bonfire ``accounts/unified/``
answers, copied once: the models must declare exactly its paths but the null-only ones, each
typed by its recorded JSON type, a decimal string as a ``Decimal``. The edge cases run through
``load_phoenix_account`` on both clients.
"""

import datetime
import inspect
import re
import typing
from decimal import Decimal

import pytest

from greenrobin_stocks import (
    Client,
    Money,
    UnifiedAccount,
    UnifiedAccountCrypto,
    UnifiedAccountEquities,
    UnifiedAccountMarginHealth,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import Model, build, declared_fields
from tests.accounts.records.support import (
    SECOND,
    UNIFIED,
    accounts,
    answer_listing,
    unified_items,
)
from tests.conftest import HttpMock
from tests.declared_keys import assert_kept_in_raw
from tests.support import edited

pytestmark = pytest.mark.unit

# The recorded types; a path two captures disagree on is given the non-null type it was seen with.
MONEY, TEXT, BOOL, TIME, OBJECT, NULL = "money", "string", "bool", "timestamp", "object", "null"
NUMBER = "decimal string"
RECORDED_PATHS: dict[str, str] = {
    "account_buying_power": MONEY,
    "account_number": TEXT,
    "advisory_account_variant": NULL,
    "agentic_allowed": BOOL,
    "agentic_audience": TEXT,
    "brokerage_account_type": TEXT,
    "buying_power_display_currency": NULL,
    "cash_available_from_instant_deposits": MONEY,
    "cash_held_for_currency_orders": MONEY,
    "cash_held_for_dividends": MONEY,
    "cash_held_for_equity_orders": MONEY,
    "cash_held_for_options_collateral": MONEY,
    "cash_held_for_orders": MONEY,
    "cash_held_for_restrictions": MONEY,
    "created_at": TIME,
    "crypto": OBJECT,
    "crypto.equity": MONEY,
    "crypto.market_value": MONEY,
    "crypto.opened_at": TIME,
    "crypto_buying_power": MONEY,
    "equities": OBJECT,
    "equities.active_subscription_id": TEXT,
    "equities.apex_account_number": NULL,
    "equities.available_margin": NULL,
    "equities.equity": MONEY,
    "equities.margin_maintenance": MONEY,
    "equities.market_value": MONEY,
    "equities.opened_at": TIME,
    "equities.rhs_account_number": TEXT,
    "equities.total_margin": MONEY,
    "extended_hours_portfolio_equity": MONEY,
    "has_futures_account": BOOL,
    "instant_allocated": MONEY,
    "is_original": BOOL,
    "levered_amount": MONEY,
    "management_type": TEXT,
    "margin_health": OBJECT,
    "margin_health.margin_buffer": NUMBER,
    "margin_health.margin_buffer_amount": NULL,
    "margin_health.margin_health_state": TEXT,
    "near_margin_call": BOOL,
    "nickname": TEXT,
    "off_intraday_account_buying_power": NULL,
    "options_buying_power": MONEY,
    "portfolio_equity": MONEY,
    "portfolio_previous_close": MONEY,
    "previous_close": MONEY,
    "regular_hours_portfolio_equity": MONEY,
    "rhs_account_number": TEXT,
    "sbloc_enabled": BOOL,
    "total_absolute_market_value": MONEY,
    "total_equity": MONEY,
    "total_extended_hours_equity": MONEY,
    "total_extended_hours_market_value": MONEY,
    "total_market_value": MONEY,
    "total_regular_hours_equity": MONEY,
    "total_regular_hours_market_value": MONEY,
    "uninvested_cash": MONEY,
    "withdrawable_cash": MONEY,
}
NULL_ONLY = tuple(path for path, kind in RECORDED_PATHS.items() if kind == NULL)
# The fields the captures disagree on: each may be absent or null in an item.
DISAGREED = (
    "crypto",
    "extended_hours_portfolio_equity",
    "sbloc_enabled",
    "total_extended_hours_equity",
    "total_extended_hours_market_value",
)
MONEY_FIELDS = ("amount", "currency_code", "currency_id")
NESTED: dict[str, type[Model]] = {
    "crypto": UnifiedAccountCrypto,
    "equities": UnifiedAccountEquities,
    "margin_health": UnifiedAccountMarginHealth,
}
MODELS = [
    UnifiedAccount,
    UnifiedAccountEquities,
    UnifiedAccountCrypto,
    UnifiedAccountMarginHealth,
]
ANNOTATIONS: dict[str, object] = {
    MONEY: Money | None,
    TEXT: str | None,
    NUMBER: Decimal | None,
    BOOL: bool | None,
    TIME: datetime.datetime | None,
}


def recorded_fields(prefix: str | None) -> dict[str, str]:
    """The recorded paths directly under ``prefix`` (``None`` for an item's top level), typed."""
    found: dict[str, str] = {}
    for path, kind in RECORDED_PATHS.items():
        parent, _, name = path.rpartition(".")
        if (parent or None) == prefix:
            found[name] = kind
    return found


def expected_annotation(name: str, kind: str) -> object:
    return NESTED[name] | None if kind == OBJECT else ANNOTATIONS[kind]


def model_of(prefix: str | None) -> type[Model]:
    return UnifiedAccount if prefix is None else NESTED[prefix]


# Typed from the recorded paths only


@pytest.mark.parametrize("prefix", [None, *NESTED])
def test_each_model_declares_exactly_its_recorded_paths_but_the_null_only_in_recorded_order(
    prefix: str | None,
):
    wanted = {name: kind for name, kind in recorded_fields(prefix).items() if kind != NULL}
    model = model_of(prefix)
    hints = typing.get_type_hints(model)

    assert declared_fields(model) == tuple(wanted)
    for name, kind in wanted.items():
        expected = expected_annotation(name, kind)
        if prefix is None and name == "account_number":
            # The one field load_phoenix_account guarantees: it builds only the item naming
            # the account asked, so the field is typed without None.
            expected = str
        assert hints[name] == expected, name


def test_the_money_model_declares_a_decimal_amount_and_two_text_fields():
    hints = typing.get_type_hints(Money)

    assert declared_fields(Money) == MONEY_FIELDS
    assert [hints[name] for name in MONEY_FIELDS] == [Decimal | None, str | None, str | None]


def test_every_recorded_path_but_the_null_only_is_declared_and_nothing_else():
    declared = {
        *declared_fields(UnifiedAccount),
        *(
            f"{prefix}.{name}"
            for prefix, model in NESTED.items()
            for name in declared_fields(model)
        ),
    }

    assert declared == set(RECORDED_PATHS) - set(NULL_ONLY)


def test_each_null_only_path_is_in_raw_only_and_named_by_its_models_docstring():
    item = unified_items()[0]
    account = build(UnifiedAccount, item)

    for prefix in (None, *NESTED):
        names = [name for name, kind in recorded_fields(prefix).items() if kind == NULL]
        read = account if prefix is None else getattr(account, prefix)
        sent = item if prefix is None else item[prefix]
        assert_kept_in_raw(model_of(prefix), read, {name: sent[name] for name in names})
    assert NULL_ONLY


# The values read


def test_each_declared_field_reads_its_fixture_value(client: Client, http: HttpMock):
    item = unified_items()[0]
    answer_listing(http, accounts())
    http.get(UNIFIED, json={"results": unified_items()})

    account = client.load_phoenix_account()

    for path, kind in RECORDED_PATHS.items():
        parent, _, name = path.rpartition(".")
        holder = getattr(account, parent) if parent else account
        sent = item[parent][name] if parent else item[name]
        if kind == TEXT:
            assert getattr(holder, name) == sent, path
        elif kind == NUMBER:
            assert getattr(holder, name) == Decimal(sent), path
        elif kind == MONEY:
            money = getattr(holder, name)
            assert isinstance(money, Money), path
            assert [money.amount, money.currency_code, money.currency_id] == [
                Decimal(sent["amount"]),
                sent["currency_code"],
                sent["currency_id"],
            ], path
    utc = datetime.UTC
    assert account.created_at == datetime.datetime(2020, 1, 2, 3, 4, 5, 123456, tzinfo=utc)
    assert account.crypto is not None
    assert account.crypto.opened_at == datetime.datetime(2021, 2, 3, 4, 5, 6, tzinfo=utc)
    assert account.equities is not None
    assert account.equities.opened_at == datetime.datetime(2020, 1, 2, 3, 4, 6, 500000, tzinfo=utc)
    assert [
        account.agentic_allowed,
        account.has_futures_account,
        account.is_original,
        account.near_margin_call,
        account.sbloc_enabled,
    ] == [True, False, True, False, True]
    assert account.total_equity is not None
    assert account.total_equity.amount == Decimal("2775.25")
    assert account.margin_health is not None
    assert account.margin_health.margin_buffer == Decimal("0.7500")


def test_the_fields_the_captures_disagree_on_read_none_when_null_or_absent(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())
    http.get(UNIFIED, json={"results": unified_items()})

    account = client.load_phoenix_account(account_number=SECOND)

    assert "sbloc_enabled" not in account.raw
    for name in DISAGREED:
        assert getattr(account, name) is None, name
    assert account.margin_health is not None
    assert account.margin_health.margin_health_state == "watch"


# Edge cases


def read_with(client: Client, http: HttpMock, **fields: object) -> UnifiedAccount:
    """``load_phoenix_account()`` answered with the default's item edited by ``fields``."""
    first, second = unified_items()
    answer_listing(http, accounts())
    http.get(UNIFIED, json={"results": [edited(first, **fields), second]})
    return client.load_phoenix_account()


def test_a_money_object_missing_a_field_reads_it_as_none_and_the_rest_as_sent(
    client: Client, http: HttpMock
):
    money = {"amount": "12.50", "currency_code": "USD"}

    account = read_with(client, http, total_equity=money)

    assert account.total_equity is not None
    assert account.total_equity.amount == Decimal("12.50")
    assert account.total_equity.currency_code == "USD"
    assert account.total_equity.currency_id is None


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        pytest.param(
            {"total_equity": "12.5"},
            "UnifiedAccount.total_equity: expected a JSON object",
            id="money-not-an-object",
        ),
        pytest.param(
            {"total_equity": {"amount": "N/A", "currency_code": "USD", "currency_id": "x"}},
            "UnifiedAccount.total_equity.amount: expected a decimal number",
            id="amount-not-a-decimal-number",
        ),
        pytest.param(
            {"margin_health": {"margin_buffer": "N/A", "margin_health_state": "healthy"}},
            "UnifiedAccount.margin_health.margin_buffer: expected a decimal number",
            id="margin-buffer-not-a-decimal-number",
        ),
        pytest.param(
            {"total_equity": {"amount": "12.50", "currency_code": 840, "currency_id": "x"}},
            "UnifiedAccount.total_equity.currency_code: expected a string",
            id="currency-code-a-number",
        ),
        pytest.param(
            {"near_margin_call": "yes"},
            "UnifiedAccount.near_margin_call: expected true or false",
            id="bool-not-a-bool",
        ),
        pytest.param(
            {"equities": []},
            "UnifiedAccount.equities: expected a JSON object",
            id="nested-not-an-object",
        ),
    ],
)
def test_a_value_its_field_cant_read_raises_naming_its_path(
    client: Client, http: HttpMock, fields: dict[str, object], message: str
):
    with pytest.raises(UnreadableFieldError) as raised:
        read_with(client, http, **fields)

    assert str(raised.value).startswith(message)


# Docstrings


@pytest.mark.parametrize("model", MODELS)
def test_each_model_docstring_has_an_attribute_entry_per_field(model: type[Model]):
    doc = inspect.getdoc(model) or ""
    attributes = doc.split("Attributes:", 1)[1]

    for name in declared_fields(model):
        assert re.search(rf"^    {name}: ", attributes, re.MULTILINE), name
    assert "``.raw``" in doc

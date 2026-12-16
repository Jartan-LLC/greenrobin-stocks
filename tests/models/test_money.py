"""``Money``: the one exported model of Robinhood's money object, and the fields it types.

Each case reaches ``Money`` as ``greenrobin_stocks.Money`` inside the test, so a missing export
fails each case on its own assertion rather than the whole module on one import error.
"""

import copy
import importlib
import importlib.util
import inspect
import re
import typing
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import Client, RemovedNameError, UnreadableFieldError
from greenrobin_stocks._core import seam
from greenrobin_stocks._models.base import Model, build, declared_fields
from tests.accounts.history.support import (
    DEFAULT,
    chart,
    listing,
    register_history,
    register_listing,
)
from tests.accounts.records.support import UNIFIED, accounts, answer_listing, unified_items
from tests.client.reference_page_support import words
from tests.conftest import HttpMock
from tests.docs_build import WITHOUT_DOCS
from tests.support import edited

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
FIELDS = ("amount", "currency_code", "currency_id")
NOT_A_UUID = "not-a-uuid"
SENT = {
    "amount": "12.50",
    "currency_code": "USD",
    "currency_id": "0a1b2c3d-0000-4000-8000-0000000000ab",
}
# Every exported model field typed ``Money``.
MONEY_FIELDS: dict[str, tuple[str, ...]] = {
    "UnifiedAccountCrypto": ("equity", "market_value"),
    "UnifiedAccountEquities": ("equity", "margin_maintenance", "market_value", "total_margin"),
    "UnifiedAccount": (
        "account_buying_power",
        "cash_available_from_instant_deposits",
        "cash_held_for_currency_orders",
        "cash_held_for_dividends",
        "cash_held_for_equity_orders",
        "cash_held_for_options_collateral",
        "cash_held_for_orders",
        "cash_held_for_restrictions",
        "crypto_buying_power",
        "extended_hours_portfolio_equity",
        "instant_allocated",
        "levered_amount",
        "options_buying_power",
        "portfolio_equity",
        "portfolio_previous_close",
        "previous_close",
        "regular_hours_portfolio_equity",
        "total_absolute_market_value",
        "total_equity",
        "total_extended_hours_equity",
        "total_extended_hours_market_value",
        "total_market_value",
        "total_regular_hours_equity",
        "total_regular_hours_market_value",
        "uninvested_cash",
        "withdrawable_cash",
    ),
    "PortfolioHistoricalPoint": (
        "dollar_value",
        "dollar_value_for_return",
        "dollar_value_for_rate_of_return",
    ),
    "InterestPayment": ("amount",),
    "OptionWatchlistItem": ("open_price", "open_price_without_tvm"),
    "StockOrder": ("executed_notional", "dollar_based_amount", "total_notional"),
}
MONEY_PAIRS = [(model, field) for model, fields in MONEY_FIELDS.items() for field in fields]
# Each removed class, with the area package that exported it and the module that defined it.
REMOVED = {
    "UnifiedAccountMoney": ("_accounts._records", "_accounts._records.unified_account"),
    "PortfolioHistoricalAmount": ("_accounts._history", "_accounts._history.models"),
    "InterestPaymentAmount": ("_banking._activity", "_banking._activity.models"),
    "OptionWatchlistPrice": ("_documents._watchlists", "_documents._watchlists.models"),
    "StockOrderNotional": ("_stock_orders._history", "_stock_orders._history.models"),
}
SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)
DOCS = pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/")


def exported_models() -> list[type[Model]]:
    """Every exported class that is a model."""
    found: list[type[Model]] = []
    for name in greenrobin_stocks.__all__:
        value = getattr(greenrobin_stocks, name)
        if isinstance(value, type) and issubclass(value, Model):
            found.append(value)
    return found


def assert_refused(raised: pytest.ExceptionInfo[UnreadableFieldError], path: str) -> None:
    """The refusal names ``path`` and the UUID form, and holds no part of the value."""
    message = str(raised.value)
    assert message.startswith(f"{path}: expected a hyphenated UUID"), message
    assert NOT_A_UUID not in message


def assert_reads(money: object, sent: dict[str, Any]) -> None:
    """``money`` is a ``Money`` holding ``sent``'s values, with ``sent`` as its ``.raw``."""
    assert type(money) is greenrobin_stocks.Money
    assert [money.amount, money.currency_code, money.currency_id] == [
        Decimal(sent["amount"]),
        sent["currency_code"],
        sent["currency_id"],
    ]
    assert money.raw == sent


# The exported model


def test_money_is_exported_from_the_root_and_the_models_package():
    from greenrobin_stocks import _models  # noqa: PLC0415

    assert _models.__all__ == ["UnreadableFieldError", "Money"]
    exports = greenrobin_stocks.__all__
    assert exports.index("Money") == exports.index("UnreadableFieldError") + 1
    money = greenrobin_stocks.Money
    assert money is importlib.import_module("greenrobin_stocks._models.money").Money


def test_money_declares_the_amount_then_the_currency_code_then_its_id():
    money = greenrobin_stocks.Money
    hints = typing.get_type_hints(money)

    assert declared_fields(money) == FIELDS
    assert [hints[name] for name in FIELDS] == [Decimal | None, str | None, str | None]


def test_money_is_defined_in_the_models_money_module_and_named_from_the_root():
    money = greenrobin_stocks.Money

    assert seam.defined_in(money) == "greenrobin_stocks._models.money"
    assert money.__module__ == "greenrobin_stocks"


def test_money_docstring_has_an_attribute_entry_per_field_and_names_raw_none_and_uuid():
    doc = inspect.getdoc(greenrobin_stocks.Money) or ""
    attributes = doc.split("Attributes:", 1)[1]

    for name in FIELDS:
        assert re.search(rf"^    {name}: ", attributes, re.MULTILINE), name
    assert "``.raw``" in doc
    assert "``None``" in doc
    assert re.search(r"^    currency_id: .*UUID", attributes, re.MULTILINE)


@SPHINX
@DOCS
def test_the_reference_page_documents_money_and_its_fields(reference_page: dict[str, str]):
    money = greenrobin_stocks.Money
    section = words(reference_page["greenrobin_stocks.Money"])

    assert words((inspect.getdoc(money) or "").splitlines()[0]) in section
    for name in FIELDS:
        assert name in section, name


# The currency id is a UUID on every read


def test_the_unified_account_refuses_a_currency_id_that_isnt_a_uuid(client: Client, http: HttpMock):
    first, second = unified_items()
    total_equity = {**SENT, "currency_id": NOT_A_UUID}
    answer_listing(http, accounts())
    http.get(UNIFIED, json={"results": [edited(first, total_equity=total_equity), second]})

    with pytest.raises(UnreadableFieldError) as raised:
        client.load_phoenix_account()

    assert_refused(raised, "UnifiedAccount.total_equity.currency_id")


def test_the_unified_account_reads_a_uuid_currency_id_as_money(client: Client, http: HttpMock):
    first, second = unified_items()
    answer_listing(http, accounts())
    http.get(UNIFIED, json={"results": [edited(first, total_equity=dict(SENT)), second]})

    account = client.load_phoenix_account()

    assert_reads(account.total_equity, SENT)


def chart_with_first_dollar_value(money: dict[str, Any]) -> dict[str, Any]:
    """The synthetic chart, its first point's ``dollar_value`` replaced by ``money``."""
    answer = chart()
    (line,) = (line for line in answer["lines"] if line["identifier"] == "returns")
    line["segments"][0]["points"][0]["cursor_data"]["price_chart_data"]["dollar_value"] = money
    return answer


def test_the_portfolio_history_refuses_a_currency_id_that_isnt_a_uuid(
    client: Client, http: HttpMock
):
    register_listing(http, listing())
    money = {**SENT, "currency_id": NOT_A_UUID}
    register_history(http, DEFAULT, json=chart_with_first_dollar_value(money))

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_historical_portfolio()

    assert_refused(raised, "PortfolioHistoricalSeries.points[0].dollar_value.currency_id")


def test_the_portfolio_history_reads_a_uuid_currency_id_as_money(client: Client, http: HttpMock):
    register_listing(http, listing())
    register_history(http, DEFAULT, json=chart_with_first_dollar_value(dict(SENT)))

    series = client.get_historical_portfolio()

    assert series.points is not None
    assert_reads(series.points[0].dollar_value, SENT)


# Every field typed ``Money``


def test_exactly_the_listed_fields_of_the_exported_models_are_money():
    money = greenrobin_stocks.Money
    typed = {
        (model.__name__, name)
        for model in exported_models()
        for name, hint in typing.get_type_hints(model).items()
        if hint == money | None
    }

    assert typed == set(MONEY_PAIRS)


@pytest.mark.parametrize(("model_name", "field"), MONEY_PAIRS)
def test_each_listed_field_builds_money_and_refuses_a_currency_id_that_isnt_a_uuid(
    model_name: str, field: str
):
    model = getattr(greenrobin_stocks, model_name)

    built = build(model, {field: copy.deepcopy(SENT)})

    assert_reads(getattr(built, field), SENT)
    with pytest.raises(UnreadableFieldError) as raised:
        build(model, {field: {**SENT, "currency_id": NOT_A_UUID}})
    assert_refused(raised, f"{model_name}.{field}.currency_id")


def test_only_money_declares_exactly_the_money_fields():
    shaped = [model for model in exported_models() if set(declared_fields(model)) == set(FIELDS)]

    assert shaped == [greenrobin_stocks.Money]


# The money classes ``Money`` replaced are exported and bound nowhere


@pytest.mark.parametrize("name", REMOVED)
def test_the_removed_name_is_neither_exported_nor_a_removed_name_of_the_root(name: str):
    assert name not in greenrobin_stocks.__all__
    with pytest.raises(AttributeError) as raised:
        getattr(greenrobin_stocks, name)
    assert not isinstance(raised.value, RemovedNameError)


@pytest.mark.parametrize("name", REMOVED)
def test_the_removed_name_is_bound_neither_in_its_area_package_nor_in_its_model_module(name: str):
    for module_name in REMOVED[name]:
        module = importlib.import_module(f"greenrobin_stocks.{module_name}")
        assert name not in vars(module), module_name
        assert name not in getattr(module, "__all__", ()), module_name


def files_naming(names: typing.Iterable[str], paths: typing.Iterable[Path]) -> list[str]:
    """Each file of ``paths`` naming one of ``names`` as a word, with the name."""
    pattern = re.compile(rf"\b({'|'.join(names)})\b")
    found: list[str] = []
    for path in paths:
        match = pattern.search(path.read_text(encoding="utf-8", errors="replace"))
        if match:
            found.append(f"{path.relative_to(ROOT)}: {match.group(1)}")
    return found


def test_no_source_file_and_no_documentation_file_names_a_removed_class():
    sources = (ROOT / "src" / "greenrobin_stocks").rglob("*.py")
    docs = (ROOT / "docs").rglob("*")
    documents = [
        path for path in docs if path.is_file() and "_build" not in path.relative_to(ROOT).parts
    ]

    assert files_naming(REMOVED, [*sources, *documents]) == []


# The migration guide


def migration_passage(start: str, end: str) -> str:
    """The text of ``docs/migrating.md`` from the first ``start`` up to the next ``end``."""
    text = (ROOT / "docs" / "migrating.md").read_text(encoding="utf-8")
    begin = text.index(start)
    return text[begin : text.index(end, begin + len(start))]


@DOCS
@pytest.mark.parametrize(
    ("start", "end"),
    [
        pytest.param("- `rh.load_phoenix_account()`", "\n- ", id="load_phoenix_account"),
        pytest.param("### Read the portfolio history from its points", "Find:", id="history"),
    ],
)
def test_the_migration_passage_names_money(start: str, end: str):
    assert "`Money`" in migration_passage(start, end)

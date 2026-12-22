"""The fields typed without ``None``: the ``guaranteed`` marker and the audit that admits each.

A field is typed without ``None`` only when every path handing its model to a caller fills it
in: the path refuses a record without it, keeps only records naming a value it sent, or sets
it itself. ``AUDIT`` lists each such field with every path, a public method of ``Client`` and
``AsyncClient``, a stream's iteration or an exported model's field, and per path the tests
showing that path keeps it filled in. The checks below fail when an exported model has a
field typed without ``None`` that ``AUDIT`` doesn't list, when a cited test doesn't exist,
and when a path handing over an audited model isn't listed: a new path is audited first.

A field filled in on some paths of its model and not on another stays typed with ``None``:
an annotation belongs to the class, and a caller can't tell the paths apart.
"""

import dataclasses
import importlib
import inspect
import types
import typing
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, cast

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AccountSummary,
    AsyncClient,
    Client,
    ClosedTaxLot,
    CryptoApiBidAsk,
    CryptoApiEstimatedPrice,
    DayTradeHistory,
    Dividend,
    DividendSummary,
    Document,
    EventContractQuote,
    Fundamentals,
    FuturesQuote,
    InternalTransfer,
    OptionAggregatePosition,
    OptionChain,
    OptionEvent,
    OptionHistoricalBar,
    OptionPosition,
    PortfolioHistoricalSeries,
    SelectedTaxLot,
    StockHistoricalSeries,
    StockHolding,
    StockPosition,
    StockQuoteUpdate,
    TaxLot,
    UnifiedAccount,
)
from greenrobin_stocks._models.base import (
    Model,
    build,
    declared_fields,
    guaranteed,
    model_field,
    text_field,
)
from greenrobin_stocks._models.model import declared_keys

pytestmark = pytest.mark.unit

PATHS_TESTS = "tests/models/test_guaranteed_field_paths.py"
READ_ECHOES_TESTS = "tests/accounts/records/test_read_echoes.py"


@dataclass(frozen=True)
class Audited:
    """One model's fields typed without ``None``, and the tests of each path handing it over.

    Attributes:
        model: The exported model.
        fields: Its fields typed without ``None``.
        paths: Each path handing the model to a caller, to the node ids of the tests showing
            that path keeps every field of ``fields`` filled in.
    """

    model: type[Model]
    fields: tuple[str, ...]
    paths: Mapping[str, tuple[str, ...]]


def _one(path: str, test: str) -> dict[str, tuple[str, ...]]:
    return {path: (test,)}


AUDIT = (
    Audited(
        StockHistoricalSeries,
        ("symbol",),
        _one(
            "get_stock_historicals",
            "tests/market_data/company/test_historicals.py"
            "::test_entries_that_dont_match_the_symbols_raise",
        ),
    ),
    Audited(
        Fundamentals,
        ("instrument",),
        _one(
            "get_fundamentals",
            "tests/market_data/company/test_fundamentals.py"
            "::test_records_that_dont_match_the_symbols_raise",
        ),
    ),
    Audited(
        CryptoApiBidAsk,
        ("symbol",),
        _one(
            "get_crypto_api_best_bid_ask",
            "tests/crypto_trading_api/test_reads_bid_ask.py"
            "::test_a_result_that_doesnt_fit_raises_unexpected_response",
        ),
    ),
    Audited(
        CryptoApiEstimatedPrice,
        ("symbol", "side", "quantity"),
        _one(
            "get_crypto_api_estimated_price",
            "tests/crypto_trading_api/test_reads_estimated_price.py"
            "::test_an_estimate_without_a_field_it_is_matched_by_raises_incomplete_response",
        ),
    ),
    Audited(
        OptionHistoricalBar,
        ("symbol",),
        _one(
            "get_option_historicals",
            "tests/options/positions/test_bars.py"
            "::test_the_bar_reads_every_field_and_carries_the_symbol_asked",
        ),
    ),
    Audited(
        OptionChain,
        ("id",),
        {
            "get_chains": (
                "tests/options/lookups/test_chains.py::test_a_chain_answer_without_an_id_raises",
                "tests/options/index/test_chains.py"
                "::test_a_listed_chain_missing_from_its_page_is_unexpected",
            )
        },
    ),
    Audited(
        FuturesQuote,
        ("instrument_id",),
        {
            "get_futures_quote": (
                f"{PATHS_TESTS}::test_a_futures_quote_by_symbol_naming_no_id_sent_raises",
            ),
            "get_futures_quote_by_id": (
                "tests/futures/test_futures_quotes.py"
                "::test_a_quote_for_another_id_raises_as_malformed",
            ),
            "get_futures_quotes_by_id": (
                "tests/futures/test_futures_quotes.py::test_a_batch_answer_not_one_to_one_raises",
            ),
        },
    ),
    Audited(
        EventContractQuote,
        ("instrument_id",),
        {
            "get_event_contract_quote_by_id": (
                f"{PATHS_TESTS}::test_an_event_contract_quote_by_id_naming_no_id_sent_raises",
            ),
            "get_event_contract_quotes_by_id": (
                "tests/futures/test_event_contract_quotes.py"
                "::test_a_batch_answer_not_one_to_one_raises",
            ),
        },
    ),
    Audited(
        UnifiedAccount,
        ("account_number",),
        _one(
            "load_unified_account",
            "tests/accounts/records/test_unified_account.py"
            "::test_an_item_with_no_number_is_another_accounts",
        ),
    ),
    Audited(
        StockPosition,
        ("account_number",),
        dict.fromkeys(
            ("get_all_positions", "get_open_stock_positions"),
            (
                "tests/accounts/records/test_positions.py"
                "::test_a_position_of_an_account_not_asked_for_or_naming_none_raises",
            ),
        ),
    ),
    Audited(
        OptionPosition,
        ("account_number",),
        dict.fromkeys(
            ("get_all_option_positions", "get_open_option_positions"),
            (
                "tests/options/positions/test_account_number.py"
                "::test_a_record_of_another_account_or_naming_none_raises",
            ),
        ),
    ),
    Audited(
        OptionAggregatePosition,
        ("account_number",),
        dict.fromkeys(
            ("get_aggregate_positions", "get_aggregate_open_positions"),
            (
                "tests/options/positions/test_account_number.py"
                "::test_a_record_of_another_account_or_naming_none_raises",
            ),
        ),
    ),
    Audited(
        TaxLot,
        ("account_number",),
        _one(
            "get_tax_lots",
            "tests/accounts/records/test_tax_lots.py"
            "::test_a_lot_of_an_account_not_asked_for_or_naming_none_raises",
        ),
    ),
    Audited(
        SelectedTaxLot,
        ("account_number",),
        _one(
            "get_selected_tax_lots",
            f"{READ_ECHOES_TESTS}::test_an_order_lot_naming_another_account_raises_after_one_lot_read",
        ),
    ),
    Audited(
        ClosedTaxLot,
        ("account_number",),
        _one(
            "get_closed_tax_lots",
            f"{READ_ECHOES_TESTS}::test_an_order_lot_naming_another_account_raises_after_one_lot_read",
        ),
    ),
    Audited(
        DayTradeHistory,
        ("account_number",),
        _one(
            "get_day_trades",
            f"{READ_ECHOES_TESTS}::test_a_day_trade_record_naming_another_account_raises_after_one_read",
        ),
    ),
    Audited(
        PortfolioHistoricalSeries,
        ("account_number",),
        _one(
            "get_historical_portfolio",
            f"{READ_ECHOES_TESTS}::test_a_history_naming_another_account_raises_after_one_read",
        ),
    ),
    Audited(
        Dividend,
        ("account",),
        _one(
            "get_dividends",
            "tests/accounts/records/test_dividends.py"
            "::test_an_unattributable_dividend_raises_on_every_path_whatever_its_account",
        ),
    ),
    Audited(
        OptionEvent,
        ("account",),
        _one(
            "get_events",
            "tests/options/positions/test_events.py"
            "::test_an_event_whose_account_isnt_an_account_url_raises",
        ),
    ),
    Audited(
        Document,
        ("account",),
        _one(
            "get_documents",
            "tests/documents/account_documents/test_documents_list.py"
            "::test_a_document_with_no_account_is_left_out",
        ),
    ),
    Audited(
        InternalTransfer,
        ("transfer_id",),
        _one(
            "transfer_funds_between_accounts",
            "tests/banking/internal_transfers/test_internal_transfer_failures.py"
            "::test_a_create_reply_with_no_transfer_id_says_the_transfer_may_have_been_made",
        ),
    ),
    Audited(
        StockHolding,
        ("account_number", "id"),
        {
            "build_holdings": (
                "tests/accounts/holdings/test_failures.py"
                "::test_a_default_number_failing_the_rule_raises_before_any_further_request",
                "tests/accounts/holdings/test_failures.py"
                "::test_a_position_without_an_instrument_id_raises_before_any_further_request",
            ),
            "build_all_holdings": (
                "tests/accounts/holdings/test_failures.py"
                "::test_a_listed_number_failing_the_rule_raises_before_its_positions_read",
                "tests/accounts/holdings/test_failures.py"
                "::test_a_position_without_an_instrument_id_raises_before_any_further_request",
            ),
        },
    ),
    Audited(
        DividendSummary,
        ("amount_paid_to_date",),
        _one(
            "get_dividends_by_instrument",
            f"{PATHS_TESTS}::test_a_dividend_summary_of_no_counted_dividend_is_paid_a_decimal_zero",
        ),
    ),
    Audited(
        AccountSummary,
        ("dividend_total",),
        _one(
            "build_account_summary",
            f"{PATHS_TESTS}::test_a_user_profile_of_an_account_with_no_dividend_totals_a_decimal_zero",
        ),
    ),
    Audited(
        StockQuoteUpdate,
        ("symbol",),
        dict.fromkeys(
            ("QuoteStream.__next__", "AsyncQuoteStream.__anext__"),
            (f"{PATHS_TESTS}::test_a_stream_quote_naming_no_subscribed_symbol_gives_no_update",),
        ),
    ),
)


def exported_models() -> list[type[Model]]:
    found = (getattr(greenrobin_stocks, name) for name in greenrobin_stocks.__all__)
    return [value for value in found if isinstance(value, type) and issubclass(value, Model)]


def without_none(model: type[Model]) -> set[tuple[type[Model], str]]:
    hints = typing.get_type_hints(model)
    return {
        (model, name)
        for name in declared_fields(model)
        if type(None) not in typing.get_args(hints[name]) and hints[name] is not type(None)
    }


def names(annotation: object, model: type[Model]) -> bool:
    """Whether ``annotation`` is ``model``, or holds it in a list, dict, union or generic."""
    return annotation is model or any(names(arg, model) for arg in typing.get_args(annotation))


def handing_over(model: type[Model]) -> Iterator[str]:
    """Each path handing ``model`` to a caller: a client method, a stream, a model's field."""
    for client in (Client, AsyncClient):
        for name, method in inspect.getmembers(client, inspect.isfunction):
            if not name.startswith("_") and names(typing.get_type_hints(method)["return"], model):
                yield name
    for name in greenrobin_stocks.__all__:
        value = getattr(greenrobin_stocks, name)
        if not isinstance(value, type):
            continue
        for step in ("__next__", "__anext__"):
            method = vars(value).get(step)
            if method is not None and names(typing.get_type_hints(method)["return"], model):
                yield f"{name}.{step}"
    for other in exported_models():
        hints = typing.get_type_hints(other)
        for field in declared_fields(other):
            if names(hints[field], model):
                yield f"{other.__name__}.{field}"


# The marker


class SampleInner(Model):
    code: str | None = text_field()


class SampleUnmarked(Model, keys={"number": "accountNumber"}):
    number: str | None = text_field()
    inner: SampleInner | None = model_field(SampleInner)


class SampleMarked(Model, keys={"number": "accountNumber"}):
    number: str = guaranteed(text_field())
    inner: SampleInner = guaranteed(model_field(SampleInner))


def declaration(model: type[Model]) -> list[tuple[str, object, Mapping[str, object]]]:
    fields = dataclasses.fields(cast("Any", model))
    return [(field.name, field.default, field.metadata) for field in fields]


def test_a_marked_field_is_declared_as_the_unmarked_one():
    assert declaration(SampleMarked) == declaration(SampleUnmarked)
    assert (
        declared_keys(SampleMarked) == declared_keys(SampleUnmarked) == ("accountNumber", "inner")
    )


def test_a_marked_field_reads_its_value_and_its_annotation_leaves_none_out():
    record = build(SampleMarked, {"accountNumber": "5SYN0001", "inner": {"code": "X"}})

    assert record.number == "5SYN0001"
    assert record.inner.code == "X"
    hints = typing.get_type_hints(SampleMarked)
    assert (hints["number"], hints["inner"]) == (str, SampleInner)


@pytest.mark.parametrize("payload", [{}, {"accountNumber": None}, {"accountNumber": ""}])
def test_a_marked_field_still_reads_none_when_the_payload_lacks_it(payload: dict[str, object]):
    # The marker changes the declared type only; a path's own check is the guarantee.
    record = build(SampleMarked, payload)

    assert cast("str | None", record.number) is None


def test_a_model_built_directly_reads_none_in_a_marked_field():
    record = SampleMarked()

    assert cast("str | None", record.number) is None
    assert cast("SampleInner | None", record.inner) is None
    assert record.raw == {}


# The audit


def test_every_field_typed_without_none_is_one_the_audit_lists():
    typed = set[tuple[type[Model], str]]().union(*map(without_none, exported_models()))

    listed = {(entry.model, field) for entry in AUDIT for field in entry.fields}

    assert typed == listed


def test_every_audited_model_is_exported_once():
    models = [entry.model for entry in AUDIT]

    assert len(models) == len(set(models))
    assert set(models) <= set(exported_models())


@pytest.mark.parametrize("entry", AUDIT, ids=lambda entry: entry.model.__name__)
def test_every_path_handing_an_audited_model_over_is_listed(entry: Audited):
    assert set(handing_over(entry.model)) == set(entry.paths)


def cited() -> list[str]:
    return sorted({test for entry in AUDIT for tests in entry.paths.values() for test in tests})


@pytest.mark.parametrize("node", cited())
def test_every_cited_test_exists(node: str):
    path, _, name = node.partition("::")
    module = importlib.import_module(path.removesuffix(".py").replace("/", "."))

    assert name.startswith("test_")
    assert isinstance(getattr(module, name, None), types.FunctionType), node


def test_every_audited_path_cites_a_test():
    assert all(tests for entry in AUDIT for tests in entry.paths.values())

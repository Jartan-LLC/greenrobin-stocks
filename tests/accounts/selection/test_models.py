"""The account listing's models, built from the copied fixtures and synthetic variants of them."""

import dataclasses
import datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import Account, AccountCashBalance, AccountMarginBalance, Portfolio
from greenrobin_stocks._models.base import Model, build, declared_fields
from tests.accounts.selection.support import ABSENT, edited, entries, portfolio
from tests.declared_keys import assert_kept_in_raw, assert_last_declared_fields

pytestmark = pytest.mark.unit

UTC = datetime.UTC
EMPTY = [
    pytest.param(ABSENT, id="absent"),
    pytest.param(None, id="null"),
    pytest.param("", id="empty"),
]

# Each key Account declares from the live reads: the value sent, and the value read.
ACCOUNT_KEYS: dict[str, tuple[object, object]] = {
    "affiliate": ("synthetic-affiliate", "synthetic-affiliate"),
    "agentic_allowed": (False, False),
    "agentic_audience": ("synthetic-audience", "synthetic-audience"),
    "car_valid_until": (
        "2026-03-04T05:06:07.123456Z",
        datetime.datetime(2026, 3, 4, 5, 6, 7, 123456, tzinfo=UTC),
    ),
    "cash_available_trading_only": (True, True),
    "disable_adt": (False, False),
    "dynamic_instant_limit": ("1000.00", Decimal("1000.00")),
    "equity_trading_lock": ("synthetic-lock", "synthetic-lock"),
    "has_futures_account": (True, True),
    "ipo_access_restricted": (False, False),
    "is_cboe_pro_trader": (False, False),
    "is_limited_margin": (True, True),
    "is_original": (True, True),
    "nickname": ("Synthetic nickname", "Synthetic nickname"),
    "option_trading_lock": ("synthetic-lock", "synthetic-lock"),
    "ref_id": (
        "6f1d2c3b-4a59-4e8f-9d7c-0b1a2c3d4e5f",
        "6f1d2c3b-4a59-4e8f-9d7c-0b1a2c3d4e5f",
    ),
    "sbloc_enabled": (False, False),
    "second_trade_suitability_completed": (True, True),
    "sweep_enrolled": (False, False),
    "user_dynamic_instant_limit": ("250.50", Decimal("250.50")),
    "user_real_instant_limit": ("500", Decimal(500)),
}

# Each key AccountMarginBalance declares: the same names and kinds as AccountCashBalance's,
# and Account's sma.
MARGIN_KEYS: dict[str, tuple[object, object]] = {
    "cash": ("100.25", Decimal("100.25")),
    "cash_available_for_withdrawal": ("90.10", Decimal("90.10")),
    "cash_held_for_crypto_orders": ("0", Decimal(0)),
    "cash_held_for_dividends": ("0", Decimal(0)),
    "cash_held_for_nummus_restrictions": ("0", Decimal(0)),
    "cash_held_for_options_collateral": ("5.00", Decimal("5.00")),
    "cash_held_for_orders": ("1.50", Decimal("1.50")),
    "cash_held_for_restrictions": ("0", Decimal(0)),
    "cash_pending_from_options_events": ("0.00", Decimal("0.00")),
    "created_at": (
        "2025-01-02T03:04:05.000001Z",
        datetime.datetime(2025, 1, 2, 3, 4, 5, 1, tzinfo=UTC),
    ),
    "crypto_buying_power": ("80.00", Decimal("80.00")),
    "eligible_deposit_as_instant": ("0.00", Decimal("0.00")),
    "funding_hold_balance": ("0.00", Decimal("0.00")),
    "instant_allocated": ("0", Decimal(0)),
    "instant_used": ("0.00", Decimal("0.00")),
    "is_pdt_forever": (False, False),
    "is_primary_account": (True, True),
    "net_moving_cash": ("-2.50", Decimal("-2.50")),
    "outstanding_interest": ("0.00", Decimal("0.00")),
    "pending_deposit": ("0.00", Decimal("0.00")),
    "portfolio_cash": ("100.25", Decimal("100.25")),
    "settled_amount_borrowed": ("0", Decimal(0)),
    "sma": ("0", Decimal(0)),
    "uncleared_deposits": ("0.00", Decimal("0.00")),
    "uncleared_nummus_deposits": ("0", Decimal(0)),
    "unsettled_debit": ("0.00", Decimal("0.00")),
    "unsettled_funds": ("0.00", Decimal("0.00")),
    "updated_at": (
        "2026-02-03T04:05:06-05:00",
        datetime.datetime(
            2026, 2, 3, 4, 5, 6, tzinfo=datetime.timezone(-datetime.timedelta(hours=5))
        ),
    ),
}
# The margin record's other keys, in .raw: those set on its one record, which no model in
# the module declares with the same name and kind, and those only ever null.
MARGIN_RAW_ONLY: dict[str, object] = {
    "day_trade_buying_power": "0.00",
    "day_trade_buying_power_held_for_orders": "0.00",
    "day_trade_ratio": "0.25",
    "day_trades_protection": True,
    "gold_equity_requirement": "0.00",
    "intraday_leverage_enabled": False,
    "leverage_enabled": True,
    "margin_limit": "0.00",
    "overnight_buying_power": "10.00",
    "overnight_buying_power_held_for_orders": "0.00",
    "overnight_ratio": "0.50",
    "pending_debit_card_debits": "0.00",
    "short_cash": "0.00",
    "short_cash_held": "0.00",
    "short_unsettled_credit": "0.00",
    "short_unsettled_debit": "0.00",
    "start_of_day_dtbp": "0.00",
    "start_of_day_overnight_buying_power": "10.00",
    "unallocated_margin_cash": "0.00",
    "margin_withdrawal_limit": None,
    "marked_pattern_day_trader_date": None,
    "pattern_day_trader_expiry_date": None,
}

PORTFOLIO_KEYS: dict[str, tuple[object, object]] = {
    "display_currency": ("USD", "USD"),
    "last_core_market_value_absolute": ("1234.5600", Decimal("1234.5600")),
}

# The keys the live reads only saw null, named in each class docstring.
ACCOUNT_NULL_ONLY = (
    "advisory_account_variant",
    "cash_available_trading_only_expiry_date",
    "group_id",
    "group_tax_type",
    "group_type",
    "ipo_access_restricted_reason",
    "is_pending_ownership_transition",
    "sbloc_enabled_at",
    "user_option_level",
)
CASH_NULL_ONLY = ("marked_pattern_day_trader_date", "pattern_day_trader_expiry_date")
MARGIN_NULL_ONLY = (
    "margin_withdrawal_limit",
    "marked_pattern_day_trader_date",
    "pattern_day_trader_expiry_date",
)


def sent(keys: dict[str, tuple[object, object]]) -> dict[str, object]:
    return {name: value for name, (value, _) in keys.items()}


def assert_read(model: object, keys: dict[str, tuple[object, object]]) -> None:
    for name, (_, expected) in keys.items():
        value = getattr(model, name)
        assert (value, type(value)) == (expected, type(expected)), name


def margin_account(**margin: object) -> dict[str, object]:
    return edited(entries()[0], cash_balances=None, margin_balances=margin)


# Account


def test_an_account_reads_each_key_seen_set_live_with_its_kind():
    account = build(Account, edited(entries()[0], **sent(ACCOUNT_KEYS)))

    assert_read(account, ACCOUNT_KEYS)


@pytest.mark.parametrize("empty", EMPTY)
def test_an_accounts_key_seen_set_live_reads_none_when_absent_null_or_empty(empty: object):
    account = build(Account, edited(entries()[0], **dict.fromkeys(ACCOUNT_KEYS, empty)))

    for name in ACCOUNT_KEYS:
        assert getattr(account, name) is None, name


def test_an_accounts_null_only_and_held_keys_stay_in_raw():
    entry = edited(
        entries()[0],
        **dict.fromkeys(ACCOUNT_NULL_ONLY),
        rhs_account_number=5,
        instant_eligibility={"synthetic_key": "synthetic value"},
    )

    account = build(Account, entry)

    for name in (*ACCOUNT_NULL_ONLY, "rhs_account_number", "instant_eligibility"):
        assert name not in declared_fields(Account), name
        assert not hasattr(account, name), name
        assert account.raw[name] == entry[name], name
    for name in ACCOUNT_NULL_ONLY:
        assert f"``{name}``" in (Account.__doc__ or ""), name


# AccountMarginBalance


def test_a_margin_accounts_balances_read_each_key_seen_set_live_with_its_kind():
    account = build(Account, margin_account(**sent(MARGIN_KEYS), **MARGIN_RAW_ONLY))

    balances = account.margin_balances
    assert isinstance(balances, AccountMarginBalance)
    assert_read(balances, MARGIN_KEYS)
    assert account.cash_balances is None


@pytest.mark.parametrize("empty", EMPTY)
def test_a_margin_balance_key_reads_none_when_absent_null_or_empty(empty: object):
    margin = {name: empty for name in MARGIN_KEYS if empty is not ABSENT}

    balances = build(AccountMarginBalance, margin)

    for name in MARGIN_KEYS:
        assert getattr(balances, name) is None, name


def test_the_margin_balances_other_keys_stay_in_raw():
    balances = build(AccountMarginBalance, {**sent(MARGIN_KEYS), **MARGIN_RAW_ONLY})

    for name, value in MARGIN_RAW_ONLY.items():
        assert name not in declared_fields(AccountMarginBalance), name
        assert not hasattr(balances, name), name
        assert balances.raw[name] == value, name
    for name in MARGIN_NULL_ONLY:
        assert f"``{name}``" in (AccountMarginBalance.__doc__ or ""), name


def kinds(model: type) -> dict[str, object]:
    """Each declared field's kind, as its specifier set it."""
    return {f.name: f.metadata["greenrobin_stocks.kind"] for f in dataclasses.fields(model)}


def test_the_margin_balances_declare_each_shared_key_with_the_cash_balances_kind():
    margin, cash, account = kinds(AccountMarginBalance), kinds(AccountCashBalance), kinds(Account)

    assert tuple(sorted(MARGIN_KEYS)) == declared_fields(AccountMarginBalance)
    for name, kind in margin.items():
        assert kind is (account if name == "sma" else cash)[name], name


# AccountCashBalance


def test_the_cash_balances_null_only_keys_stay_in_raw():
    balances = build(AccountCashBalance, dict.fromkeys(CASH_NULL_ONLY))

    for name in CASH_NULL_ONLY:
        assert name not in declared_fields(AccountCashBalance), name
        assert not hasattr(balances, name), name
        assert name in balances.raw, name
        assert f"``{name}``" in (AccountCashBalance.__doc__ or ""), name


# Portfolio


def test_a_portfolio_reads_each_key_seen_set_live_with_its_kind():
    model = build(Portfolio, {**portfolio(), **sent(PORTFOLIO_KEYS)})

    assert_read(model, PORTFOLIO_KEYS)


@pytest.mark.parametrize("empty", EMPTY)
def test_a_portfolios_key_seen_set_live_reads_none_when_absent_null_or_empty(empty: object):
    record = portfolio()
    for name in PORTFOLIO_KEYS:
        record.pop(name, None)
        if empty is not ABSENT:
            record[name] = empty

    model = build(Portfolio, record)

    for name in PORTFOLIO_KEYS:
        assert getattr(model, name) is None, name


def test_the_portfolios_keys_its_read_doesnt_send_are_no_attributes_and_stay_in_raw():
    sent = {
        "intraday_excess_maintenance": "12.50",
        "is_primary_account": True,
        "non_usd_currency_equity": "0.0000",
    }

    model = build(Portfolio, {**portfolio(), **sent})

    assert_kept_in_raw(Portfolio, model, sent)


@pytest.mark.parametrize(
    ("model", "keys"),
    [(Account, ACCOUNT_KEYS), (Portfolio, PORTFOLIO_KEYS)],
    ids=["Account", "Portfolio"],
)
def test_the_keys_seen_set_live_are_the_models_last_declared_fields(
    model: type[Model], keys: dict[str, tuple[object, object]]
):
    assert_last_declared_fields(model, keys)

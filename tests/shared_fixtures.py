"""Fixture payloads several test packages answer with, each kept once in ``tests/fixtures/``.

``SHARED`` names each shared file and the package fixture paths (relative to ``tests/``) it
stands for: those packages hold no copy of it. A package's loader parses its fixtures through
``read_fixture``, which reads the shared file for a path ``SHARED`` lists and the package's own
file otherwise, so the loader's callers name fixtures as before. ``tests/test_fixture_copies.py``
fails when two fixture files hold the same bytes, and when ``SHARED`` and ``tests/fixtures/``
disagree.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

TESTS = Path(__file__).parent
SHARED_DIR = TESTS / "fixtures"

SHARED: Final[Mapping[str, tuple[str, ...]]] = {
    "accounts_900000001.json": (
        "accounts/selection/fixtures/accounts.json",
        "option_orders/index/fixtures/accounts.json",
        "option_orders/placement/fixtures/accounts.json",
        "option_orders/spreads/fixtures/accounts.json",
        "stock_orders/placement/fixtures/accounts.json",
        "stock_orders/tax_lots/fixtures/accounts.json",
    ),
    "accounts_920000001.json": (
        "accounts/ira/fixtures/accounts.json",
        "banking/transfers/fixtures/get_all_accounts/001.json",
    ),
    "crypto_currency_pairs.json": (
        "crypto/fixtures/get_crypto_currency_pairs/001.json",
        "documents/export/fixtures/get_crypto_currency_pairs/001.json",
    ),
    "empty_page.json": (
        "accounts/records/fixtures/margin_calls.json",
        "banking/activity/fixtures/get_margin_interest/001.json",
        "banking/activity/fixtures/get_stock_loan_payments/001.json",
        "banking/bank_reads/fixtures/get_bank_transfers/001.json",
        "crypto/fixtures/get_all_crypto_orders/001.json",
        "crypto/fixtures/get_crypto_positions/001.json",
        "crypto/fixtures/load_crypto_profile/001.json",
        "documents/export/fixtures/get_all_crypto_orders/001.json",
        "options/lookups/fixtures/index-get_chains-SPX/001.json",
        "options/positions/fixtures/get_aggregate_open_positions/001.json",
        "options/positions/fixtures/get_events/002.json",
        "options/positions/fixtures/get_open_option_positions/001.json",
    ),
    "instrument_aapl.json": (
        "documents/export/fixtures/get_symbol_by_url/001.json",
        "market_data/lookups/fixtures/get_instrument_by_url/001.json",
        "market_data/lookups/fixtures/get_name_by_url/001.json",
        "market_data/lookups/fixtures/get_symbol_by_url/001.json",
    ),
    "instrument_page_aapl.json": (
        "market_data/company/fixtures/get_ratings/001.json",
        "market_data/company/fixtures/get_splits/001.json",
        "market_data/lookups/fixtures/find_instrument_data/001.json",
        "market_data/lookups/fixtures/get_instruments_by_symbols/001.json",
        "market_data/lookups/fixtures/get_name_by_symbol/001.json",
        "market_data/lookups/fixtures/get_pricebook_by_symbol/001.json",
        "market_data/lookups/fixtures/get_stock_quote_by_symbol/001.json",
        "option_orders/placement/fixtures/get_option_instrument_data/001.json",
        "option_orders/spreads/fixtures/get_option_instrument_data/001.json",
        "options/index/fixtures/get_chains/001.json",
        "options/lookups/fixtures/find_tradable_options/001.json",
        "options/lookups/fixtures/get_chains/001.json",
        "options/lookups/fixtures/get_option_instrument_data/001.json",
        "options/positions/fixtures/get_events/001.json",
        "options/positions/fixtures/get_option_historicals/001.json",
        "options/quotes/fixtures/find_options_by_expiration/001.json",
        "options/quotes/fixtures/find_options_by_expiration_and_strike/001.json",
        "options/quotes/fixtures/find_options_by_specific_profitability/001.json",
        "options/quotes/fixtures/find_options_by_strike/001.json",
        "options/quotes/fixtures/get_option_market_data/001.json",
        "stock_orders/history/fixtures/get_instruments_by_symbols/001.json",
    ),
    "instrument_page_ocgn.json": (
        "stock_orders/placement/fixtures/instruments.json",
        "stock_orders/tax_lots/fixtures/instrument.json",
    ),
    "market_hours_open.json": (
        "market_data/markets/fixtures/get_market_hours/001.json",
        "market_data/markets/fixtures/get_market_next_open_hours/002.json",
        "market_data/markets/fixtures/get_market_next_open_hours/003.json",
        "market_data/markets/fixtures/get_market_next_open_hours_after_date/001.json",
        "market_data/markets/fixtures/get_market_next_open_hours_after_date/002.json",
        "market_data/markets/fixtures/get_market_today_hours/002.json",
    ),
    "markets.json": (
        "market_data/markets/fixtures/get_market_next_open_hours/001.json",
        "market_data/markets/fixtures/get_market_today_hours/001.json",
        "market_data/markets/fixtures/get_markets/001.json",
    ),
    "option_chain_aapl.json": (
        "option_orders/index/fixtures/get_chains/002.json",
        "options/index/fixtures/get_chains/002.json",
        "options/lookups/fixtures/get_chains/002.json",
    ),
    "option_instrument_58ed3651.json": (
        "option_orders/index/fixtures/get_option_instrument_data_by_id/001.json",
        "option_orders/placement/fixtures/get_option_instrument_data_by_id/001.json",
        "option_orders/spreads/fixtures/get_option_instrument_data_by_id/001.json",
        "options/lookups/fixtures/get_option_instrument_data_by_id/001.json",
    ),
    "option_instrument_page_58ed3651.json": (
        "option_orders/placement/fixtures/get_option_instrument_data/002.json",
        "option_orders/spreads/fixtures/get_option_instrument_data/002.json",
        "options/lookups/fixtures/get_option_instrument_data/002.json",
        "options/positions/fixtures/get_option_historicals/002.json",
        "options/quotes/fixtures/find_options_by_expiration_and_strike/003.json",
        "options/quotes/fixtures/find_options_by_specific_profitability/003.json",
        "options/quotes/fixtures/get_option_market_data/002.json",
    ),
    "option_instrument_page_a79bd962.json": (
        "option_orders/index/fixtures/find_tradable_options/003.json",
        "options/index/fixtures/find_tradable_options/003.json",
        "options/lookups/fixtures/find_tradable_options/003.json",
        "options/quotes/fixtures/find_options_by_expiration/003.json",
    ),
    "option_market_data_page.json": (
        "options/index/fixtures/get_option_market_data_by_id/002.json",
        "options/quotes/fixtures/get_option_market_data/004.json",
        "options/quotes/fixtures/get_option_market_data_by_id/002.json",
    ),
    "option_market_data_page_no_greeks.json": (
        "options/quotes/fixtures/find_options_by_expiration_and_strike/005.json",
        "options/quotes/fixtures/find_options_by_specific_profitability/005.json",
        "options/quotes/fixtures/find_options_by_strike/009.json",
    ),
    "option_order_filled.json": (
        "option_orders/history/fixtures/get_option_order_info/001.json",
        "option_orders/index/fixtures/get_option_order_info/001.json",
        "option_orders/placement/fixtures/get_option_order_info/001.json",
        "option_orders/spreads/fixtures/get_option_order_info/001.json",
    ),
    "option_orders_page.json": (
        "documents/export/fixtures/get_all_option_orders/001.json",
        "option_orders/history/fixtures/get_all_open_option_orders/001.json",
        "option_orders/history/fixtures/get_all_option_orders/001.json",
    ),
    "pricebook_aapl.json": (
        "market_data/lookups/fixtures/get_pricebook_by_id/001.json",
        "market_data/lookups/fixtures/get_pricebook_by_symbol/002.json",
    ),
    "quote_page_aapl.json": (
        "documents/watchlists/fixtures/get_quotes/001.json",
        "market_data/company/fixtures/get_quotes/001.json",
        "market_data/lookups/fixtures/get_latest_price/001.json",
        "market_data/lookups/fixtures/get_quotes/001.json",
    ),
    "quote_page_ocgn.json": (
        "stock_orders/placement/fixtures/quotes.json",
        "stock_orders/tax_lots/fixtures/quote.json",
    ),
    "rejection_non_field.json": (
        "stock_orders/placement/fixtures/rejection-non-field.json",
        "stock_orders/tax_lots/fixtures/rejection.json",
    ),
    "stock_order_unconfirmed_limit_buy.json": (
        "stock_orders/cancels/fixtures/limit_buy_resting/005.json",
        "stock_orders/history/fixtures/placement_answer/001.json",
        "stock_orders/placement/fixtures/order.json",
        "stock_orders/tax_lots/fixtures/order.json",
    ),
    "stock_orders_page_1.json": (
        "documents/export/fixtures/get_all_stock_orders/001.json",
        "stock_orders/cancels/fixtures/get_all_open_stock_orders/001.json",
        "stock_orders/history/fixtures/get_all_stock_orders/001.json",
    ),
    "stock_orders_page_2.json": (
        "documents/export/fixtures/get_all_stock_orders/002.json",
        "stock_orders/cancels/fixtures/get_all_open_stock_orders/002.json",
        "stock_orders/history/fixtures/get_all_stock_orders/002.json",
    ),
    "stock_quote_aapl.json": (
        "market_data/lookups/fixtures/get_stock_quote_by_id/001.json",
        "market_data/lookups/fixtures/get_stock_quote_by_symbol/002.json",
    ),
    "user_profile.json": (
        "accounts/records/fixtures/user_profile.json",
        "documents/watchlists/fixtures/load_user_profile/001.json",
    ),
}

_SHARED_BY_PATH: Final = {
    (TESTS / path).resolve(): name for name, paths in SHARED.items() for path in paths
}


def shared_fixture(name: str) -> Any:
    """A fresh parse of ``tests/fixtures/<name>``, so a test may change it."""
    return json.loads((SHARED_DIR / name).read_text(encoding="utf-8"))


def read_fixture(path: Path) -> Any:
    """A fresh parse of the package fixture at ``path``, from its shared file if ``SHARED`` lists it."""
    name = _SHARED_BY_PATH.get(path.resolve())
    if name is None:
        return json.loads(path.read_text(encoding="utf-8"))
    return shared_fixture(name)


def shared_paths(directory: Path) -> set[str]:
    """The fixture paths under ``directory`` that ``SHARED`` reads from ``tests/fixtures/``."""
    root = directory.resolve()
    return {
        path.relative_to(root).as_posix() for path in _SHARED_BY_PATH if path.is_relative_to(root)
    }

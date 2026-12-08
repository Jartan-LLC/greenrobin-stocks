"""The package-level names 3.4.16 exported and 4.0.0 removed, and the error each raises.

``REMOVED_NAMES`` is 3.4.16's ``__all__``. The package root raises ``RemovedNameError`` for
each of them, and the tests read this one constant, so no second list exists.
"""

from typing import Final, cast

from greenrobin_stocks._core.errors import GreenrobinStocksError

REMOVED_NAMES: Final[frozenset[str]] = frozenset(
    {
        "build_holdings",
        "build_user_profile",
        "cancel_all_crypto_orders",
        "cancel_all_option_orders",
        "cancel_all_stock_orders",
        "cancel_crypto_order",
        "cancel_option_order",
        "cancel_stock_order",
        "delete_symbols_from_watchlist",
        "deposit_funds_to_robinhood_account",
        "download_all_documents",
        "download_document",
        "export_completed_crypto_orders",
        "export_completed_option_orders",
        "export_completed_stock_orders",
        "filter_data",
        "find_instrument_data",
        "find_options_by_expiration",
        "find_options_by_expiration_and_strike",
        "find_options_by_specific_profitability",
        "find_options_by_strike",
        "find_stock_orders",
        "find_tradable_options",
        "get_aggregate_open_positions",
        "get_aggregate_positions",
        "get_all_crypto_orders",
        "get_all_open_crypto_orders",
        "get_all_open_option_orders",
        "get_all_open_stock_orders",
        "get_all_option_orders",
        "get_all_option_positions",
        "get_all_positions",
        "get_all_stock_orders",
        "get_all_stocks_from_market_tag",
        "get_all_watchlists",
        "get_bank_account_info",
        "get_bank_transfers",
        "get_card_transactions",
        "get_chains",
        "get_crypto_currency_pairs",
        "get_crypto_historicals",
        "get_crypto_info",
        "get_crypto_order_info",
        "get_crypto_positions",
        "get_crypto_quote",
        "get_crypto_quote_from_id",
        "get_currency_pairs",
        "get_day_trades",
        "get_dividends",
        "get_dividends_by_instrument",
        "get_documents",
        "get_earnings",
        "get_events",
        "get_fundamentals",
        "get_historical_portfolio",
        "get_instrument_by_url",
        "get_instruments_by_symbols",
        "get_interest_payments",
        "get_latest_notification",
        "get_latest_price",
        "get_linked_bank_accounts",
        "get_margin_calls",
        "get_margin_interest",
        "get_market_hours",
        "get_market_next_open_hours",
        "get_market_next_open_hours_after_date",
        "get_market_options",
        "get_market_today_hours",
        "get_markets",
        "get_name_by_symbol",
        "get_name_by_url",
        "get_news",
        "get_notifications",
        "get_open_option_positions",
        "get_open_stock_positions",
        "get_option_historicals",
        "get_option_instrument_data",
        "get_option_instrument_data_by_id",
        "get_option_market_data",
        "get_option_market_data_by_id",
        "get_option_order_info",
        "get_pricebook_by_id",
        "get_pricebook_by_symbol",
        "get_quotes",
        "get_ratings",
        "get_referrals",
        "get_splits",
        "get_stock_historicals",
        "get_stock_loan_payments",
        "get_stock_order_info",
        "get_stock_quote_by_id",
        "get_stock_quote_by_symbol",
        "get_subscription_fees",
        "get_symbol_by_url",
        "get_top_100",
        "get_top_movers",
        "get_top_movers_sp500",
        "get_total_dividends",
        "get_watchlist_by_name",
        "get_wire_transfers",
        "load_account_profile",
        "load_basic_profile",
        "load_crypto_profile",
        "load_investment_profile",
        "load_phoenix_account",
        "load_portfolio_profile",
        "load_security_profile",
        "load_user_profile",
        "login",
        "logout",
        "order",
        "order_buy_crypto_by_price",
        "order_buy_crypto_by_quantity",
        "order_buy_crypto_limit",
        "order_buy_crypto_limit_by_price",
        "order_buy_fractional_by_price",
        "order_buy_fractional_by_quantity",
        "order_buy_limit",
        "order_buy_market",
        "order_buy_option_limit",
        "order_buy_option_stop_limit",
        "order_buy_stop_limit",
        "order_buy_stop_loss",
        "order_buy_trailing_stop",
        "order_crypto",
        "order_option_credit_spread",
        "order_option_debit_spread",
        "order_option_spread",
        "order_sell_crypto_by_price",
        "order_sell_crypto_by_quantity",
        "order_sell_crypto_limit",
        "order_sell_crypto_limit_by_price",
        "order_sell_fractional_by_price",
        "order_sell_fractional_by_quantity",
        "order_sell_limit",
        "order_sell_market",
        "order_sell_option_limit",
        "order_sell_option_stop_limit",
        "order_sell_stop_limit",
        "order_sell_stop_loss",
        "order_sell_trailing_stop",
        "post_symbols_to_watchlist",
        "request_delete",
        "request_document",
        "request_get",
        "request_post",
        "unlink_bank_account",
        "update_session",
        "withdrawl_funds_to_bank_account",
    }
)


class RemovedNameError(GreenrobinStocksError, ImportError):
    """A package-level name 3.4.16 exported was used; 4.0.0 removed it.

    Most of these names are ``Client`` methods in 4.0.0; the migration guide the message
    links says what to use instead of each one.

    It derives from ``ImportError`` so that ``from greenrobin_stocks import <name>`` keeps
    its message: Python replaces an ``AttributeError`` raised there with a bare one. So
    ``hasattr(greenrobin_stocks, name)`` and ``getattr`` with a default raise it too, rather
    than answering ``False`` or the default: they catch only ``AttributeError``.
    """

    def __init__(self, name: str) -> None:
        """Build the error for ``name``, a name in ``REMOVED_NAMES``.

        Args:
            name: The removed name the caller used.
        """
        super().__init__(
            f"greenrobin_stocks.{name} was removed in 4.0.0: the migration guide,"
            " https://jartan-llc.github.io/greenrobin-stocks/migrating.html, says what"
            " to use instead, most often a method of greenrobin_stocks.Client"
            " (rh = greenrobin_stocks.Client())",
            name="greenrobin_stocks",
        )

    def __reduce__(self) -> tuple[object, ...]:
        """Rebuild as the base does, adding ``msg``, which ``ImportError``'s state leaves out."""
        rebuild, args, *state = super().__reduce__()
        kept = cast("dict[str, object]", state[0]) if state else {}
        return (rebuild, args, {**kept, "msg": self.msg})

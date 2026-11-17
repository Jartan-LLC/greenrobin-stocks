"""Contains functions for positions, portfolio history, dividends, day trades and margin calls."""

import logging
from collections.abc import Iterable
from typing import Any, overload

import httpx2

from greenrobin_stocks.globals import login_required
from greenrobin_stocks.profiles import load_account_profile, load_portfolio_profile
from greenrobin_stocks.request import JSONObject, filter_data, positions_url, request_get
from greenrobin_stocks.stocks import (
    get_fundamentals,
    get_instrument_by_url,
    get_latest_price,
    get_name_by_symbol,
    id_for_stock,
)

logger = logging.getLogger(__name__)


@overload
def load_phoenix_account(info: None = None) -> JSONObject | None: ...
@overload
def load_phoenix_account(info: str) -> Any: ...
@login_required
def load_phoenix_account(info: str | None = None) -> Any:
    """Returns unified information about your account.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs. If ``info`` is given, a list of that key's
        values instead.

        Dictionary keys: ``account_buying_power``, ``cash_available_from_instant_deposits``,
        ``cash_held_for_currency_orders``, ``cash_held_for_dividends``,
        ``cash_held_for_equity_orders``, ``cash_held_for_options_collateral``,
        ``cash_held_for_orders``, ``crypto``, ``crypto_buying_power``, ``equities``,
        ``extended_hours_portfolio_equity``, ``instant_allocated``, ``levered_amount``,
        ``near_margin_call``, ``options_buying_power``, ``portfolio_equity``,
        ``portfolio_previous_close``, ``previous_close``, ``regular_hours_portfolio_equity``,
        ``total_equity``, ``total_extended_hours_equity``,
        ``total_extended_hours_market_value``, ``total_market_value``,
        ``total_regular_hours_equity``, ``total_regular_hours_market_value``,
        ``uninvested_cash``, ``withdrawable_cash``.
    """
    url = phoenix_url()
    data = request_get(url, "regular")
    return filter_data(data, info)


@overload
def get_historical_portfolio(
    interval: str | None = None,
    span: str = "week",
    bounds: str = "regular",
    info: None = None,
) -> JSONObject | list[None] | None: ...
@overload
def get_historical_portfolio(interval: str | None, span: str, bounds: str, info: str) -> Any: ...
@overload
def get_historical_portfolio(
    interval: str | None = None, span: str = "week", bounds: str = "regular", *, info: str
) -> Any: ...
@login_required
def get_historical_portfolio(
    interval: str | None = None,
    span: str = "week",
    bounds: str = "regular",
    info: str | None = None,
) -> Any:
    """Returns the historical values of the account's portfolio.

    Args:
        interval: The time between data points: '5minute', '10minute', 'hour', 'day' or
            'week'. The default None is rejected.
        span: The time frame of the data: 'day', 'week', 'month', '3month', 'year', '5year'
            or 'all'.
        bounds: The hours of the day to include: 'regular', 'extended' or 'trading'.
            'extended' and 'trading' need a span of 'day'.
        info: Will filter the results to get a specific value.

    Returns:
        The portfolio's historical data. If ``info`` is given, the value of that key
        instead. [None] if an argument is invalid, with the error logged.
    """
    interval_check = ["5minute", "10minute", "hour", "day", "week"]
    span_check = ["day", "week", "month", "3month", "year", "5year", "all"]
    bounds_check = ["extended", "regular", "trading"]

    if interval not in interval_check:
        if interval is None and (bounds != "regular" and span != "all"):
            logger.error('ERROR: Interval must be None for "all" span "regular" bounds')
            return [None]
        logger.error('ERROR: Interval must be "5minute","10minute","hour","day",or "week"')
        return [None]
    if span not in span_check:
        logger.error('ERROR: Span must be "day","week","month","3month","year",or "5year"')
        return [None]
    if bounds not in bounds_check:
        logger.error('ERROR: Bounds must be "extended","regular",or "trading"')
        return [None]
    if bounds in ("extended", "trading") and span != "day":
        logger.error('ERROR: extended and trading bounds can only be used with a span of "day"')
        return [None]

    account = load_account_profile(info="account_number")
    url = portfolis_historicals_url(account)
    payload = {"interval": interval, "span": span, "bounds": bounds}
    data = request_get(url, "regular", payload)

    return filter_data(data, info)


@overload
def get_all_positions(info: None = None) -> list[JSONObject]: ...
@overload
def get_all_positions(info: str) -> list[Any]: ...
@login_required
def get_all_positions(info: str | None = None) -> Any:
    """Returns a list containing every position ever traded.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each ticker. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``url``, ``instrument``, ``account``, ``account_number``,
        ``average_buy_price``, ``pending_average_buy_price``, ``quantity``,
        ``intraday_average_buy_price``, ``intraday_quantity``, ``shares_held_for_buys``,
        ``shares_held_for_sells``, ``shares_held_for_stock_grants``,
        ``shares_held_for_options_collateral``, ``shares_held_for_options_events``,
        ``shares_pending_from_options_events``, ``updated_at``, ``created_at``.
    """
    url = positions_url()
    data = request_get(url, "pagination")

    return filter_data(data, info)


@overload
def get_open_stock_positions(
    account_number: str | None = None, info: None = None
) -> list[JSONObject]: ...
@overload
def get_open_stock_positions(account_number: str | None, info: str) -> list[Any]: ...
@overload
def get_open_stock_positions(account_number: str | None = None, *, info: str) -> list[Any]: ...
@login_required
def get_open_stock_positions(account_number: str | None = None, info: str | None = None) -> Any:
    """Returns a list of stocks that are currently held.

    Args:
        account_number: The Robinhood account number to get positions for. If None, the
            results are not limited to one account.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each ticker. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``url``, ``instrument``, ``account``, ``account_number``,
        ``average_buy_price``, ``pending_average_buy_price``, ``quantity``,
        ``intraday_average_buy_price``, ``intraday_quantity``, ``shares_held_for_buys``,
        ``shares_held_for_sells``, ``shares_held_for_stock_grants``,
        ``shares_held_for_options_collateral``, ``shares_held_for_options_events``,
        ``shares_pending_from_options_events``, ``updated_at``, ``created_at``.
    """
    url = positions_url(account_number=account_number)
    payload = {"nonzero": "true"}
    data = request_get(url, "pagination", payload)

    return filter_data(data, info)


@overload
def get_dividends(info: None = None) -> list[JSONObject]: ...
@overload
def get_dividends(info: str) -> list[Any]: ...
@login_required
def get_dividends(info: str | None = None) -> Any:
    """Returns a list of dividend transactions.

    Each one includes information such as the percentage rate, amount, shares of held
    stock, and date paid.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each dividend payment. If ``info`` is
        given, a list of that key's values instead.

        Dictionary keys: ``id``, ``url``, ``account``, ``instrument``, ``amount``, ``rate``,
        ``position``, ``withholding``, ``record_date``, ``payable_date``, ``paid_at``,
        ``state``, ``nra_withholding``, ``drip_enabled``.
    """
    url = dividends_url()
    data = request_get(url, "pagination")

    return filter_data(data, info)


@login_required
def get_total_dividends() -> float:
    """Returns the total amount of dividends paid or reinvested to the account.

    Returns:
        The total dollar amount of dividends, as a float.
    """
    url = dividends_url()
    data = request_get(url, "pagination")

    dividend_total = 0
    for item in data:
        if item is None:
            # The TypeError that indexing None raised; #6 changes how a failed request reports.
            raise TypeError("the dividends request returned no data")
        dividend_total += (
            float(item["amount"])
            if (item["state"] == "paid" or item["state"] == "reinvested")
            else 0
        )
    return dividend_total


@login_required
def get_dividends_by_instrument(
    instrument: str, dividend_data: Iterable[JSONObject]
) -> dict[str, str] | None:
    """Returns a stock's dividend figures from the account's dividend data.

    Args:
        instrument: The URL of the stock's instrument.
        dividend_data: The list that get_dividends() returns.

    Returns:
        A dictionary of three strings, each with two decimal places, or None if
        ``dividend_data`` holds no dividend for the instrument:

        * ``dividend_rate``: the rate paid for a single share of the stock;
        * ``total_dividend``: the total dividend paid, based on the total shares of the
          stock;
        * ``amount_paid_to_date``: the total amount the account earned from the stock.
    """
    # global dividend_data
    try:
        data: list[JSONObject] = list(
            filter(lambda x: x["instrument"] == instrument, dividend_data)
        )

        dividend = float(data[0]["rate"])
        total_dividends = float(data[0]["amount"])
        total_amount_paid = float(sum([float(d["amount"]) for d in data]))

        return {
            "dividend_rate": f"{dividend:.2f}",
            "total_dividend": f"{total_dividends:.2f}",
            "amount_paid_to_date": f"{total_amount_paid:.2f}",
        }
    except (IndexError, KeyError, TypeError, ValueError):
        pass


@login_required
def get_margin_calls(symbol: str | None = None) -> list[JSONObject] | list[None] | None:
    """Returns either all margin calls or margin calls for a specific stock.

    Args:
        symbol: Will determine which stock to get margin calls for.

    Returns:
        A list of dictionaries of key/value pairs for each margin call.
    """
    url = margin_url()
    if symbol:
        try:
            symbol = symbol.upper().strip()
        except AttributeError as message:
            logger.info("%s", message)
            return None
        payload = {"equity_instrument_id": id_for_stock(symbol)}
        data = request_get(url, "results", payload)
    else:
        data = request_get(url, "results")

    return data


@overload
def get_day_trades(info: None = None) -> JSONObject | None: ...
@overload
def get_day_trades(info: str) -> Any: ...
@login_required
def get_day_trades(info: str | None = None) -> Any:
    """Returns recent day trades.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each day trade. If ``info`` is given, a
        list of that key's values instead.
    """
    account = load_account_profile(info="account_number")
    url = daytrades_url(account)
    data = request_get(url, "regular")
    return filter_data(data, info)


@login_required
def build_holdings(with_dividends: bool = False) -> dict[str, dict[str, Any]]:  # noqa: PLR0912, PLR0915 -- a guard per failed request; split in the later refactor
    """Builds a dictionary of important information about the stocks and positions held.

    Args:
        with_dividends: If True, include dividend information.

    Returns:
        A dictionary where the keys are the stock tickers and the value is another dictionary
        that has the stock price, quantity held, equity, percent change, equity change, type,
        name, id, pe ratio, percentage of portfolio, and average buy price.
    """
    positions_data = get_open_stock_positions()
    portfolios_data = load_portfolio_profile()
    accounts_data = load_account_profile()

    dividend_data: list[JSONObject] = []
    # user wants dividend information in their holdings
    if with_dividends is True:
        dividend_data = get_dividends()

    if not positions_data or not portfolios_data or not accounts_data:
        return {}

    if portfolios_data["extended_hours_equity"] is not None:
        total_equity = max(
            float(portfolios_data["equity"]), float(portfolios_data["extended_hours_equity"])
        )
    else:
        total_equity = float(portfolios_data["equity"])

    cash = "{:.2f}".format(
        float(accounts_data["cash"]) + float(accounts_data["uncleared_deposits"])
    )

    holdings: dict[str, dict[str, Any]] = {}
    for item in positions_data:
        # It is possible for positions_data to be [None]
        if not item:
            continue

        try:
            instrument_data = get_instrument_by_url(item["instrument"])
            if instrument_data is None:
                # Skips the position, as the TypeError this None caused did; see #6.
                continue
            symbol = instrument_data["symbol"]
            fundamental_data = get_fundamentals(symbol)[0]

            price = get_latest_price(instrument_data["symbol"])[0]
            quantity = item["quantity"]
            if price is None:
                # Skips the position, as the TypeError this None caused did; see #6.
                continue
            equity = float(item["quantity"]) * float(price)
            equity_change = (float(quantity) * float(price)) - (
                float(quantity) * float(item["average_buy_price"])
            )
            percentage = (
                float(item["quantity"]) * float(price) * 100 / (float(total_equity) - float(cash))
            )
            if float(item["average_buy_price"]) == 0.0:
                percent_change = 0.0
            else:
                percent_change = (
                    (float(price) - float(item["average_buy_price"]))
                    * 100
                    / float(item["average_buy_price"])
                )
            if float(item["intraday_average_buy_price"]) == 0.0:
                intraday_percent_change = 0.0
            else:
                intraday_percent_change = (
                    (float(price) - float(item["intraday_average_buy_price"]))
                    * 100
                    / float(item["intraday_average_buy_price"])
                )
            holdings[symbol] = {"price": price}
            holdings[symbol].update({"quantity": quantity})
            holdings[symbol].update({"average_buy_price": item["average_buy_price"]})
            holdings[symbol].update({"equity": f"{equity:.2f}"})
            holdings[symbol].update({"percent_change": f"{percent_change:.2f}"})
            holdings[symbol].update({"intraday_percent_change": f"{intraday_percent_change:.2f}"})
            holdings[symbol].update({"equity_change": f"{equity_change:2f}"})
            holdings[symbol].update({"type": instrument_data["type"]})
            holdings[symbol].update({"name": get_name_by_symbol(symbol)})
            holdings[symbol].update({"id": instrument_data["id"]})
            if fundamental_data is None:
                # Ends this holding here, as the TypeError this None caused did; see #6.
                continue
            holdings[symbol].update({"pe_ratio": fundamental_data["pe_ratio"]})
            holdings[symbol].update({"percentage": f"{percentage:.2f}"})

            if with_dividends is True:
                # dividend_data was retrieved earlier
                dividends = get_dividends_by_instrument(item["instrument"], dividend_data)
                # No dividend: update(None) raised a TypeError here, which ended the holding.
                if dividends is not None:
                    holdings[symbol].update(dividends)

        except (
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            ZeroDivisionError,
            httpx2.HTTPError,
            httpx2.InvalidURL,
        ):
            pass

    return holdings


@login_required
def build_user_profile(account_number: str | None = None) -> dict[str, Any]:
    """Builds a dictionary of important information about the user account.

    Args:
        account_number: The Robinhood account number. If None, the first account listed.

    Returns:
        A dictionary with the keys 'equity', 'extended_hours_equity', 'cash' and
        'dividend_total'.
    """
    user: dict[str, Any] = {}

    portfolios_data = load_portfolio_profile(account_number=account_number)
    accounts_data = load_account_profile(account_number=account_number)

    if portfolios_data:
        user["equity"] = portfolios_data["equity"]
        user["extended_hours_equity"] = portfolios_data["extended_hours_equity"]

    if accounts_data:
        cash = "{:.2f}".format(
            float(accounts_data["portfolio_cash"])
        )  # float(accounts_data['cash']) + uncleared_deposits
        user["cash"] = cash

    user["dividend_total"] = get_total_dividends()

    return user


def portfolis_historicals_url(account_number: str) -> str:
    """Returns the URL of a portfolio's historical values.

    Args:
        account_number: The Robinhood account number.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/portfolios/historicals/{account_number}/"


def phoenix_url() -> str:
    """Returns the URL of the unified account information."""
    return "https://phoenix.robinhood.com/accounts/unified"


def daytrades_url(account: str) -> str:
    """Returns the URL of an account's recent day trades.

    Args:
        account: The Robinhood account number.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/accounts/{account}/recent_day_trades/"


def dividends_url() -> str:
    """Returns the URL of the dividends."""
    return "https://api.robinhood.com/dividends/"


def margin_url() -> str:
    """Returns the URL of the margin calls."""
    return "https://api.robinhood.com/margin/calls/"

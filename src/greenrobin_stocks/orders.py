"""Contains all functions for placing orders for stocks, options, and crypto."""

import logging
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, overload
from uuid import uuid4

import requests

from greenrobin_stocks.crypto import get_crypto_id, get_crypto_quote_from_id, load_crypto_profile
from greenrobin_stocks.helper import (
    JSONObject,
    error_argument_not_key_in_dictionary,
    filter_data,
    id_for_option,
    login_required,
    request_get,
    request_post,
    round_price,
)
from greenrobin_stocks.profiles import load_account_profile
from greenrobin_stocks.stocks import get_instruments_by_symbols, get_latest_price
from greenrobin_stocks.urls import (
    cancel_url,
    crypto_cancel_url,
    crypto_orders_url,
    option_cancel_url,
    option_instruments_url,
    option_orders_url,
    order_crypto_url,
    orders_url,
)

logger = logging.getLogger(__name__)


def _open_orders(orders: list[JSONObject] | list[None], cancel_key: str) -> list[JSONObject]:
    """Returns the orders that can still be cancelled: those whose ``cancel_key`` is set."""
    open_orders: list[JSONObject] = []
    for item in orders:
        if item is None:
            # The TypeError that indexing None raised; #6 changes how a failed request reports.
            raise TypeError("the orders request returned no data")
        if item[cancel_key] is not None:
            open_orders.append(item)
    return open_orders


def _first_price(prices: list[str | None]) -> str | float:
    """Returns the first of ``get_latest_price``'s prices, or 0.0 if it returned none."""
    price = next(iter(prices), 0.00)
    if price is None:
        # The TypeError that round_price(None) or float(None) raised; #6 changes how a
        # failed request reports.
        raise TypeError("the quote request returned no price")
    return price


@overload
def get_all_stock_orders(
    info: None = None, account_number: str | None = None, start_date: str | None = None
) -> list[JSONObject]: ...
@overload
def get_all_stock_orders(
    info: str, account_number: str | None = None, start_date: str | None = None
) -> list[Any]: ...
@login_required
def get_all_stock_orders(
    info: str | None = None, account_number: str | None = None, start_date: str | None = None
) -> Any:
    """Returns a list of all the orders that have been processed for the account.

    Args:
        info: Will filter the results to get a specific value.
        account_number: The Robinhood account number to get orders for. If None, the orders are
            not limited to one account.
        start_date: Sets the date of when to start returning orders. If None, all orders up to
            the current date and time.

    Returns:
        A list of dictionaries of key/value pairs for each order. If ``info`` is given, a list
        of that key's values instead.
    """
    url = orders_url(account_number=account_number, start_date=start_date)
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_all_option_orders(
    info: None = None, account_number: str | None = None, start_date: str | None = None
) -> list[JSONObject]: ...
@overload
def get_all_option_orders(
    info: str, account_number: str | None = None, start_date: str | None = None
) -> list[Any]: ...
@login_required
def get_all_option_orders(
    info: str | None = None, account_number: str | None = None, start_date: str | None = None
) -> Any:
    """Returns a list of all the option orders that have been processed for the account.

    Args:
        info: Will filter the results to get a specific value.
        account_number: The Robinhood account number to get orders for. If None, the orders are
            not limited to one account.
        start_date: Sets the date of when to start returning orders. If None, all orders up to
            the current date and time.

    Returns:
        A list of dictionaries of key/value pairs for each option order. If ``info`` is given, a
        list of that key's values instead.
    """
    url = option_orders_url(account_number=account_number, start_date=start_date)
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_all_crypto_orders(info: None = None) -> list[JSONObject]: ...
@overload
def get_all_crypto_orders(info: str) -> list[Any]: ...
@login_required
def get_all_crypto_orders(info: str | None = None) -> Any:
    """Returns a list of all the crypto orders that have been processed for the account.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each crypto order. If ``info`` is given, a
        list of that key's values instead.
    """
    url = crypto_orders_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_all_open_stock_orders(
    info: None = None, account_number: str | None = None
) -> list[JSONObject]: ...
@overload
def get_all_open_stock_orders(info: str, account_number: str | None = None) -> list[Any]: ...
@login_required
def get_all_open_stock_orders(info: str | None = None, account_number: str | None = None) -> Any:
    """Returns a list of all the stock orders that are currently open.

    Args:
        info: Will filter the results to get a specific value.
        account_number: The Robinhood account number to get orders for. If None, the orders are
            not limited to one account.

    Returns:
        A list of dictionaries of key/value pairs for each open order, that is each order that
        can still be cancelled. If ``info`` is given, a list of that key's values instead.
    """
    url = orders_url(account_number=account_number)
    data = _open_orders(request_get(url, "pagination"), "cancel")

    return filter_data(data, info)


@overload
def get_all_open_option_orders(
    info: None = None, account_number: str | None = None
) -> list[JSONObject]: ...
@overload
def get_all_open_option_orders(info: str, account_number: str | None = None) -> list[Any]: ...
@login_required
def get_all_open_option_orders(info: str | None = None, account_number: str | None = None) -> Any:
    """Returns a list of all the option orders that are currently open.

    Args:
        info: Will filter the results to get a specific value.
        account_number: The Robinhood account number to get orders for. If None, the orders are
            not limited to one account.

    Returns:
        A list of dictionaries of key/value pairs for each open order, that is each order that
        can still be cancelled. If ``info`` is given, a list of that key's values instead.
    """
    url = option_orders_url(account_number=account_number)
    data = _open_orders(request_get(url, "pagination"), "cancel_url")

    return filter_data(data, info)


@overload
def get_all_open_crypto_orders(info: None = None) -> list[JSONObject]: ...
@overload
def get_all_open_crypto_orders(info: str) -> list[Any]: ...
@login_required
def get_all_open_crypto_orders(info: str | None = None) -> Any:
    """Returns a list of all the crypto orders that are currently open.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each open order, that is each order that
        can still be cancelled. If ``info`` is given, a list of that key's values instead.
    """
    url = crypto_orders_url()
    data = _open_orders(request_get(url, "pagination"), "cancel_url")

    return filter_data(data, info)


@login_required
def get_stock_order_info(order_id: str) -> JSONObject | None:
    """Returns the information for a single order.

    Args:
        order_id: The ID associated with the order. Can be found using get_all_stock_orders().

    Returns:
        A dictionary of key/value pairs for the order.
    """
    url = orders_url(order_id)
    return request_get(url)


@login_required
def get_option_order_info(order_id: str) -> JSONObject | None:
    """Returns the information for a single option order.

    Args:
        order_id: The ID associated with the option order.

    Returns:
        A dictionary of key/value pairs for the order.
    """
    url = option_orders_url(order_id)
    return request_get(url)


@login_required
def get_crypto_order_info(order_id: str) -> JSONObject | None:
    """Returns the information for a single crypto order.

    Args:
        order_id: The ID associated with the crypto order.

    Returns:
        A dictionary of key/value pairs for the order.
    """
    url = crypto_orders_url(order_id)
    return request_get(url)


@login_required
def find_stock_orders(**arguments: Any) -> list[JSONObject] | list[None]:
    """Returns a list of the stock orders that match the keyword parameters.

    Args:
        **arguments: The order fields to match and their values, for example
            ``symbol='FB', cancel=None, quantity=1``. ``symbol`` matches the order's
            instrument.

    Returns:
        A list of the orders whose fields all match, or every order if no keyword is given.
        [None] if a keyword is not a field of the orders, with the error logged.
    """
    url = orders_url()
    data = request_get(url, "pagination")

    if len(arguments) == 0:
        return data

    orders: list[JSONObject] = []
    for item in data:
        if item is None:
            # The TypeError that indexing None raised; #6 changes how a failed request reports.
            raise TypeError("the orders request returned no data")
        item["quantity"] = str(float(item["quantity"]))
        item["cumulative_quantity"] = str(float(item["cumulative_quantity"]))
        orders.append(item)

    if "symbol" in arguments:
        arguments["instrument"] = get_instruments_by_symbols(arguments["symbol"], info="url")[0]
        del arguments["symbol"]

    if "quantity" in arguments:
        arguments["quantity"] = str(arguments["quantity"])

    stop = len(arguments.keys()) - 1
    list_of_orders: list[JSONObject] = []
    for item in orders:
        for i, (key, value) in enumerate(arguments.items()):
            if key not in item:
                logger.error("%s", error_argument_not_key_in_dictionary(key))
                return [None]
            if value != item[key]:
                break
            if i == stop:
                list_of_orders.append(item)

    return list_of_orders


@login_required
def cancel_stock_order(order_id: str) -> JSONObject | None:
    """Cancels a specific order.

    Args:
        order_id: The ID associated with the order. Can be found using
            get_all_stock_orders(info=None).

    Returns:
        The order information for the order that was cancelled.
    """
    url = cancel_url(order_id)
    data = request_post(url)

    if data:
        logger.info("Order %s cancelled", order_id)
    return data


@login_required
def cancel_option_order(order_id: str) -> JSONObject | None:
    """Cancels a specific option order.

    Args:
        order_id: The ID associated with the order. Can be found using
            get_all_option_orders(info=None).

    Returns:
        The order information for the order that was cancelled.
    """
    url = option_cancel_url(order_id)
    data = request_post(url)

    if data:
        logger.info("Order %s cancelled", order_id)
    return data


@login_required
def cancel_crypto_order(order_id: str) -> JSONObject | None:
    """Cancels a specific crypto order.

    Args:
        order_id: The ID associated with the order. Can be found using
            get_all_crypto_orders(info=None).

    Returns:
        The order information for the order that was cancelled.
    """
    url = crypto_cancel_url(order_id)
    data = request_post(url)

    if data:
        logger.info("Order %s cancelled", order_id)
    return data


@login_required
def cancel_all_stock_orders(account_number: str | None = None) -> list[JSONObject]:
    """Cancels all open stock orders.

    Args:
        account_number: The Robinhood account number to cancel orders in. If None, the orders
            are not limited to one account.

    Returns:
        The list of orders that were cancelled.
    """
    url = orders_url(account_number=account_number)
    data = _open_orders(request_get(url, "pagination"), "cancel")

    for item in data:
        request_post(item["cancel"])

    logger.info("All Stock Orders Cancelled")
    return data


@login_required
def cancel_all_option_orders(account_number: str | None = None) -> list[JSONObject]:
    """Cancels all open option orders.

    Args:
        account_number: The Robinhood account number to cancel orders in. If None, the orders
            are not limited to one account.

    Returns:
        The order information for the orders that were cancelled.
    """
    url = option_orders_url(account_number=account_number)
    data = _open_orders(request_get(url, "pagination"), "cancel_url")

    for item in data:
        request_post(item["cancel_url"])

    logger.info("All Option Orders Cancelled")
    return data


@login_required
def cancel_all_crypto_orders() -> list[JSONObject]:
    """Cancels all open crypto orders.

    Returns:
        The order information for the orders that were cancelled.
    """
    url = crypto_orders_url()
    data = _open_orders(request_get(url, "pagination"), "cancel_url")

    for item in data:
        request_post(item["cancel_url"])

    logger.info("All Crypto Orders Cancelled")
    return data


@login_required
def order_buy_market(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a market order to be executed immediately.

    Args:
        symbol: The stock ticker of the stock to purchase.
        quantity: The number of stocks to buy.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the purchase of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "buy",
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_buy_fractional_by_quantity(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gfd",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a market order for fractional shares, specified by the number of shares.

    Good for share fractions up to 6 decimal places. Robinhood does not currently support
    placing limit, stop, or stop loss orders for fractional trades.

    Args:
        symbol: The stock ticker of the stock to purchase.
        quantity: The amount of the fractional shares to buy.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gfd' = good for
            the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the purchase of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "buy",
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_buy_fractional_by_price(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    amount_in_dollars: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gfd",
    extended_hours: bool = False,
    jsonify: bool = True,
    market_hours: str = "regular_hours",
) -> JSONObject | requests.Response | None:
    """Submits a market order for fractional shares, specified by the amount in dollars.

    Good for share fractions up to 6 decimal places. Robinhood does not currently support
    placing limit, stop, or stop loss orders for fractional trades.

    Args:
        symbol: The stock ticker of the stock to purchase.
        amount_in_dollars: The amount in dollars of the fractional shares to buy. At least 1.00.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gfd' = good for
            the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.
        market_hours: When the order may trade: 'regular_hours', 'extended_hours' or
            'all_day_hours'.

    Returns:
        Dictionary that contains information regarding the purchase of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity. None if ``amount_in_dollars`` is below 1.00, with the error logged.
    """
    if amount_in_dollars < 1:
        logger.error("ERROR: Fractional share price should meet minimum 1.00.")
        return None

    # turn the money amount into decimal number of shares
    price = _first_price(get_latest_price(symbol, "ask_price", extended_hours))
    fractional_shares = 0 if (price == 0.00) else round_price(amount_in_dollars / float(price))

    return order(
        symbol,
        fractional_shares,
        "buy",
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
        market_hours=market_hours,
    )


@login_required
def order_buy_limit(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    limit_price: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order to be executed once a certain price is reached.

    Args:
        symbol: The stock ticker of the stock to purchase.
        quantity: The number of stocks to buy.
        limit_price: The price to trigger the buy order.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the purchase of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "buy",
        limit_price=limit_price,
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_buy_stop_loss(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    stop_price: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a stop order to be turned into a market order once a certain stop price is reached.

    Args:
        symbol: The stock ticker of the stock to purchase.
        quantity: The number of stocks to buy.
        stop_price: The price to trigger the market order.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the purchase of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "buy",
        stop_price=stop_price,
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_buy_stop_limit(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    limit_price: float,
    stop_price: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a stop order to be turned into a limit order once a certain stop price is reached.

    Args:
        symbol: The stock ticker of the stock to purchase.
        quantity: The number of stocks to buy.
        limit_price: The limit price of the limit order that the stop price triggers.
        stop_price: The price to trigger the limit order.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the purchase of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "buy",
        limit_price=limit_price,
        stop_price=stop_price,
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_buy_trailing_stop(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    trail_amount: float,
    *,
    trail_type: str = "percentage",
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a trailing stop buy order, turned into a market order when the stop price is reached.

    Args:
        symbol: The stock ticker of the stock to buy.
        quantity: The number of stocks to buy.
        trail_amount: How much to trail by: a percentage or a dollar value, depending on
            ``trail_type``.
        trail_type: Either 'amount' or 'percentage'.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the purchase of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_trailing_stop(
        symbol,
        quantity,
        "buy",
        trail_amount,
        trail_type=trail_type,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_sell_market(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a market order to be executed immediately.

    Args:
        symbol: The stock ticker of the stock to sell.
        quantity: The number of stocks to sell.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "sell",
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_sell_fractional_by_quantity(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gfd",
    extended_hours: bool = False,
    jsonify: bool = True,
    market_hours: str = "regular_hours",
) -> JSONObject | requests.Response | None:
    """Submits a market order for fractional shares, specified by the number of shares.

    Good for share fractions up to 6 decimal places. Robinhood does not currently support
    placing limit, stop, or stop loss orders for fractional trades.

    Args:
        symbol: The stock ticker of the stock to sell.
        quantity: The amount of the fractional shares to sell.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gfd' = good for
            the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.
        market_hours: When the order may trade: 'regular_hours', 'extended_hours' or
            'all_day_hours'.

    Returns:
        Dictionary that contains information regarding the purchase of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "sell",
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
        market_hours=market_hours,
    )


@login_required
def order_sell_fractional_by_price(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    amount_in_dollars: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gfd",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a market order for fractional shares, specified by the amount in dollars.

    Good for share fractions up to 6 decimal places. Robinhood does not currently support
    placing limit, stop, or stop loss orders for fractional trades.

    Args:
        symbol: The stock ticker of the stock to sell.
        amount_in_dollars: The amount in dollars of the fractional shares to sell.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gfd' = good for
            the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the purchase of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    if amount_in_dollars < 1:
        logger.error("ERROR: Fractional share price should meet minimum 1.00.")
        return None
    # turn the money amount into decimal number of shares
    price = _first_price(get_latest_price(symbol, "bid_price", extended_hours))
    fractional_shares = 0 if (price == 0.00) else round_price(amount_in_dollars / float(price))

    return order(
        symbol,
        fractional_shares,
        "sell",
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_sell_limit(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    limit_price: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order to be executed once a certain price is reached.

    Args:
        symbol: The stock ticker of the stock to sell.
        quantity: The number of stocks to sell.
        limit_price: The price to trigger the sell order.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "sell",
        limit_price=limit_price,
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_sell_stop_loss(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    stop_price: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a stop order to be turned into a market order once a certain stop price is reached.

    Args:
        symbol: The stock ticker of the stock to sell.
        quantity: The number of stocks to sell.
        stop_price: The price to trigger the market order.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "sell",
        stop_price=stop_price,
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_sell_stop_limit(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    limit_price: float,
    stop_price: float,
    *,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a stop order to be turned into a limit order once a certain stop price is reached.

    Args:
        symbol: The stock ticker of the stock to sell.
        quantity: The number of stocks to sell.
        limit_price: The limit price of the limit order that the stop price triggers.
        stop_price: The price to trigger the limit order.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order(
        symbol,
        quantity,
        "sell",
        limit_price=limit_price,
        stop_price=stop_price,
        account_number=account_number,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_sell_trailing_stop(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    trail_amount: float,
    *,
    trail_type: str = "percentage",
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a trailing stop sell order, turned into a market order when the stop price is reached.

    Args:
        symbol: The stock ticker of the stock to sell.
        quantity: The number of stocks to sell.
        trail_amount: How much to trail by: a percentage or a dollar value, depending on
            ``trail_type``.
        trail_type: Either 'amount' or 'percentage'.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of stocks, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_trailing_stop(
        symbol,
        quantity,
        "sell",
        trail_amount,
        trail_type=trail_type,
        time_in_force=time_in_force,
        extended_hours=extended_hours,
        jsonify=jsonify,
    )


@login_required
def order_trailing_stop(  # noqa: PLR0913 -- shared body of the two trailing-stop wrappers
    symbol: str,
    quantity: float,
    side: str,
    trail_amount: float,
    *,
    trail_type: str = "percentage",
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a trailing stop order, turned into a market order when the stop price is reached.

    Args:
        symbol: The stock ticker of the stock to trade.
        quantity: The number of stocks to trade.
        side: Either 'buy' or 'sell'.
        trail_amount: How much to trail by: a percentage or a dollar value, depending on
            ``trail_type``.
        trail_type: Either 'amount' or 'percentage'.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the purchase or selling of stocks, such
        as the order id, the state of order (queued, confirmed, filled, failed, canceled, etc.),
        the price, and the quantity. None if the stop price cannot be computed, with the error
        logged.
    """
    try:
        symbol = symbol.upper().strip()
        trail_amount = float(trail_amount)
    except AttributeError as message:
        logger.info("%s", message)
        return None

    latest_price = get_latest_price(symbol, include_extended_hours=extended_hours)[0]
    if latest_price is None:
        # The TypeError that round_price(None) raised; #6 changes how a failed request reports.
        raise TypeError("the quote request returned no price")
    stock_price = round_price(latest_price)

    # find stop price based on whether trailType is "amount" or "percentage" and whether its buy or sell
    percentage = 0
    try:
        if trail_type == "amount":
            margin = trail_amount
        else:
            margin = stock_price * trail_amount * 0.01
            percentage = trail_amount
    except Exception as e:
        logger.error("ERROR: %s", e)
        return None

    stop_price = stock_price + margin if side == "buy" else stock_price - margin
    stop_price = round_price(stop_price)

    payload: JSONObject = {
        "account": load_account_profile(account_number=account_number, info="url"),
        "instrument": get_instruments_by_symbols(symbol, info="url")[0],
        "symbol": symbol,
        "quantity": quantity,
        "ref_id": str(uuid4()),
        "type": "market",
        "stop_price": stop_price,
        "time_in_force": time_in_force,
        "trigger": "stop",
        "side": side,
        "extended_hours": extended_hours,
    }

    if side == "buy":
        # price should be greater than stopPrice, adding a 5% threshold
        payload["price"] = round_price(stop_price * 1.05)

    if trail_type == "amount":
        payload["trailing_peg"] = {
            "type": "price",
            "price": {"amount": trail_amount, "currency_code": "USD"},
        }
    else:
        payload["trailing_peg"] = {"type": "percentage", "percentage": str(percentage)}

    url = orders_url(account_number=account_number)
    return request_post(url, payload, json=True, jsonify_data=jsonify, raise_for_status=True)


@login_required
def order(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    quantity: float,
    side: str,
    *,
    limit_price: float | None = None,
    stop_price: float | None = None,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    extended_hours: bool = False,
    jsonify: bool = True,
    market_hours: str = "regular_hours",
) -> JSONObject | requests.Response | None:
    """A generic order function.

    Args:
        symbol: The stock ticker of the stock to trade.
        quantity: The number of stocks to trade.
        side: Either 'buy' or 'sell'.
        limit_price: If given, the price of a limit order, or with ``stop_price`` the limit
            price of a stop limit order.
        stop_price: If given, the price that triggers a stop order.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day.
        extended_hours: Premium users only. If True, allows trading during extended hours.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.
        market_hours: When the order may trade: 'regular_hours', 'extended_hours' or
            'all_day_hours'.

    Returns:
        Dictionary that contains information regarding the purchase or selling of stocks, such
        as the order id, the state of order (queued, confirmed, filled, failed, canceled, etc.),
        the price, and the quantity.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    order_type = "market"
    trigger = "immediate"

    price_type = "ask_price" if side == "buy" else "bid_price"

    if limit_price and stop_price:
        price = round_price(limit_price)
        stop_price = round_price(stop_price)
        order_type = "limit"
        trigger = "stop"
    elif limit_price:
        price = round_price(limit_price)
        order_type = "limit"
    elif stop_price:
        stop_price = round_price(stop_price)
        price = stop_price if side == "buy" else None
        trigger = "stop"
    else:
        price = round_price(_first_price(get_latest_price(symbol, price_type, extended_hours)))

    payload: JSONObject = {
        "account": load_account_profile(account_number=account_number, info="url"),
        "instrument": get_instruments_by_symbols(symbol, info="url")[0],
        "symbol": symbol,
        "price": price,
        "ask_price": round_price(
            _first_price(get_latest_price(symbol, "ask_price", extended_hours))
        ),
        "bid_ask_timestamp": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S.%f"),
        "bid_price": round_price(
            _first_price(get_latest_price(symbol, "bid_price", extended_hours))
        ),
        "quantity": quantity,
        "ref_id": str(uuid4()),
        "type": order_type,
        "stop_price": stop_price,
        "time_in_force": time_in_force,
        "trigger": trigger,
        "side": side,
        "market_hours": market_hours,  # choices are ['regular_hours', 'all_day_hours', 'extended_hours']
        "extended_hours": extended_hours,
        "order_form_version": 4,
    }
    # adjust market orders
    if order_type == "market" and trigger != "stop":
        del payload["stop_price"]
        # if market_hours == 'regular_hours':
        #     del payload['extended_hours']

    if market_hours == "regular_hours":
        if side == "buy":
            payload["preset_percent_limit"] = "0.05"
            payload["type"] = "limit"
        # regular market sell
        elif order_type == "market" and side == "sell":
            del payload["price"]
    elif market_hours in ("extended_hours", "all_day_hours"):
        payload["type"] = "limit"
        payload["quantity"] = int(payload["quantity"])  # round to integer instead of fractional

    url = orders_url(account_number=account_number)
    return request_post(url, payload, json=True, jsonify_data=jsonify, raise_for_status=True)


@login_required
def order_option_credit_spread(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    price: float,
    symbol: str,
    quantity: int,
    spread: Iterable[Mapping[str, Any]],
    *,
    time_in_force: str = "gtc",
    account_number: str | None = None,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order for an option credit spread.

    Args:
        price: The limit price of the spread.
        symbol: The stock ticker of the stock to trade.
        quantity: The number of options to trade.
        spread: A list of dictionaries, one per leg, each with the keys 'expirationDate' (the
            expiration date of the option, as YYYY-MM-DD), 'strike' (the strike price), 'optionType'
            ('call' or 'put'), 'effect' ('open' or 'close'), 'action' ('buy' or 'sell') and
            'ratio_quantity' (the leg's ratio quantity).
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day. 'ioc' = immediate or cancel. 'opg' = execute at
            opening.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the trading of options, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_option_spread(
        "credit",
        price,
        symbol,
        quantity,
        spread,
        account_number=account_number,
        time_in_force=time_in_force,
        jsonify=jsonify,
    )


@login_required
def order_option_debit_spread(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    price: float,
    symbol: str,
    quantity: int,
    spread: Iterable[Mapping[str, Any]],
    *,
    time_in_force: str = "gtc",
    account_number: str | None = None,
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order for an option debit spread.

    Args:
        price: The limit price of the spread.
        symbol: The stock ticker of the stock to trade.
        quantity: The number of options to trade.
        spread: A list of dictionaries, one per leg, each with the keys 'expirationDate' (the
            expiration date of the option, as YYYY-MM-DD), 'strike' (the strike price), 'optionType'
            ('call' or 'put'), 'effect' ('open' or 'close'), 'action' ('buy' or 'sell') and
            'ratio_quantity' (the leg's ratio quantity).
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day. 'ioc' = immediate or cancel. 'opg' = execute at
            opening.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the trading of options, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_option_spread(
        "debit",
        price,
        symbol,
        quantity,
        spread,
        account_number=account_number,
        time_in_force=time_in_force,
        jsonify=jsonify,
    )


@login_required
def order_option_spread(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    direction: str,
    price: float,
    symbol: str,
    quantity: int,
    spread: Iterable[Mapping[str, Any]],
    *,
    account_number: str | None = None,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order for an option spread. i.e. place a debit / credit spread.

    Args:
        direction: Can be "credit" or "debit".
        price: The limit price of the spread.
        symbol: The stock ticker of the stock to trade.
        quantity: The number of options to trade.
        spread: A list of dictionaries, one per leg, each with the keys 'expirationDate' (the
            expiration date of the option, as YYYY-MM-DD), 'strike' (the strike price), 'optionType'
            ('call' or 'put'), 'effect' ('open' or 'close'), 'action' ('buy' or 'sell') and
            'ratio_quantity' (the leg's ratio quantity).
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day. 'ioc' = immediate or cancel. 'opg' = execute at
            opening.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the trading of options, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None
    legs: list[JSONObject] = []
    for each in spread:
        option_id = id_for_option(
            symbol, each["expirationDate"], each["strike"], each["optionType"]
        )
        legs.append(
            {
                "position_effect": each["effect"],
                "side": each["action"],
                "ratio_quantity": each["ratio_quantity"],
                "option": option_instruments_url(option_id),
            }
        )

    payload = {
        "account": load_account_profile(account_number=account_number, info="url"),
        "direction": direction,
        "time_in_force": time_in_force,
        "legs": legs,
        "type": "limit",
        "trigger": "immediate",
        "price": price,
        "quantity": quantity,
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
        "ref_id": str(uuid4()),
    }

    url = option_orders_url(account_number=account_number)
    return request_post(url, payload, json=True, jsonify_data=jsonify, raise_for_status=True)


@login_required
def order_buy_option_limit(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    position_effect: str,
    credit_or_debit: str,
    price: float,
    symbol: str,
    *,
    quantity: int,
    expiration_date: str,
    strike: float | str,
    option_type: str = "both",
    account_number: str | None = None,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order for an option. i.e. place a long call or a long put.

    Args:
        position_effect: Either 'open' for a buy to open effect or 'close' for a buy to
            close effect.
        credit_or_debit: Either 'debit' or 'credit'.
        price: The limit price to trigger a buy of the option.
        symbol: The stock ticker of the stock to trade.
        quantity: The number of options to buy.
        expiration_date: The expiration date of the option in 'YYYY-MM-DD' format.
        strike: The strike price of the option.
        option_type: This should be 'call' or 'put'.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day. 'ioc' = immediate or cancel. 'opg' = execute at
            opening.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the buying of options, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    option_id = id_for_option(symbol, expiration_date, strike, option_type)

    payload = {
        "account": load_account_profile(account_number=account_number, info="url"),
        "direction": credit_or_debit,
        "time_in_force": time_in_force,
        "legs": [
            {
                "position_effect": position_effect,
                "side": "buy",
                "ratio_quantity": 1,
                "option": option_instruments_url(option_id),
            },
        ],
        "type": "limit",
        "trigger": "immediate",
        "price": price,
        "quantity": quantity,
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
        "ref_id": str(uuid4()),
    }

    url = option_orders_url(account_number=account_number)
    return request_post(url, payload, json=True, jsonify_data=jsonify, raise_for_status=True)


@login_required
def order_buy_option_stop_limit(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    position_effect: str,
    credit_or_debit: str,
    limit_price: float,
    stop_price: float,
    symbol: str,
    *,
    quantity: int,
    expiration_date: str,
    strike: float | str,
    option_type: str = "both",
    account_number: str | None = None,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a stop order to be turned into a limit order once a certain stop price is reached.

    Args:
        position_effect: Either 'open' for a buy to open effect or 'close' for a buy to
            close effect.
        credit_or_debit: Either 'debit' or 'credit'.
        limit_price: The limit price to trigger a buy of the option.
        stop_price: The price to trigger the limit order.
        symbol: The stock ticker of the stock to trade.
        quantity: The number of options to buy.
        expiration_date: The expiration date of the option in 'YYYY-MM-DD' format.
        strike: The strike price of the option.
        option_type: This should be 'call' or 'put'.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day. 'ioc' = immediate or cancel. 'opg' = execute at
            opening.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the buying of options, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    option_id = id_for_option(symbol, expiration_date, strike, option_type)

    payload = {
        "account": load_account_profile(account_number=account_number, info="url"),
        "direction": credit_or_debit,
        "time_in_force": time_in_force,
        "legs": [
            {
                "position_effect": position_effect,
                "side": "buy",
                "ratio_quantity": 1,
                "option": option_instruments_url(option_id),
            },
        ],
        "type": "limit",
        "trigger": "stop",
        "price": limit_price,
        "stop_price": stop_price,
        "quantity": quantity,
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
        "ref_id": str(uuid4()),
    }

    url = option_orders_url(account_number=account_number)
    return request_post(url, payload, json=True, jsonify_data=jsonify, raise_for_status=True)


def order_sell_option_stop_limit(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    position_effect: str,
    credit_or_debit: str,
    limit_price: float,
    stop_price: float,
    symbol: str,
    *,
    quantity: int,
    expiration_date: str,
    strike: float | str,
    option_type: str = "both",
    account_number: str | None = None,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a stop order to be turned into a limit order once a certain stop price is reached.

    Args:
        position_effect: Either 'open' for a sell to open effect or 'close' for a sell to close
            effect.
        credit_or_debit: Either 'debit' or 'credit'.
        limit_price: The limit price to trigger a sell of the option.
        stop_price: The price to trigger the limit order.
        symbol: The stock ticker of the stock to trade.
        quantity: The number of options to sell.
        expiration_date: The expiration date of the option in 'YYYY-MM-DD' format.
        strike: The strike price of the option.
        option_type: This should be 'call' or 'put'.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day. 'ioc' = immediate or cancel. 'opg' = execute at
            opening.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the buying of options, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    option_id = id_for_option(symbol, expiration_date, strike, option_type)

    payload = {
        "account": load_account_profile(account_number=account_number, info="url"),
        "direction": credit_or_debit,
        "time_in_force": time_in_force,
        "legs": [
            {
                "position_effect": position_effect,
                "side": "sell",
                "ratio_quantity": 1,
                "option": option_instruments_url(option_id),
            },
        ],
        "type": "limit",
        "trigger": "stop",
        "price": limit_price,
        "stop_price": stop_price,
        "quantity": quantity,
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
        "ref_id": str(uuid4()),
    }

    url = option_orders_url(account_number=account_number)
    return request_post(url, payload, json=True, jsonify_data=jsonify, raise_for_status=True)


@login_required
def order_sell_option_limit(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    position_effect: str,
    credit_or_debit: str,
    price: float,
    symbol: str,
    *,
    quantity: int,
    expiration_date: str,
    strike: float | str,
    option_type: str = "both",
    account_number: str | None = None,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order for an option. i.e. place a short call or a short put.

    Args:
        position_effect: Either 'open' for a sell to open effect or 'close' for a sell to
            close effect.
        credit_or_debit: Either 'debit' or 'credit'.
        price: The limit price to trigger a sell of the option.
        symbol: The stock ticker of the stock to trade.
        quantity: The number of options to sell.
        expiration_date: The expiration date of the option in 'YYYY-MM-DD' format.
        strike: The strike price of the option.
        option_type: This should be 'call' or 'put'.
        account_number: The Robinhood account number to place the order in. If None, the first
            account listed.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled. 'gfd' = good for the day. 'ioc' = immediate or cancel. 'opg' = execute at
            opening.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of options, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    option_id = id_for_option(symbol, expiration_date, strike, option_type)

    payload = {
        "account": load_account_profile(account_number=account_number, info="url"),
        "direction": credit_or_debit,
        "time_in_force": time_in_force,
        "legs": [
            {
                "position_effect": position_effect,
                "side": "sell",
                "ratio_quantity": 1,
                "option": option_instruments_url(option_id),
            },
        ],
        "type": "limit",
        "trigger": "immediate",
        "price": price,
        "quantity": quantity,
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
        "ref_id": str(uuid4()),
    }

    url = option_orders_url(account_number=account_number)
    return request_post(url, payload, json=True, jsonify_data=jsonify, raise_for_status=True)


@login_required
def order_buy_crypto_by_price(
    symbol: str,
    amount_in_dollars: float,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a market order for a crypto, specified by the amount in dollars.

    Good for share fractions up to 8 decimal places.

    Args:
        symbol: The crypto ticker of the crypto to trade.
        amount_in_dollars: The amount in dollars of the crypto you want to buy.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the buying of crypto, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_crypto(
        symbol,
        "buy",
        amount_in_dollars,
        amount_in="price",
        time_in_force=time_in_force,
        jsonify=jsonify,
    )


@login_required
def order_buy_crypto_by_quantity(
    symbol: str,
    quantity: float,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a market order for a crypto by specifying the decimal amount of shares to buy.

    Good for share fractions up to 8 decimal places.

    Args:
        symbol: The crypto ticker of the crypto to trade.
        quantity: The decimal amount of shares to buy.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the buying of crypto, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_crypto(
        symbol, "buy", quantity, amount_in="quantity", time_in_force=time_in_force, jsonify=jsonify
    )


@login_required
def order_buy_crypto_limit(
    symbol: str,
    quantity: float,
    limit_price: float,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order for a crypto by specifying the decimal amount of shares to buy.

    Good for share fractions up to 8 decimal places.

    Args:
        symbol: The crypto ticker of the crypto to trade.
        quantity: The decimal amount of shares to buy.
        limit_price: The limit price to set for the crypto.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the buying of crypto, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_crypto(
        symbol,
        "buy",
        quantity,
        amount_in="quantity",
        limit_price=limit_price,
        time_in_force=time_in_force,
        jsonify=jsonify,
    )


@login_required
def order_buy_crypto_limit_by_price(
    symbol: str,
    amount_in_dollars: float,
    limit_price: float,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order to buy a crypto, specified by the amount in dollars.

    Good for share fractions up to 8 decimal places.

    Args:
        symbol: The crypto ticker of the crypto to trade.
        amount_in_dollars: The amount in dollars of the crypto you want to buy.
        limit_price: The limit price to set for the crypto.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the buying of crypto, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_crypto(
        symbol,
        "buy",
        amount_in_dollars,
        amount_in="price",
        limit_price=limit_price,
        time_in_force=time_in_force,
        jsonify=jsonify,
    )


@login_required
def order_sell_crypto_by_price(
    symbol: str,
    amount_in_dollars: float,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a market order for a crypto, specified by the amount in dollars.

    Good for share fractions up to 8 decimal places.

    Args:
        symbol: The crypto ticker of the crypto to trade.
        amount_in_dollars: The amount in dollars of the crypto you want to sell.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of crypto, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_crypto(
        symbol,
        "sell",
        amount_in_dollars,
        amount_in="price",
        time_in_force=time_in_force,
        jsonify=jsonify,
    )


@login_required
def order_sell_crypto_by_quantity(
    symbol: str,
    quantity: float,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a market order for a crypto by specifying the decimal amount of shares to sell.

    Good for share fractions up to 8 decimal places.

    Args:
        symbol: The crypto ticker of the crypto to trade.
        quantity: The decimal amount of shares to sell.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of crypto, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_crypto(
        symbol, "sell", quantity, amount_in="quantity", time_in_force=time_in_force, jsonify=jsonify
    )


@login_required
def order_sell_crypto_limit(
    symbol: str,
    quantity: float,
    limit_price: float,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order for a crypto by specifying the decimal amount of shares to sell.

    Good for share fractions up to 8 decimal places.

    Args:
        symbol: The crypto ticker of the crypto to trade.
        quantity: The decimal amount of shares to sell.
        limit_price: The limit price to set for the crypto.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of crypto, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_crypto(
        symbol,
        "sell",
        quantity,
        amount_in="quantity",
        limit_price=limit_price,
        time_in_force=time_in_force,
        jsonify=jsonify,
    )


@login_required
def order_sell_crypto_limit_by_price(
    symbol: str,
    amount_in_dollars: float,
    limit_price: float,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits a limit order to sell a crypto, specified by the amount in dollars.

    Good for share fractions up to 8 decimal places.

    Args:
        symbol: The crypto ticker of the crypto to trade.
        amount_in_dollars: The amount in dollars of the crypto you want to sell.
        limit_price: The limit price to set for the crypto.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the selling of crypto, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    return order_crypto(
        symbol,
        "sell",
        amount_in_dollars,
        amount_in="price",
        limit_price=limit_price,
        time_in_force=time_in_force,
        jsonify=jsonify,
    )


@login_required
def order_crypto(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    side: str,
    quantity_or_price: float,
    *,
    amount_in: str = "quantity",
    limit_price: float | None = None,
    time_in_force: str = "gtc",
    jsonify: bool = True,
) -> JSONObject | requests.Response | None:
    """Submits an order for a crypto, retrying the request up to 3 times if it fails.

    Args:
        symbol: The crypto ticker of the crypto to trade.
        side: Either 'buy' or 'sell'.
        quantity_or_price: The decimal quantity of crypto to trade, or with ``amount_in``
            'price', the amount in dollars.
        amount_in: Either 'quantity' or 'price': whether ``quantity_or_price`` is an amount of
            crypto or an amount in dollars.
        limit_price: If given, the price of a limit order. Otherwise a market order at the
            current quote.
        time_in_force: Changes how long the order will be in effect for. 'gtc' = good until
            cancelled.
        jsonify: If False, return the ``requests.Response``, with its status code and headers,
            instead of the decoded JSON.

    Returns:
        Dictionary that contains information regarding the trading of crypto, such as the order
        id, the state of order (queued, confirmed, filled, failed, canceled, etc.), the price,
        and the quantity.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    crypto_id = get_crypto_id(symbol)
    order_type = "market"

    price_type = "ask_price" if side == "buy" else "bid_price"

    if limit_price:
        price = limit_price
        order_type = "limit"
    else:
        # A failed lookup's None goes into the URL as before; #6 changes how a failed request
        # reports.
        price = round_price(get_crypto_quote_from_id(str(crypto_id), info=price_type))

    quantity = (
        quantity_or_price if amount_in == "quantity" else round_price(quantity_or_price / price)
    )

    payload: JSONObject = {
        "account_id": load_crypto_profile(info="id"),
        "currency_pair_id": crypto_id,
        "price": price,
        "quantity": quantity,
        "ref_id": str(uuid4()),
        "side": side,
        "time_in_force": time_in_force,
        "type": order_type,
    }

    url = order_crypto_url()

    # This is safe because 'ref_id' guards us from duplicate orders
    attempts = 3
    data: JSONObject | requests.Response | None = None
    while attempts > 0:
        data = request_post(url, payload, json=True, jsonify_data=jsonify)
        if data is not None:
            break

        attempts -= 1

    return data

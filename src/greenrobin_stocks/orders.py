"""Contains all functions for placing, finding and cancelling stock orders."""

import logging
from datetime import datetime
from typing import Any, overload
from uuid import uuid4

import requests

from greenrobin_stocks.globals import login_required
from greenrobin_stocks.profiles import load_account_profile
from greenrobin_stocks.request import (
    JSONObject,
    _open_orders,  # pyright: ignore[reportPrivateUsage] -- the stock, option and crypto open-order functions share it until CAP-003 makes the request path private (#60)
    error_argument_not_key_in_dictionary,
    filter_data,
    request_get,
    request_post,
)
from greenrobin_stocks.stocks import get_instruments_by_symbols, get_latest_price

logger = logging.getLogger(__name__)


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


def round_price(price: float | str) -> float:
    """Rounds a price to the decimal places Robinhood accepts.

    Args:
        price: The price to round, as a number or a numeric string.

    Returns:
        The rounded price as a float.
    """
    price = float(price)
    if price <= 1e-2:  # noqa: PLR2004 -- the price bands read as a table beside their decimal places
        return_price = round(price, 6)
    elif price < 1e0:
        return_price = round(price, 4)
    else:
        return_price = round(price, 2)

    return return_price


def cancel_url(url: str) -> str:
    """Returns the URL to cancel a stock order.

    Args:
        url: The order's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/orders/{url}/cancel/"


def orders_url(
    order_id: str | None = None, account_number: str | None = None, start_date: str | None = None
) -> str:
    """Returns the URL of the stock orders, or of one of them.

    Args:
        order_id: The order's ID. If None, the URL that lists the orders.
        account_number: The Robinhood account number to limit the orders to.
        start_date: The earliest update date of the orders to list.

    Returns:
        The URL.
    """
    url = "https://api.robinhood.com/orders/"
    if order_id:
        url += f"{order_id}/"

    query_build: list[str] = []
    if account_number:
        query_build.append(f"account_numbers={account_number}")
    if start_date:
        query_build.append(f"updated_at[gte]={start_date}")

    if query_build:
        for index, value in enumerate(query_build):
            if index == 0:
                url += "?" + value
            else:
                url += "&" + value

    return url

"""Contains crypto data functions, and functions to place, find and cancel crypto orders."""

import logging
from typing import Any, overload
from uuid import uuid4

import requests

from greenrobin_stocks.globals import login_required
from greenrobin_stocks.orders import round_price
from greenrobin_stocks.request import (
    JSONObject,
    _open_orders,  # pyright: ignore[reportPrivateUsage] -- the stock, option and crypto open-order functions share it until CAP-003 makes the request path private (#60)
    filter_data,
    inputs_to_set,
    request_get,
    request_post,
)

logger = logging.getLogger(__name__)


@overload
def load_crypto_profile(info: None = None) -> JSONObject | None: ...
@overload
def load_crypto_profile(info: str) -> Any: ...
@login_required
def load_crypto_profile(info: str | None = None) -> Any:
    """Gets the information associated with the crypto account.

    Args:
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``apex_account_number``, ``created_at``, ``id``,
        ``rhs_account_number``, ``status``, ``status_reason_code``, ``updated_at``, ``user_id``.
    """
    url = crypto_account_url()
    data = request_get(url, "indexzero")
    return filter_data(data, info)


@overload
def get_crypto_positions(info: None = None) -> list[JSONObject]: ...
@overload
def get_crypto_positions(info: str) -> list[Any]: ...
@login_required
def get_crypto_positions(info: str | None = None) -> Any:
    """Returns crypto positions for the account.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each position. If ``info`` is given, a
        list of that key's values instead.

        Dictionary keys: ``account_id``, ``cost_basis``, ``created_at``, ``currency``, ``id``,
        ``quantity``, ``quantity_available``, ``quantity_held_for_buy``,
        ``quantity_held_for_sell``, ``updated_at``.
    """
    url = crypto_holdings_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_crypto_currency_pairs(info: None = None) -> list[JSONObject]: ...
@overload
def get_crypto_currency_pairs(info: str) -> list[Any]: ...
def get_crypto_currency_pairs(info: str | None = None) -> Any:
    """Gets a list of all the crypto currencies that you can trade.

    Args:
        info: Will filter the results to have a list of the values that correspond to key
            that matches info.

    Returns:
        A list of dictionaries of key/value pairs, one per ticker. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``asset_currency``, ``display_only``, ``id``, ``max_order_size``,
        ``min_order_size``, ``min_order_price_increment``, ``min_order_quantity_increment``,
        ``name``, ``quote_currency``, ``symbol``, ``tradability``.
    """
    url = crypto_currency_pairs_url()
    data = request_get(url, "results")
    return filter_data(data, info)


@overload
def get_crypto_info(symbol: str, info: None = None) -> JSONObject | None: ...
@overload
def get_crypto_info(symbol: str, info: str) -> Any: ...
def get_crypto_info(symbol: str, info: str | None = None) -> Any:
    """Gets information about a crypto currency.

    Args:
        symbol: The crypto ticker.
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs, or None if no currency pair has the ticker. If
        ``info`` is given, the value of that key instead.

        Dictionary keys: ``asset_currency``, ``display_only``, ``id``, ``max_order_size``,
        ``min_order_size``, ``min_order_price_increment``, ``min_order_quantity_increment``,
        ``name``, ``quote_currency``, ``symbol``, ``tradability``.
    """
    url = crypto_currency_pairs_url()
    pairs = request_get(url, "results")
    matches: list[JSONObject] = []
    for x in pairs:
        if x is None:
            # The TypeError that indexing None raised; #6 changes how a failed request reports.
            raise TypeError("the currency pairs request returned no data")
        if x["asset_currency"]["code"] == symbol:
            matches.append(x)
    data = matches[0] if len(matches) > 0 else None
    return filter_data(data, info)


SYMBOL_TO_ID_CACHE: dict[str, str] = {}


def get_crypto_id(symbol: str) -> str | None:
    """Gets the Robinhood ID of the given cryptocurrency used to make trades.

    The IDs are cached in memory, to save a network round-trip when possible.

    Args:
        symbol: The crypto ticker.

    Returns:
        The symbol's Robinhood ID.
    """
    if symbol in SYMBOL_TO_ID_CACHE:
        return SYMBOL_TO_ID_CACHE[symbol]

    crypto_id: str | None = get_crypto_info(symbol, "id")
    if crypto_id:
        SYMBOL_TO_ID_CACHE[symbol] = crypto_id
    return crypto_id


@overload
def get_crypto_quote(symbol: str, info: None = None) -> JSONObject | None: ...
@overload
def get_crypto_quote(symbol: str, info: str) -> Any: ...
@login_required
def get_crypto_quote(symbol: str, info: str | None = None) -> Any:
    """Gets information about a crypto including low price, high price, and open price.

    Args:
        symbol: The crypto ticker.
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``ask_price``, ``bid_price``, ``high_price``, ``id``, ``low_price``,
        ``mark_price``, ``open_price``, ``symbol``, ``volume``.
    """
    crypto_id = get_crypto_info(symbol, info="id")
    url = crypto_quote_url(crypto_id)
    data = request_get(url)
    return filter_data(data, info)


@overload
def get_crypto_quote_from_id(crypto_id: str, info: None = None) -> JSONObject | None: ...
@overload
def get_crypto_quote_from_id(crypto_id: str, info: str) -> Any: ...
@login_required
def get_crypto_quote_from_id(crypto_id: str, info: str | None = None) -> Any:
    """Gets information about a crypto from its ID, including low, high and open price.

    Args:
        crypto_id: The ID of a crypto currency pair.
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``ask_price``, ``bid_price``, ``high_price``, ``id``, ``low_price``,
        ``mark_price``, ``open_price``, ``symbol``, ``volume``.
    """
    url = crypto_quote_url(crypto_id)
    data = request_get(url)
    return filter_data(data, info)


@overload
def get_crypto_historicals(
    symbol: str,
    interval: str = "hour",
    span: str = "week",
    bounds: str = "24_7",
    info: None = None,
) -> list[JSONObject] | list[None]: ...
@overload
def get_crypto_historicals(
    symbol: str, interval: str, span: str, bounds: str, info: str
) -> list[Any]: ...
@overload
def get_crypto_historicals(
    symbol: str,
    interval: str = "hour",
    span: str = "week",
    bounds: str = "24_7",
    *,
    info: str,
) -> list[Any]: ...
@login_required
def get_crypto_historicals(
    symbol: str,
    interval: str = "hour",
    span: str = "week",
    bounds: str = "24_7",
    info: str | None = None,
) -> Any:
    """Gets historical information about a crypto, including open, close, high and low price.

    Args:
        symbol: The crypto ticker.
        interval: The time between data points. Can be '15second', '5minute', '10minute',
            'hour', 'day', or 'week'. Default is 'hour'.
        span: The entire time frame to collect data points. Can be 'hour', 'day', 'week',
            'month', '3month', 'year', or '5year'. Default is 'week'.
        bounds: The times of day to collect data points. 'regular' is 6 hours a day,
            'trading' is 9 hours a day, 'extended' is 16 hours a day, '24_7' is 24 hours a day.
            'extended' and 'trading' need a span of 'day'. Default is '24_7'.
        info: Will filter the results to have a list of the values that correspond to key
            that matches info.

    Returns:
        A list of dictionaries of key/value pairs, one per data point. If ``info`` is given, a
        list of that key's values instead. [None] if an argument is invalid, with the error
        logged.

        Dictionary keys: ``begins_at``, ``open_price``, ``close_price``, ``high_price``,
        ``low_price``, ``volume``, ``session``, ``interpolated``, ``symbol``.
    """
    interval_check = ["15second", "5minute", "10minute", "hour", "day", "week"]
    span_check = ["hour", "day", "week", "month", "3month", "year", "5year"]
    bounds_check = ["24_7", "extended", "regular", "trading"]

    if interval not in interval_check:
        logger.error(
            'ERROR: Interval must be "15second","5minute","10minute","hour","day",or "week"'
        )
        return [None]
    if span not in span_check:
        logger.error('ERROR: Span must be "hour","day","week","month","3month","year",or "5year"')
        return [None]
    if bounds not in bounds_check:
        logger.error('ERROR: Bounds must be "24_7","extended","regular",or "trading"')
        return [None]
    if bounds in ("extended", "trading") and span != "day":
        logger.error('ERROR: extended and trading bounds can only be used with a span of "day"')
        return [None]

    symbols = inputs_to_set(symbol)
    crypto_id = get_crypto_info(symbols[0], info="id")
    url = crypto_historical_url(crypto_id)
    payload = {"interval": interval, "span": span, "bounds": bounds}
    data = request_get(url, "regular", payload)
    if data is None:
        # The TypeError that indexing None raised; #6 changes how a failed request reports.
        raise TypeError("the crypto historicals request returned no data")

    hist_data: list[JSONObject] = []
    crypto_symbol = data["symbol"]
    for subitem in data["data_points"]:
        subitem["symbol"] = crypto_symbol
        hist_data.append(subitem)

    return filter_data(hist_data, info)


@overload
def get_currency_pairs(info: None = None) -> list[JSONObject]: ...
@overload
def get_currency_pairs(info: str) -> list[Any]: ...
def get_currency_pairs(info: str | None = None) -> Any:
    """Returns currency pairs.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each currency pair. If ``info`` is given,
        a list of that key's values instead.

        Dictionary keys: ``asset_currency``, ``display_only``, ``id``, ``max_order_size``,
        ``min_order_size``, ``min_order_price_increment``, ``min_order_quantity_increment``,
        ``name``, ``quote_currency``, ``symbol``, ``tradability``.
    """
    url = currency_url()
    data = request_get(url, "results")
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


def currency_url() -> str:
    """Returns the URL of the crypto currency pairs."""
    return "https://nummus.robinhood.com/currency_pairs/"


def order_crypto_url() -> str:
    """Returns the URL to place crypto orders."""
    return "https://nummus.robinhood.com/orders/"


def crypto_account_url() -> str:
    """Returns the URL of the crypto accounts."""
    return "https://nummus.robinhood.com/accounts/"


def crypto_currency_pairs_url() -> str:
    """Returns the URL of the crypto currency pairs."""
    return "https://nummus.robinhood.com/currency_pairs/"


def crypto_quote_url(crypto_id: str) -> str:
    """Returns the URL of a crypto's quote.

    Args:
        crypto_id: The crypto currency pair's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/forex/quotes/{crypto_id}/"


def crypto_holdings_url() -> str:
    """Returns the URL of the crypto holdings."""
    return "https://nummus.robinhood.com/holdings/"


def crypto_historical_url(crypto_id: str) -> str:
    """Returns the URL of a crypto's historical data.

    Args:
        crypto_id: The crypto currency pair's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/forex/historicals/{crypto_id}/"


def crypto_orders_url(order_id: str | None = None) -> str:
    """Returns the URL of the crypto orders, or of one of them.

    Args:
        order_id: The order's ID. If None, the URL that lists the orders.

    Returns:
        The URL.
    """
    if order_id:
        return f"https://nummus.robinhood.com/orders/{order_id}/"
    return "https://nummus.robinhood.com/orders/"


def crypto_cancel_url(order_id: str) -> str:
    """Returns the URL to cancel a crypto order.

    Args:
        order_id: The order's ID.

    Returns:
        The URL.
    """
    return f"https://nummus.robinhood.com/orders/{order_id}/cancel/"

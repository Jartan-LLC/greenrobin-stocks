"""Contains all functions for placing, finding and cancelling option orders."""

import logging
from collections.abc import Iterable, Mapping
from typing import Any, overload
from uuid import uuid4

import requests

from greenrobin_stocks.globals import login_required
from greenrobin_stocks.options import id_for_option
from greenrobin_stocks.profiles import load_account_profile
from greenrobin_stocks.request import (
    JSONObject,
    _open_orders,  # pyright: ignore[reportPrivateUsage] -- the stock, option and crypto open-order functions share it until CAP-003 makes the request path private (#60)
    filter_data,
    option_instruments_url,
    option_orders_url,
    request_get,
    request_post,
)

logger = logging.getLogger(__name__)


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


def option_cancel_url(order_id: str) -> str:
    """Returns the URL to cancel an option order.

    Args:
        order_id: The order's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/options/orders/{order_id}/cancel/"

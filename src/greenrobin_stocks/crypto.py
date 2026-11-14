"""Contains functions to get information about crypto-currencies."""

import logging

from greenrobin_stocks.helper import (
    filter_data,
    inputs_to_set,
    login_required,
    request_get,
)
from greenrobin_stocks.urls import (
    crypto_account_url,
    crypto_currency_pairs_url,
    crypto_historical_url,
    crypto_holdings_url,
    crypto_quote_url,
)

logger = logging.getLogger(__name__)


@login_required
def load_crypto_profile(info=None):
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


@login_required
def get_crypto_positions(info=None):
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


def get_crypto_currency_pairs(info=None):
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


def get_crypto_info(symbol, info=None):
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
    data = request_get(url, "results")
    data = [x for x in data if x["asset_currency"]["code"] == symbol]
    data = data[0] if len(data) > 0 else None
    return filter_data(data, info)


SYMBOL_TO_ID_CACHE = {}


def get_crypto_id(symbol):
    """Gets the Robinhood ID of the given cryptocurrency used to make trades.

    The IDs are cached in memory, to save a network round-trip when possible.

    Args:
        symbol: The crypto ticker.

    Returns:
        The symbol's Robinhood ID.
    """
    if symbol in SYMBOL_TO_ID_CACHE:
        return SYMBOL_TO_ID_CACHE[symbol]

    crypto_id = get_crypto_info(symbol, "id")
    if crypto_id:
        SYMBOL_TO_ID_CACHE[symbol] = crypto_id
    return crypto_id


@login_required
def get_crypto_quote(symbol, info=None):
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


@login_required
def get_crypto_quote_from_id(crypto_id, info=None):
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


@login_required
def get_crypto_historicals(symbol, interval="hour", span="week", bounds="24_7", info=None):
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

    symbol = inputs_to_set(symbol)
    crypto_id = get_crypto_info(symbol[0], info="id")
    url = crypto_historical_url(crypto_id)
    payload = {"interval": interval, "span": span, "bounds": bounds}
    data = request_get(url, "regular", payload)

    hist_data = []
    crypto_symbol = data["symbol"]
    for subitem in data["data_points"]:
        subitem["symbol"] = crypto_symbol
        hist_data.append(subitem)

    return filter_data(hist_data, info)

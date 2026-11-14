"""Contains functions for getting market level data."""

import logging

from greenrobin_stocks.helper import filter_data, request_get
from greenrobin_stocks.stocks import get_quotes, get_symbol_by_url
from greenrobin_stocks.urls import (
    currency_url,
    get_100_most_popular_url,
    market_category_url,
    market_hours_url,
    markets_url,
    movers_sp500_url,
    movers_top_url,
)

logger = logging.getLogger(__name__)


def get_top_movers_sp500(direction, info=None):
    """Returns a list of the top S&P500 movers up or down for the day.

    Args:
        direction: The direction of movement, either 'up' or 'down'.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each mover. If ``info`` is given, a list
        of that key's values instead. [None] if ``direction`` is neither 'up' nor 'down',
        with the error logged.

        Dictionary keys: ``instrument_url``, ``symbol``, ``updated_at``, ``price_movement``,
        ``description``.
    """
    try:
        direction = direction.lower().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    if direction not in ("up", "down"):
        logger.error('Error: direction must be "up" or "down"')
        return [None]

    url = movers_sp500_url()
    payload = {"direction": direction}
    data = request_get(url, "pagination", payload)

    return filter_data(data, info)


def get_top_100(info=None):
    """Returns the quotes of the 100 most popular stocks on Robinhood.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each stock. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``ask_price``, ``ask_size``, ``bid_price``, ``bid_size``,
        ``last_trade_price``, ``last_extended_hours_trade_price``, ``previous_close``,
        ``adjusted_previous_close``, ``previous_close_date``, ``symbol``, ``trading_halted``,
        ``has_traded``, ``last_trade_price_source``, ``updated_at``, ``instrument``.
    """
    url = get_100_most_popular_url()
    data = request_get(url, "regular")
    data = filter_data(data, "instruments")

    symbols = [get_symbol_by_url(x) for x in data]
    data = get_quotes(symbols)

    return filter_data(data, info)


def get_top_movers(info=None):
    """Returns the quotes of the top 20 movers on Robinhood.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each mover. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``ask_price``, ``ask_size``, ``bid_price``, ``bid_size``,
        ``last_trade_price``, ``last_extended_hours_trade_price``, ``previous_close``,
        ``adjusted_previous_close``, ``previous_close_date``, ``symbol``, ``trading_halted``,
        ``has_traded``, ``last_trade_price_source``, ``updated_at``, ``instrument``.
    """
    url = movers_top_url()
    data = request_get(url, "regular")
    data = filter_data(data, "instruments")

    symbols = [get_symbol_by_url(x) for x in data]
    data = get_quotes(symbols)

    return filter_data(data, info)


def get_all_stocks_from_market_tag(tag, info=None):
    """Returns all the stock quote information that matches a tag category.

    Args:
        tag: The category to filter for. Examples include 'biopharmaceutical',
            'upcoming-earnings', 'most-popular-under-25', and 'technology'.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each stock. If ``info`` is given, a list
        of that key's values instead. [None] if ``tag`` is not a valid tag, with the error
        logged.

        Dictionary keys: ``ask_price``, ``ask_size``, ``bid_price``, ``bid_size``,
        ``last_trade_price``, ``last_extended_hours_trade_price``, ``previous_close``,
        ``adjusted_previous_close``, ``previous_close_date``, ``symbol``, ``trading_halted``,
        ``has_traded``, ``last_trade_price_source``, ``updated_at``, ``instrument``.
    """
    url = market_category_url(tag)
    data = request_get(url, "regular")
    data = filter_data(data, "instruments")

    if not data:
        logger.error('ERROR: "%s" is not a valid tag', tag)
        return [None]

    symbols = [get_symbol_by_url(x) for x in data]
    data = get_quotes(symbols)

    return filter_data(data, info)


def get_markets(info=None):
    """Returns a list of available markets.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each market. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``url``, ``todays_hours``, ``mic``, ``operating_mic``, ``acronym``,
        ``name``, ``city``, ``country``, ``timezone``, ``website``.
    """
    url = markets_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


def get_market_today_hours(market, info=None):
    """Returns the opening and closing hours of a specific market for today.

    The result also says whether the market is open on that date.

    Args:
        market: The 'mic' value for the market. Can be found using get_markets().
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs for the specific market. If ``info`` is given, the value
        of that key instead.

        Dictionary keys: ``date``, ``is_open``, ``opens_at``, ``closes_at``,
        ``extended_opens_at``, ``extended_closes_at``, ``previous_open_hours``,
        ``next_open_hours``.

    Raises:
        Exception: If ``market`` is not the 'mic' of any market.
    """
    markets = get_markets()
    result = next((x for x in markets if x["mic"] == market), None)
    if not result:
        raise Exception(
            "Not a valid market name. Check get_markets() for a list of market information."
        )

    url = result["todays_hours"]
    data = request_get(url, "regular")
    return filter_data(data, info)


def get_market_next_open_hours(market, info=None):
    """Returns the opening and closing hours for the next open trading day after today.

    The result also says whether the market is open on that date.

    Args:
        market: The 'mic' value for the market. Can be found using get_markets().
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs for the specific market. If ``info`` is given, the value
        of that key instead.

        Dictionary keys: ``date``, ``is_open``, ``opens_at``, ``closes_at``,
        ``extended_opens_at``, ``extended_closes_at``, ``previous_open_hours``,
        ``next_open_hours``.

    Raises:
        Exception: If ``market`` is not the 'mic' of any market.
    """
    url = get_market_today_hours(market, info="next_open_hours")
    data = request_get(url, "regular")
    return filter_data(data, info)


def get_market_next_open_hours_after_date(market, date, info=None):
    """Returns the opening and closing hours for the next open trading day after a date.

    The result also says whether the market is open on that date.

    Args:
        market: The 'mic' value for the market. Can be found using get_markets().
        date: The date to find the next trading day after, as YYYY-MM-DD.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs for the specific market. If ``info`` is given, the value
        of that key instead.

        Dictionary keys: ``date``, ``is_open``, ``opens_at``, ``closes_at``,
        ``extended_opens_at``, ``extended_closes_at``, ``previous_open_hours``,
        ``next_open_hours``.
    """
    url = get_market_hours(market, date, info="next_open_hours")
    data = request_get(url, "regular")
    return filter_data(data, info)


def get_market_hours(market, date, info=None):
    """Returns the opening and closing hours of a specific market on a specific date.

    The result also says whether the market is open on that date. The date can be in the past
    or the future.

    Args:
        market: The 'mic' value for the market. Can be found using get_markets().
        date: The date to get information for, as YYYY-MM-DD.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs for the specific market. If ``info`` is given, the value
        of that key instead.

        Dictionary keys: ``date``, ``is_open``, ``opens_at``, ``closes_at``,
        ``extended_opens_at``, ``extended_closes_at``, ``previous_open_hours``,
        ``next_open_hours``.
    """
    url = market_hours_url(market, date)
    data = request_get(url, "regular")
    return filter_data(data, info)


def get_currency_pairs(info=None):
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

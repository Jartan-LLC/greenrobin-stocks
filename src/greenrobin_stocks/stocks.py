"""Contains information in regards to stocks."""

import logging
from collections.abc import Iterable
from functools import lru_cache as cache
from typing import Any, overload

from greenrobin_stocks.request import (
    JSONObject,
    convert_none_to_string,
    error_ticker_does_not_exist,
    filter_data,
    inputs_to_set,
    request_get,
)

logger = logging.getLogger(__name__)


@overload
def get_quotes(
    input_symbols: str | Iterable[str], info: None = None
) -> list[JSONObject] | list[None]: ...
@overload
def get_quotes(input_symbols: str | Iterable[str], info: str) -> list[Any]: ...
def get_quotes(input_symbols: str | Iterable[str], info: str | None = None) -> Any:
    """Takes any number of stock tickers and returns information pertaining to its price.

    Args:
        input_symbols: May be a single stock ticker or a list of stock tickers.
        info: Will filter the results to have a list of the values that correspond to key
            that matches info.

    Returns:
        A list of dictionaries of key/value pairs, one per ticker. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``ask_price``, ``ask_size``, ``bid_price``, ``bid_size``,
        ``last_trade_price``, ``last_extended_hours_trade_price``, ``previous_close``,
        ``adjusted_previous_close``, ``previous_close_date``, ``symbol``, ``trading_halted``,
        ``has_traded``, ``last_trade_price_source``, ``updated_at``, ``instrument``.
    """
    symbols = inputs_to_set(input_symbols)
    url = quotes_url()
    payload = {"symbols": ",".join(symbols)}
    data = request_get(url, "results", payload)

    if data is None or data == [None]:  # pyright: ignore[reportUnnecessaryComparison] -- a "results" of null comes back as None
        return data

    for count, item in enumerate(data):
        if item is None:
            logger.warning("%s", error_ticker_does_not_exist(symbols[count]))

    data = [item for item in data if item is not None]

    return filter_data(data, info)


@overload
def get_fundamentals(
    input_symbols: str | Iterable[str], info: None = None
) -> list[JSONObject] | list[None]: ...
@overload
def get_fundamentals(input_symbols: str | Iterable[str], info: str) -> list[Any]: ...
def get_fundamentals(input_symbols: str | Iterable[str], info: str | None = None) -> Any:
    """Takes any number of stock tickers and returns fundamental information about each stock.

    This includes the sector, a description of the company, the dividend yield, and the
    market cap.

    Args:
        input_symbols: May be a single stock ticker or a list of stock tickers.
        info: Will filter the results to have a list of the values that correspond to key
            that matches info.

    Returns:
        A list of dictionaries of key/value pairs, one per ticker. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``open``, ``high``, ``low``, ``volume``, ``average_volume_2_weeks``,
        ``average_volume``, ``high_52_weeks``, ``dividend_yield``, ``float``, ``low_52_weeks``,
        ``market_cap``, ``pb_ratio``, ``pe_ratio``, ``shares_outstanding``, ``description``,
        ``instrument``, ``ceo``, ``headquarters_city``, ``headquarters_state``, ``sector``,
        ``industry``, ``num_employees``, ``year_founded``, ``symbol``.
    """
    symbols = inputs_to_set(input_symbols)
    url = fundamentals_url()
    payload = {"symbols": ",".join(symbols)}
    data = request_get(url, "results", payload)

    if data is None or data == [None]:  # pyright: ignore[reportUnnecessaryComparison] -- a "results" of null comes back as None
        return data

    for count, item in enumerate(data):
        if item is None:
            logger.warning("%s", error_ticker_does_not_exist(symbols[count]))
        else:
            item["symbol"] = symbols[count]

    data = [item for item in data if item is not None]

    return filter_data(data, info)


@overload
def get_instruments_by_symbols(
    input_symbols: str | Iterable[str], info: None = None
) -> list[JSONObject]: ...
@overload
def get_instruments_by_symbols(input_symbols: str | Iterable[str], info: str) -> list[Any]: ...
def get_instruments_by_symbols(input_symbols: str | Iterable[str], info: str | None = None) -> Any:
    """Takes any number of stock tickers and returns the information the market holds on each.

    This includes the ticker name, the Bloomberg ID, and the listing date.

    Args:
        input_symbols: May be a single stock ticker or a list of stock tickers.
        info: Will filter the results to have a list of the values that correspond to key
            that matches info.

    Returns:
        A list of dictionaries of key/value pairs, one per ticker. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``id``, ``url``, ``quote``, ``fundamentals``, ``splits``, ``state``,
        ``market``, ``simple_name``, ``name``, ``tradeable``, ``tradability``, ``symbol``,
        ``bloomberg_unique``, ``margin_initial_ratio``, ``maintenance_ratio``, ``country``,
        ``day_trade_ratio``, ``list_date``, ``min_tick_size``, ``type``, ``tradable_chain_id``,
        ``rhs_tradability``, ``fractional_tradability``, ``default_collar_fraction``.
    """
    symbols = inputs_to_set(input_symbols)
    url = instruments_url()
    data: list[JSONObject] = []
    for item in symbols:
        payload = {"symbol": item}
        item_data = request_get(url, "indexzero", payload)

        if item_data:
            data.append(item_data)
        else:
            logger.warning("%s", error_ticker_does_not_exist(item))

    return filter_data(data, info)


@overload
def get_instrument_by_url(url: str, info: None = None) -> JSONObject | None: ...
@overload
def get_instrument_by_url(url: str, info: str) -> Any: ...
def get_instrument_by_url(url: str, info: str | None = None) -> Any:
    """Returns the instrument data of a stock from its instrument URL.

    Args:
        url: The instrument URL of the stock, ``https://api.robinhood.com/instruments/<id>/``
            where <id> is the ID of the stock. It can be found in several places, including the
            dictionaries get_instruments_by_symbols() returns.
        info: The name of the key whose value is to be returned from the function.

    Returns:
        A dictionary of key/value pairs for the stock. If ``info`` is given, the value of that
        key instead.

        Dictionary keys: ``id``, ``url``, ``quote``, ``fundamentals``, ``splits``, ``state``,
        ``market``, ``simple_name``, ``name``, ``tradeable``, ``tradability``, ``symbol``,
        ``bloomberg_unique``, ``margin_initial_ratio``, ``maintenance_ratio``, ``country``,
        ``day_trade_ratio``, ``list_date``, ``min_tick_size``, ``type``, ``tradable_chain_id``,
        ``rhs_tradability``, ``fractional_tradability``, ``default_collar_fraction``.
    """
    data = request_get(url, "regular")

    return filter_data(data, info)


def get_latest_price(
    input_symbols: str | Iterable[str],
    price_type: str | None = None,
    include_extended_hours: bool = True,
) -> list[str | None]:
    """Takes any number of stock tickers and returns the latest price of each one as a string.

    Args:
        input_symbols: May be a single stock ticker or a list of stock tickers.
        price_type: Can either be 'ask_price' or 'bid_price'. If this parameter is set, then
            include_extended_hours is ignored.
        include_extended_hours: If True, the extended hours price when there is one. If
            False, the regular hours price, even after hours.

    Returns:
        A list of prices as strings, one per ticker.
    """
    symbols = inputs_to_set(input_symbols)
    quote = get_quotes(symbols)

    prices: list[str | None] = []
    for item in quote:
        if item:
            if price_type == "ask_price":
                prices.append(item["ask_price"])
            elif price_type == "bid_price":
                prices.append(item["bid_price"])
            else:
                if price_type:
                    logger.warning(
                        'WARNING: price_type should be "ask_price" or "bid_price". You entered "%s"',
                        price_type,
                    )
                if item["last_extended_hours_trade_price"] is None or not include_extended_hours:
                    prices.append(item["last_trade_price"])
                else:
                    prices.append(item["last_extended_hours_trade_price"])
        else:
            prices.append(None)
    return prices


@cache
@convert_none_to_string
def get_name_by_symbol(symbol: str) -> str | None:
    """Returns the name of a stock from the stock ticker.

    The names are cached in memory.

    Args:
        symbol: The ticker of the stock as a string.

    Returns:
        The simple name of the stock. If the simple name does not exist then returns the full
        name. An empty string if the stock is not found.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    url = instruments_url()
    payload = {"symbol": symbol}
    data = request_get(url, "indexzero", payload)
    if not data:
        return None
    # If stock doesn't have a simple name attribute then get the full name.
    name = filter_data(data, info="simple_name")
    if not name or name == "":
        name = filter_data(data, info="name")
    return name


@cache
@convert_none_to_string
def get_name_by_url(url: str) -> str | None:
    """Returns the name of a stock from its instrument URL.

    The names are cached in memory.

    Args:
        url: The instrument URL of the stock, ``https://api.robinhood.com/instruments/<id>/``
            where <id> is the ID of the stock.

    Returns:
        The simple name of the stock. If the simple name does not exist then returns the full
        name. An empty string if the stock is not found.
    """
    data = request_get(url)
    if not data:
        return None
    # If stock doesn't have a simple name attribute then get the full name.
    name = filter_data(data, info="simple_name")
    if not name or name == "":
        name = filter_data(data, info="name")
    return name


@cache
@convert_none_to_string
def get_symbol_by_url(url: str) -> str | None:
    """Returns the symbol of a stock from its instrument URL.

    The symbols are cached in memory.

    Args:
        url: The instrument URL of the stock, ``https://api.robinhood.com/instruments/<id>/``
            where <id> is the ID of the stock.

    Returns:
        The ticker symbol of the stock, or an empty string if the stock is not found.
    """
    data = request_get(url)
    return filter_data(data, info="symbol")


# pyright keeps these overloads through the decorator, so they give its result: "" for no data.
@overload
def get_ratings(symbol: str, info: None = None) -> JSONObject | str: ...
@overload
def get_ratings(symbol: str, info: str) -> Any: ...
@convert_none_to_string
def get_ratings(symbol: str, info: str | None = None) -> Any:
    """Returns the ratings for a stock, including the number of buy, hold, and sell ratings.

    Args:
        symbol: The stock ticker.
        info: The name of the key whose value is to be returned from the function: 'summary',
            'ratings', 'instrument_id' or 'ratings_published_at'.

    Returns:
        A dictionary of key/value pairs, with each rating's text encoded as UTF-8 bytes. If
        ``info`` is given, the value of that key instead, unless the stock has no ratings, when
        the whole dictionary is returned. An empty string if no ratings data is found.

        Dictionary keys: ``summary`` (a dictionary), ``ratings`` (a list of dictionaries),
        ``instrument_id`` (a string), ``ratings_published_at`` (a string).
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    url = ratings_url(symbol)
    data = request_get(url)
    if not data:
        return data

    if len(data["ratings"]) == 0:
        return data
    for item in data["ratings"]:
        old_text = item["text"]
        item["text"] = old_text.encode("UTF-8")

    return filter_data(data, info)


@overload
def get_events(symbol: str, info: None = None) -> list[JSONObject] | None: ...
@overload
def get_events(symbol: str, info: str) -> list[Any] | None: ...
def get_events(symbol: str, info: str | None = None) -> Any:
    """Returns the events related to a stock that the user owns.

    For example, if you owned options for USO and that stock underwent a stock split resulting
    in you owning shares of newly created USO1, then that event will be returned when calling
    get_events('uso1').

    Args:
        symbol: The stock ticker.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs, one per event. If ``info`` is given, a list
        of that key's values instead.

        Dictionary keys: ``account``, ``cash_component``, ``chain_id``, ``created_at``,
        ``direction``, ``equity_components``, ``event_date``, ``id``, ``option``, ``position``,
        ``quantity``, ``state``, ``total_cash_amount``, ``type``, ``underlying_price``,
        ``updated_at``.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    payload = {"equity_instrument_id": id_for_stock(symbol)}
    url = events_url()
    data = request_get(url, "results", payload)

    return filter_data(data, info)


@overload
def get_earnings(symbol: str, info: None = None) -> list[JSONObject] | None: ...
@overload
def get_earnings(symbol: str, info: str) -> list[Any] | None: ...
def get_earnings(symbol: str, info: str | None = None) -> Any:
    """Returns the earnings for the different financial quarters.

    Args:
        symbol: The stock ticker.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries. If ``info`` is given, a list of that key's values instead.

        Dictionary keys: ``symbol``, ``instrument``, ``year``, ``quarter``, ``eps``, ``report``,
        ``call``.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    url = earnings_url()
    payload = {"symbol": symbol}
    data = request_get(url, "results", payload)

    return filter_data(data, info)


@overload
def get_news(symbol: str, info: None = None) -> list[JSONObject] | None: ...
@overload
def get_news(symbol: str, info: str) -> list[Any] | None: ...
def get_news(symbol: str, info: str | None = None) -> Any:
    """Returns news stories for a stock.

    Args:
        symbol: The stock ticker.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries. If ``info`` is given, a list of that key's values instead.

        Dictionary keys: ``api_source``, ``author``, ``num_clicks``, ``preview_image_url``,
        ``published_at``, ``relay_url``, ``source``, ``summary``, ``title``, ``updated_at``,
        ``url``, ``uuid``, ``related_instruments``, ``preview_text``, ``currency_id``.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    url = news_url(symbol)
    data = request_get(url, "results")

    return filter_data(data, info)


@overload
def get_splits(symbol: str, info: None = None) -> list[JSONObject] | None: ...
@overload
def get_splits(symbol: str, info: str) -> list[Any] | None: ...
def get_splits(symbol: str, info: str | None = None) -> Any:
    """Returns the date, divisor, and multiplier for when a stock split occurred.

    Args:
        symbol: The stock ticker.
        info: Will filter the results to get a specific value. Possible options are url,
            instrument, execution_date, divisor, and multiplier.

    Returns:
        A list of dictionaries. If ``info`` is given, a list of that key's values instead.

        Dictionary keys: ``url``, ``instrument``, ``execution_date``, ``multiplier``,
        ``divisor``.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    url = splits_url(symbol)
    data = request_get(url, "results")
    return filter_data(data, info)


def find_instrument_data(query: str) -> list[JSONObject] | list[None]:
    """Will search for stocks that contain the query keyword and return the instrument data.

    Args:
        query: The keyword to search for.

    Returns:
        A list of dictionaries that contain the instrument data for each stock that matches the
        query, or [None] if none does.

        Dictionary keys: ``id``, ``url``, ``quote``, ``fundamentals``, ``splits``, ``state``,
        ``market``, ``simple_name``, ``name``, ``tradeable``, ``tradability``, ``symbol``,
        ``bloomberg_unique``, ``margin_initial_ratio``, ``maintenance_ratio``, ``country``,
        ``day_trade_ratio``, ``list_date``, ``min_tick_size``, ``type``, ``tradable_chain_id``,
        ``rhs_tradability``, ``fractional_tradability``, ``default_collar_fraction``.
    """
    url = instruments_url()
    payload = {"query": query}

    data = request_get(url, "pagination", payload)

    if len(data) == 0:
        logger.info("No results found for that keyword")
        return [None]
    logger.info("Found %s results", len(data))
    return data


@overload
def get_stock_historicals(
    input_symbols: str | Iterable[str],
    interval: str = "hour",
    span: str = "week",
    bounds: str = "regular",
    info: None = None,
) -> list[JSONObject] | list[None]: ...
@overload
def get_stock_historicals(
    input_symbols: str | Iterable[str], interval: str, span: str, bounds: str, info: str
) -> list[Any]: ...
@overload
def get_stock_historicals(
    input_symbols: str | Iterable[str],
    interval: str = "hour",
    span: str = "week",
    bounds: str = "regular",
    *,
    info: str,
) -> list[Any]: ...
def get_stock_historicals(
    input_symbols: str | Iterable[str],
    interval: str = "hour",
    span: str = "week",
    bounds: str = "regular",
    info: str | None = None,
) -> Any:
    """Returns the historical data for one or more stocks.

    Args:
        input_symbols: May be a single stock ticker or a list of stock tickers.
        interval: Interval to retrieve data for. Values are '5minute', '10minute', 'hour',
            'day', 'week'. Default is 'hour'.
        span: Sets the range of the data to be either 'day', 'week', 'month', '3month',
            'year', or '5year'. Default is 'week'.
        bounds: Represents if graph will include extended trading hours or just regular
            trading hours. Values are 'extended', 'trading', or 'regular'. 'extended' and
            'trading' need a span of 'day'. Default is 'regular'.
        info: Will filter the results to have a list of the values that correspond to key
            that matches info.

    Returns:
        A list of dictionaries where each dictionary is for a different time. If multiple stocks
        are provided the historical data is listed one after another. If ``info`` is given, a
        list of that key's values instead. [None] if an argument is invalid, with the error
        logged.

        Dictionary keys: ``begins_at``, ``open_price``, ``close_price``, ``high_price``,
        ``low_price``, ``volume``, ``session``, ``interpolated``, ``symbol``.
    """
    interval_check = ["5minute", "10minute", "hour", "day", "week"]
    span_check = ["day", "week", "month", "3month", "year", "5year"]
    bounds_check = ["extended", "regular", "trading"]

    if interval not in interval_check:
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

    symbols = inputs_to_set(input_symbols)
    url = historicals_url()
    payload = {"symbols": ",".join(symbols), "interval": interval, "span": span, "bounds": bounds}

    data = request_get(url, "results", payload)
    if data is None or data == [None]:  # pyright: ignore[reportUnnecessaryComparison] -- a "results" of null comes back as None
        return data

    hist_data: list[JSONObject] = []
    for count, item in enumerate(data):
        if item is None:
            # The TypeError that indexing None raised; #6 changes how a failed request reports.
            raise TypeError("the historicals reply has no data for a ticker")
        if len(item["historicals"]) == 0:
            logger.warning("%s", error_ticker_does_not_exist(symbols[count]))
            continue
        stock_symbol = item["symbol"]
        for subitem in item["historicals"]:
            subitem["symbol"] = stock_symbol
            hist_data.append(subitem)

    return filter_data(hist_data, info)


@overload
def get_stock_quote_by_id(stock_id: str, info: None = None) -> JSONObject | None: ...
@overload
def get_stock_quote_by_id(stock_id: str, info: str) -> Any: ...
def get_stock_quote_by_id(stock_id: str, info: str | None = None) -> Any:
    """Returns basic stock quote information from the stock's instrument ID.

    Args:
        stock_id: The Robinhood instrument ID of the stock.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``ask_price``, ``ask_size``, ``bid_price``, ``bid_size``,
        ``last_trade_price``, ``last_extended_hours_trade_price``, ``previous_close``,
        ``adjusted_previous_close``, ``previous_close_date``, ``symbol``, ``trading_halted``,
        ``has_traded``, ``last_trade_price_source``, ``updated_at``, ``instrument``.
    """
    url = marketdata_quotes_url(stock_id)
    data = request_get(url)

    return filter_data(data, info)


@overload
def get_stock_quote_by_symbol(symbol: str, info: None = None) -> JSONObject | None: ...
@overload
def get_stock_quote_by_symbol(symbol: str, info: str) -> Any: ...
def get_stock_quote_by_symbol(symbol: str, info: str | None = None) -> Any:
    """Returns basic stock quote information from the stock ticker.

    Args:
        symbol: The stock ticker.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs. If ``info`` is given, the value of that key instead.

        Dictionary keys: ``ask_price``, ``ask_size``, ``bid_price``, ``bid_size``,
        ``last_trade_price``, ``last_extended_hours_trade_price``, ``previous_close``,
        ``adjusted_previous_close``, ``previous_close_date``, ``symbol``, ``trading_halted``,
        ``has_traded``, ``last_trade_price_source``, ``updated_at``, ``instrument``.
    """
    # A failed lookup's None goes into the URL as before; #6 changes how a failed request reports.
    return get_stock_quote_by_id(str(id_for_stock(symbol)), info)


@overload
def get_pricebook_by_id(stock_id: str, info: None = None) -> JSONObject | None: ...
@overload
def get_pricebook_by_id(stock_id: str, info: str) -> Any: ...
def get_pricebook_by_id(stock_id: str, info: str | None = None) -> Any:
    """Returns the Level II market data, provided for Gold subscribers, from an instrument ID.

    Args:
        stock_id: The Robinhood instrument ID of the stock.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of asks and bids. If ``info`` is given, the value of that key instead.
    """
    url = marketdata_pricebook_url(stock_id)
    data = request_get(url)

    return filter_data(data, info)


@overload
def get_pricebook_by_symbol(symbol: str, info: None = None) -> JSONObject | None: ...
@overload
def get_pricebook_by_symbol(symbol: str, info: str) -> Any: ...
def get_pricebook_by_symbol(symbol: str, info: str | None = None) -> Any:
    """Returns the Level II market data, provided for Gold subscribers, from a stock ticker.

    Args:
        symbol: The stock ticker.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of asks and bids. If ``info`` is given, the value of that key instead.
    """
    # A failed lookup's None goes into the URL as before; #6 changes how a failed request reports.
    return get_pricebook_by_id(str(id_for_stock(symbol)), info)


def id_for_stock(symbol: str) -> str | None:
    """Returns the instrument ID of a stock.

    Args:
        symbol: The stock ticker.

    Returns:
        The stock's instrument ID, or None if ``symbol`` is not a string.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    url = "https://api.robinhood.com/instruments/"
    payload = {"symbol": symbol}
    data = request_get(url, "indexzero", payload)

    return filter_data(data, "id")


def earnings_url() -> str:
    """Returns the URL of the stock earnings."""
    return "https://api.robinhood.com/marketdata/earnings/"


def events_url() -> str:
    """Returns the URL of the option events."""
    return "https://api.robinhood.com/options/events/"


def fundamentals_url() -> str:
    """Returns the URL of the stock fundamentals."""
    return "https://api.robinhood.com/fundamentals/"


def historicals_url() -> str:
    """Returns the URL of the stock historical quotes."""
    return "https://api.robinhood.com/quotes/historicals/"


def instruments_url() -> str:
    """Returns the URL of the stock instruments."""
    return "https://api.robinhood.com/instruments/"


def news_url(symbol: str) -> str:
    """Returns the URL of a stock's news.

    Args:
        symbol: The stock ticker.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/midlands/news/{symbol}/?"


def popularity_url(symbol: str) -> str:
    """Returns the URL of a stock's popularity.

    Args:
        symbol: The stock ticker, which is looked up to get its instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/instruments/{id_for_stock(symbol)}/popularity/"


def quotes_url() -> str:
    """Returns the URL of the stock quotes."""
    return "https://api.robinhood.com/quotes/"


def ratings_url(symbol: str) -> str:
    """Returns the URL of a stock's ratings.

    Args:
        symbol: The stock ticker, which is looked up to get its instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/midlands/ratings/{id_for_stock(symbol)}/"


def splits_url(symbol: str) -> str:
    """Returns the URL of a stock's splits.

    Args:
        symbol: The stock ticker, which is looked up to get its instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/instruments/{id_for_stock(symbol)}/splits/"


def marketdata_quotes_url(stock_id: str) -> str:
    """Returns the URL of a stock's market data quote.

    Args:
        stock_id: The stock's instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/quotes/{stock_id}/"


def marketdata_pricebook_url(stock_id: str) -> str:
    """Returns the URL of a stock's pricebook snapshot.

    Args:
        stock_id: The stock's instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/pricebook/snapshots/{stock_id}/"

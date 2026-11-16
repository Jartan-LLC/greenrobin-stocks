"""Contains functions for getting information about options."""

import logging
from collections.abc import Iterable
from typing import Any, cast, overload

from greenrobin_stocks.globals import login_required
from greenrobin_stocks.request import (
    JSONObject,
    filter_data,
    inputs_to_set,
    option_instruments_url,
    option_orders_url,
    request_get,
)

logger = logging.getLogger(__name__)


@overload
def get_aggregate_positions(
    info: None = None, account_number: str | None = None
) -> list[JSONObject]: ...
@overload
def get_aggregate_positions(info: str, account_number: str | None = None) -> list[Any]: ...
@login_required
def get_aggregate_positions(info: str | None = None, account_number: str | None = None) -> Any:
    """Collapses all option orders for a stock into a single dictionary.

    Args:
        info: Will filter the results to get a specific value.
        account_number: The Robinhood account number to get positions for. If None, the
            results are not limited to one account.

    Returns:
        A list of dictionaries of key/value pairs for each stock. If ``info`` is given, a list
        of that key's values instead.
    """
    url = aggregate_url(account_number=account_number)
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_aggregate_open_positions(
    info: None = None, account_number: str | None = None
) -> list[JSONObject]: ...
@overload
def get_aggregate_open_positions(info: str, account_number: str | None = None) -> list[Any]: ...
@login_required
def get_aggregate_open_positions(info: str | None = None, account_number: str | None = None) -> Any:
    """Collapses all open option positions for a stock into a single dictionary.

    Args:
        info: Will filter the results to get a specific value.
        account_number: The Robinhood account number to get positions for. If None, the
            results are not limited to one account.

    Returns:
        A list of dictionaries of key/value pairs for each stock. If ``info`` is given, a list
        of that key's values instead.
    """
    url = aggregate_url(account_number=account_number)
    payload = {"nonzero": "True"}
    data = request_get(url, "pagination", payload)
    return filter_data(data, info)


@overload
def get_market_options(info: None = None) -> list[JSONObject]: ...
@overload
def get_market_options(info: str) -> list[Any]: ...
@login_required
def get_market_options(info: str | None = None) -> Any:
    """Returns the account's option orders.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each option order. If ``info`` is given,
        a list of that key's values instead.
    """
    url = option_orders_url()
    data = request_get(url, "pagination")

    return filter_data(data, info)


@overload
def get_all_option_positions(
    info: None = None, account_number: str | None = None
) -> list[JSONObject]: ...
@overload
def get_all_option_positions(info: str, account_number: str | None = None) -> list[Any]: ...
@login_required
def get_all_option_positions(info: str | None = None, account_number: str | None = None) -> Any:
    """Returns all option positions ever held for the account.

    Args:
        info: Will filter the results to get a specific value.
        account_number: The Robinhood account number to get positions for. If None, the
            results are not limited to one account.

    Returns:
        A list of dictionaries of key/value pairs for each option. If ``info`` is given, a list
        of that key's values instead.
    """
    url = option_positions_url(account_number=account_number)
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_open_option_positions(
    account_number: str | None = None, info: None = None
) -> list[JSONObject]: ...
@overload
def get_open_option_positions(account_number: str | None, info: str) -> list[Any]: ...
@overload
def get_open_option_positions(account_number: str | None = None, *, info: str) -> list[Any]: ...
@login_required
def get_open_option_positions(account_number: str | None = None, info: str | None = None) -> Any:
    """Returns all open option positions for the account.

    Args:
        account_number: The Robinhood account number to get positions for. If None, the
            results are not limited to one account.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each option. If ``info`` is given, a list
        of that key's values instead.
    """
    url = option_positions_url(account_number=account_number)
    payload = {"nonzero": "True"}
    data = request_get(url, "pagination", payload)

    return filter_data(data, info)


@overload
def get_chains(symbol: str, info: None = None) -> JSONObject | None: ...
@overload
def get_chains(symbol: str, info: str) -> Any: ...
def get_chains(symbol: str, info: str | None = None) -> Any:
    """Returns the option chain information of a stock.

    Args:
        symbol: The ticker of the stock.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs for the option chain. If ``info`` is given, the value
        of that key instead.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    url = chains_url(symbol)
    data = request_get(url)

    return filter_data(data, info)


@overload
def find_tradable_options(
    symbol: str,
    expiration_date: str | None = None,
    strike_price: float | str | None = None,
    option_type: str | None = None,
    info: None = None,
) -> list[JSONObject] | list[None]: ...
@overload
def find_tradable_options(
    symbol: str,
    expiration_date: str | None,
    strike_price: float | str | None,
    option_type: str | None,
    info: str,
) -> list[Any]: ...
@overload
def find_tradable_options(
    symbol: str,
    expiration_date: str | None = None,
    strike_price: float | str | None = None,
    option_type: str | None = None,
    *,
    info: str,
) -> list[Any]: ...
@login_required
def find_tradable_options(
    symbol: str,
    expiration_date: str | None = None,
    strike_price: float | str | None = None,
    option_type: str | None = None,
    info: str | None = None,
) -> Any:
    """Returns a list of all available options for a stock.

    Args:
        symbol: The ticker of the stock.
        expiration_date: Represents the expiration date in the format YYYY-MM-DD.
        strike_price: Represents the strike price of the option.
        option_type: Can be either 'call' or 'put' or left blank to get both.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each active option of the stock that
        matches the parameters. If ``info`` is given, a list of that key's values instead.
        [None] if the stock has no option chain.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return [None]

    url = option_instruments_url()
    if not id_for_chain(symbol):
        logger.info("Symbol %s is not valid for finding options.", symbol)
        return [None]

    payload: JSONObject = {
        "chain_id": id_for_chain(symbol),
        "chain_symbol": symbol,
        "state": "active",
    }

    if expiration_date:
        payload["expiration_dates"] = expiration_date
    if strike_price:
        payload["strike_price"] = strike_price
    if option_type:
        payload["type"] = option_type

    data = request_get(url, "pagination", payload)
    return filter_data(data, info)


@overload
def find_options_by_expiration(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    option_type: str | None = None,
    info: None = None,
) -> list[JSONObject] | list[None]: ...
@overload
def find_options_by_expiration(
    input_symbols: str | Iterable[str], expiration_date: str, option_type: str | None, info: str
) -> list[Any]: ...
@overload
def find_options_by_expiration(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    option_type: str | None = None,
    *,
    info: str,
) -> list[Any]: ...
@login_required
def find_options_by_expiration(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    option_type: str | None = None,
    info: str | None = None,
) -> Any:
    """Returns all the options that match the search parameters, with their market data.

    Args:
        input_symbols: The ticker of either a single stock or a list of stocks.
        expiration_date: Represents the expiration date in the format YYYY-MM-DD.
        option_type: Can be either 'call' or 'put' or leave blank to get both.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for all options of the stock that match the
        search parameters. If ``info`` is given, a list of that key's values instead.
    """
    try:
        symbols = inputs_to_set(input_symbols)
        if option_type:
            option_type = option_type.lower().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return [None]

    data: list[JSONObject] = []
    for symbol in symbols:
        all_options = find_tradable_options(symbol, expiration_date, None, option_type, None)
        filtered_options: list[JSONObject] = []
        for item in all_options:
            if item is None:
                # The AttributeError that None.get raised; #6 changes how a failed request reports.
                raise AttributeError("the option chain lookup returned no data")
            if item.get("expiration_date") == expiration_date:
                filtered_options.append(item)

        for item in filtered_options:
            market_data = get_option_market_data_by_id(item["id"])
            if market_data:
                item.update(market_data[0])

        data.extend(filtered_options)

    return filter_data(data, info)


@overload
def find_options_by_strike(
    input_symbols: str | Iterable[str],
    strike_price: float | str,
    option_type: str | None = None,
    info: None = None,
) -> list[JSONObject] | list[None]: ...
@overload
def find_options_by_strike(
    input_symbols: str | Iterable[str],
    strike_price: float | str,
    option_type: str | None,
    info: str,
) -> list[Any]: ...
@overload
def find_options_by_strike(
    input_symbols: str | Iterable[str],
    strike_price: float | str,
    option_type: str | None = None,
    *,
    info: str,
) -> list[Any]: ...
@login_required
def find_options_by_strike(
    input_symbols: str | Iterable[str],
    strike_price: float | str,
    option_type: str | None = None,
    info: str | None = None,
) -> Any:
    """Returns all the options that match the search parameters, with their market data.

    Args:
        input_symbols: The ticker of either a single stock or a list of stocks.
        strike_price: Represents the strike price to filter for.
        option_type: Can be either 'call' or 'put' or leave blank to get both.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for all options of the stock that match the
        search parameters. If ``info`` is given, a list of that key's values instead.
    """
    try:
        symbols = inputs_to_set(input_symbols)
        if option_type:
            option_type = option_type.lower().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return [None]

    data: list[JSONObject] = []
    for symbol in symbols:
        filtered_options = find_tradable_options(symbol, None, strike_price, option_type, None)

        for item in filtered_options:
            if item is None:
                # The TypeError that indexing None raised; #6 changes how a failed request reports.
                raise TypeError("the option chain lookup returned no data")
            market_data = get_option_market_data_by_id(item["id"])
            if market_data:
                item.update(market_data[0])
            data.append(item)

    return filter_data(data, info)


@overload
def find_options_by_expiration_and_strike(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    strike_price: float | str,
    option_type: str | None = None,
    info: None = None,
) -> list[JSONObject] | list[None]: ...
@overload
def find_options_by_expiration_and_strike(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    strike_price: float | str,
    option_type: str | None,
    info: str,
) -> list[Any]: ...
@overload
def find_options_by_expiration_and_strike(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    strike_price: float | str,
    option_type: str | None = None,
    *,
    info: str,
) -> list[Any]: ...
@login_required
def find_options_by_expiration_and_strike(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    strike_price: float | str,
    option_type: str | None = None,
    info: str | None = None,
) -> Any:
    """Returns all the options that match the search parameters, with their market data.

    Args:
        input_symbols: The ticker of either a single stock or a list of stocks.
        expiration_date: Represents the expiration date in the format YYYY-MM-DD.
        strike_price: Represents the strike price to filter for.
        option_type: Can be either 'call' or 'put' or leave blank to get both.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for all options of the stock that match the
        search parameters. If ``info`` is given, a list of that key's values instead.
    """
    try:
        symbols = inputs_to_set(input_symbols)
        if option_type:
            option_type = option_type.lower().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return [None]

    data: list[JSONObject] = []
    for symbol in symbols:
        all_options = find_tradable_options(
            symbol, expiration_date, strike_price, option_type, None
        )
        filtered_options: list[JSONObject] = []
        for item in all_options:
            if item is None:
                # The AttributeError that None.get raised; #6 changes how a failed request reports.
                raise AttributeError("the option chain lookup returned no data")
            if item.get("expiration_date") == expiration_date:
                filtered_options.append(item)

        for item in filtered_options:
            market_data = get_option_market_data_by_id(item["id"])
            if market_data:
                item.update(market_data[0])

        data.extend(filtered_options)

    return filter_data(data, info)


@overload
def find_options_by_specific_profitability(
    input_symbols: str | Iterable[str],
    *,
    expiration_date: str | None = None,
    strike_price: float | str | None = None,
    option_type: str | None = None,
    type_profit: str = "chance_of_profit_short",
    profit_floor: float = 0.0,
    profit_ceiling: float = 1.0,
    info: None = None,
) -> list[JSONObject]: ...
@overload
def find_options_by_specific_profitability(
    input_symbols: str | Iterable[str],
    *,
    expiration_date: str | None = None,
    strike_price: float | str | None = None,
    option_type: str | None = None,
    type_profit: str = "chance_of_profit_short",
    profit_floor: float = 0.0,
    profit_ceiling: float = 1.0,
    info: str,
) -> list[Any]: ...
@login_required
def find_options_by_specific_profitability(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    input_symbols: str | Iterable[str],
    *,
    expiration_date: str | None = None,
    strike_price: float | str | None = None,
    option_type: str | None = None,
    type_profit: str = "chance_of_profit_short",
    profit_floor: float = 0.0,
    profit_ceiling: float = 1.0,
    info: str | None = None,
) -> Any:
    """Returns the options of several stocks whose chance of profit falls within a range.

    Each option comes with its market data.

    Args:
        input_symbols: May be a single stock ticker or a list of stock tickers.
        expiration_date: Represents the expiration date in the format YYYY-MM-DD. Leave as
            None to get all available dates.
        strike_price: Represents the price of the option. Leave as None to get all available
            strike prices.
        option_type: Can be either 'call' or 'put' or leave blank to get both.
        type_profit: Will either be "chance_of_profit_short" or "chance_of_profit_long". Any
            other value is logged and replaced by "chance_of_profit_short".
        profit_floor: The lower percentage on scale 0 to 1.
        profit_ceiling: The higher percentage on scale 0 to 1.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for all stock option market data. If ``info``
        is given, a list of that key's values instead.
    """
    symbols = inputs_to_set(input_symbols)
    data: list[JSONObject] = []

    if type_profit not in ("chance_of_profit_short", "chance_of_profit_long"):
        logger.info("Invalid string for 'type_profit'. Defaulting to 'chance_of_profit_short'.")
        type_profit = "chance_of_profit_short"

    for symbol in symbols:
        temp_data = find_tradable_options(
            symbol, expiration_date, strike_price, option_type, info=None
        )
        for option in temp_data:
            if option is None:
                # The AttributeError (None.get) or TypeError (indexing None) that a None
                # option raised; #6 changes how a failed request reports.
                if expiration_date:
                    raise AttributeError("the option chain lookup returned no data")
                raise TypeError("the option chain lookup returned no data")
            if expiration_date and option.get("expiration_date") != expiration_date:
                continue

            market_data = get_option_market_data_by_id(option["id"])
            if market_data is None:
                # The TypeError that len(None) raised; #6 changes how a failed request reports.
                raise TypeError("the option instrument request returned no data")

            if len(market_data):
                option.update(market_data[0])
                logger.debug("Checking option %s against the profit range", option["id"])

                try:
                    float_value = float(option[type_profit])
                    if float_value >= profit_floor and float_value <= profit_ceiling:
                        data.append(option)
                except (KeyError, TypeError, ValueError):
                    pass

    return filter_data(data, info)


@overload
def get_option_market_data_by_id(
    option_id: str | None, info: None = None
) -> list[JSONObject] | None: ...
@overload
def get_option_market_data_by_id(option_id: str | None, info: str) -> list[Any] | None: ...
@login_required
def get_option_market_data_by_id(option_id: str | None, info: str | None = None) -> Any:
    """Returns the market data of an option.

    The data includes the greeks, open interest, chance of profit, and adjusted mark price.

    Args:
        option_id: The ID of the option.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for the option. If ``info`` is given, a list
        of that key's values instead. None if the option's instrument data could not be
        loaded.
    """
    instrument = get_option_instrument_data_by_id(option_id)
    if instrument is None:
        # e.g. 503 Server Error: Service Unavailable for url: https://api.robinhood.com/options/instruments/d1058013-09a2-4063-b6b0-92717e17d0c0/
        return None  # just return None which the caller can easily check; do NOT use faked empty data, it will only cause future problem
    payload = {"instruments": instrument["url"]}
    url = marketdata_options_url()
    data = request_get(url, "results", payload)

    return filter_data(data, info)


@overload
def get_option_market_data(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    strike_price: float | str,
    option_type: str,
    info: None = None,
) -> list[list[JSONObject] | None] | list[None]: ...
@overload
def get_option_market_data(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    strike_price: float | str,
    option_type: str,
    info: str,
) -> list[Any]: ...
@login_required
def get_option_market_data(
    input_symbols: str | Iterable[str],
    expiration_date: str,
    strike_price: float | str,
    option_type: str,
    info: str | None = None,
) -> Any:
    """Returns the market data of a stock option.

    The data includes the greeks, open interest, chance of profit, and adjusted mark price.

    Args:
        input_symbols: The ticker of a stock, or a list of tickers.
        expiration_date: Represents the expiration date in the format YYYY-MM-DD.
        strike_price: Represents the price of the option.
        option_type: Can be either 'call' or 'put'.
        info: Will filter the results to get a specific value.

    Returns:
        A list with, for each ticker, the option's market data as
        get_option_market_data_by_id() returns it. If ``info`` is given, a list of that key's
        values instead.
    """
    try:
        symbols = inputs_to_set(input_symbols)
        if option_type:
            option_type = option_type.lower().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return [None]

    data: list[list[JSONObject] | None] = []
    for symbol in symbols:
        option_id = id_for_option(symbol, expiration_date, strike_price, option_type)
        market_data = get_option_market_data_by_id(option_id)
        data.append(market_data)

    # No filter_data overload takes a list of lists; the call runs as it did before.
    return filter_data(cast("list[Any]", data), info)


@overload
def get_option_instrument_data_by_id(
    option_id: str | None, info: None = None
) -> JSONObject | None: ...
@overload
def get_option_instrument_data_by_id(option_id: str | None, info: str) -> Any: ...
def get_option_instrument_data_by_id(option_id: str | None, info: str | None = None) -> Any:
    """Returns the instrument information of an option.

    Args:
        option_id: The ID of the option.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs for the option. If ``info`` is given, the value of that
        key instead.
    """
    url = option_instruments_url(option_id)
    data = request_get(url)
    return filter_data(data, info)


@overload
def get_option_instrument_data(
    symbol: str,
    expiration_date: str,
    strike_price: float | str,
    option_type: str,
    info: None = None,
) -> JSONObject | list[None] | None: ...
@overload
def get_option_instrument_data(
    symbol: str, expiration_date: str, strike_price: float | str, option_type: str, info: str
) -> Any: ...
def get_option_instrument_data(
    symbol: str,
    expiration_date: str,
    strike_price: float | str,
    option_type: str,
    info: str | None = None,
) -> Any:
    """Returns the option instrument data for the stock option.

    Args:
        symbol: The ticker of the stock.
        expiration_date: Represents the expiration date in the format YYYY-MM-DD.
        strike_price: Represents the price of the option.
        option_type: Can be either 'call' or 'put'.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs for the option. If ``info`` is given, the value of that
        key instead.
    """
    try:
        symbol = symbol.upper().strip()
        option_type = option_type.lower().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return [None]

    option_id = id_for_option(symbol, expiration_date, strike_price, option_type)
    url = option_instruments_url(option_id)
    data = request_get(url)

    return filter_data(data, info)


@overload
def get_option_historicals(
    symbol: str,
    expiration_date: str,
    strike_price: float | str,
    option_type: str,
    *,
    interval: str = "hour",
    span: str = "week",
    bounds: str = "regular",
    info: None = None,
) -> list[JSONObject] | list[None] | None: ...
@overload
def get_option_historicals(
    symbol: str,
    expiration_date: str,
    strike_price: float | str,
    option_type: str,
    *,
    interval: str = "hour",
    span: str = "week",
    bounds: str = "regular",
    info: str,
) -> list[Any] | None: ...
def get_option_historicals(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    symbol: str,
    expiration_date: str,
    strike_price: float | str,
    option_type: str,
    *,
    interval: str = "hour",
    span: str = "week",
    bounds: str = "regular",
    info: str | None = None,
) -> Any:
    """Returns the data that is used to make the graphs.

    Args:
        symbol: The ticker of the stock.
        expiration_date: Represents the expiration date in the format YYYY-MM-DD.
        strike_price: Represents the price of the option.
        option_type: Can be either 'call' or 'put'.
        interval: Interval to retrieve data for. Values are '5minute', '10minute', 'hour',
            'day', 'week'. Default is 'hour'.
        span: Sets the range of the data to be either 'day', 'week', 'year', or '5year'.
            Default is 'week'.
        bounds: Represents if graph will include extended trading hours or just regular
            trading hours. Values are 'regular', 'trading', and 'extended'. regular hours are 6
            hours long, trading hours are 9 hours long, and extended hours are 16 hours long.
            Default is 'regular'.
        info: Will filter the results to have a list of the values that correspond to key
            that matches info.

    Returns:
        A list of dictionaries, one per data point, each with the stock's ``symbol`` added.
        If ``info`` is given, a list of that key's values instead. [None] if an argument is
        invalid, with the error logged.
    """
    try:
        symbol = symbol.upper().strip()
        option_type = option_type.lower().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return [None]

    interval_check = ["5minute", "10minute", "hour", "day", "week"]
    span_check = ["day", "week", "year", "5year"]
    bounds_check = ["extended", "regular", "trading"]
    if interval not in interval_check:
        logger.error('ERROR: Interval must be "5minute","10minute","hour","day",or "week"')
        return [None]
    if span not in span_check:
        logger.error('ERROR: Span must be "day", "week", "year", or "5year"')
        return [None]
    if bounds not in bounds_check:
        logger.error('ERROR: Bounds must be "extended","regular",or "trading"')
        return [None]

    option_id = id_for_option(symbol, expiration_date, strike_price, option_type)

    # A failed lookup's None goes into the URL as before; #6 changes how a failed request reports.
    url = option_historicals_url(str(option_id))
    payload = {"span": span, "interval": interval, "bounds": bounds}
    data = request_get(url, "regular", payload)
    if data is None or data == [None]:  # pyright: ignore[reportUnnecessaryComparison] -- a reply of [null] comes back as is
        return data

    hist_data: list[JSONObject] = []
    for subitem in data["data_points"]:
        subitem["symbol"] = symbol
        hist_data.append(subitem)

    return filter_data(hist_data, info)


def id_for_chain(symbol: str) -> str | None:
    """Returns the option chain ID of a stock.

    Args:
        symbol: The stock ticker.

    Returns:
        The stock's option chain ID, or None if ``symbol`` is not a string.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    url = "https://api.robinhood.com/instruments/"

    payload = {"symbol": symbol}
    data = request_get(url, "indexzero", payload)

    if data:
        return data["tradable_chain_id"]
    return data  # pyright: ignore[reportReturnType] -- an empty first result still returns {}, as before


def id_for_group(symbol: str) -> str | None:
    """Returns the ID of the underlying instrument of a stock's option chain.

    Args:
        symbol: The stock ticker.

    Returns:
        The instrument ID, or None if ``symbol`` is not a string.
    """
    try:
        symbol = symbol.upper().strip()
    except AttributeError as message:
        logger.info("%s", message)
        return None

    url = f"https://api.robinhood.com/options/chains/{id_for_chain(symbol)}/"
    data = request_get(url)
    if data is None:
        # The TypeError that indexing None raised; #6 changes how a failed request reports.
        raise TypeError("the option chain request returned no data")
    return data["underlying_instruments"][0]["id"]


def id_for_option(
    symbol: str, expiration_date: str, strike: float | str, option_type: str
) -> str | None:
    """Returns the ID of an active option.

    Args:
        symbol: The stock ticker.
        expiration_date: The expiration date, as YYYY-MM-DD.
        strike: The strike price.
        option_type: Either 'call' or 'put'.

    Returns:
        The option ID, or None if no active option matches.
    """
    symbol = symbol.upper()
    chain_id = id_for_chain(symbol)
    payload = {
        "chain_id": chain_id,
        "expiration_dates": expiration_date,
        "strike_price": strike,
        "type": option_type,
        "state": "active",
    }
    url = "https://api.robinhood.com/options/instruments/"
    data = request_get(url, "pagination", payload)

    list_of_options: list[JSONObject] = []
    for item in data:
        if item is None:
            # The TypeError that indexing None raised; #6 changes how a failed request reports.
            raise TypeError("the option instruments request returned no data")
        if item["expiration_date"] == expiration_date:
            list_of_options.append(item)
    if len(list_of_options) == 0:
        logger.info(
            "Getting the option ID failed. Perhaps the expiration date is wrong format, or the strike price is wrong."
        )
        return None

    return list_of_options[0]["id"]


def aggregate_url(account_number: str | None) -> str:
    """Returns the URL of the aggregate option positions.

    Args:
        account_number: The Robinhood account number to limit the positions to. If None,
            the URL is not limited to one account.

    Returns:
        The URL.
    """
    if account_number:
        return (
            "https://api.robinhood.com/options/aggregate_positions/?account_numbers="
            + account_number
        )
    return "https://api.robinhood.com/options/aggregate_positions/"


def chains_url(symbol: str) -> str:
    """Returns the URL of a stock's option chain.

    Args:
        symbol: The stock ticker, which is looked up to get its chain ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/options/chains/{id_for_chain(symbol)}/"


def option_historicals_url(option_id: str) -> str:
    """Returns the URL of an option's historical data.

    Args:
        option_id: The option's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/options/historicals/{option_id}/"


def option_positions_url(account_number: str | None) -> str:
    """Returns the URL of the option positions.

    Args:
        account_number: The Robinhood account number to limit the positions to. If None,
            the URL is not limited to one account.

    Returns:
        The URL.
    """
    if account_number:
        return "https://api.robinhood.com/options/positions/?account_numbers=" + account_number
    return "https://api.robinhood.com/options/positions/"


def marketdata_options_url() -> str:
    """Returns the URL of the option market data."""
    return "https://api.robinhood.com/marketdata/options/"

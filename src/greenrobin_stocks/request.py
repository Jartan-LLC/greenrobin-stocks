"""Sends requests on the interim session, and the helpers more than one area uses."""

import logging
from collections.abc import Callable, Iterable, Mapping
from functools import wraps
from typing import Any, Literal, ParamSpec, TypeAlias, TypeVar, overload
from urllib.parse import urlencode, urlsplit, urlunsplit

import httpx2

from greenrobin_stocks.globals import SESSION
from greenrobin_stocks.sessions import update_session

logger = logging.getLogger(__name__)


# A decoded JSON object. Values stay Any: the API's payloads are not modelled yet.
JSONObject: TypeAlias = dict[str, Any]
Payload: TypeAlias = Mapping[str, Any]
DataType: TypeAlias = Literal["regular", "results", "pagination", "indexzero"]


_P = ParamSpec("_P")
_R = TypeVar("_R")


# The interim session keeps 3.4.16's meaning where httpx2's differs (D-7): the pairs a
# payload sends, the URL's own query, and which statuses are errors.


def _encode_pairs(payload: Payload | None) -> str:
    """URL-encodes ``payload`` as 3.4.16 did.

    A ``None`` value sends no pair, other values send their ``str()``, and a sequence
    sends one pair per item.
    """
    pairs: list[tuple[str, Any]] = []
    for key, values in (payload or {}).items():
        items = (
            [values]
            if isinstance(values, str | bytes) or not hasattr(values, "__iter__")
            else values
        )
        pairs.extend((key, value) for value in items if value is not None)
    return urlencode(pairs, doseq=True)


def _url_with_payload(url: str, payload: Payload | None) -> str:
    """Returns ``url`` with ``payload``'s pairs after its own query, which they never replace."""
    encoded = _encode_pairs(payload)
    if not encoded:
        return url
    parts = urlsplit(url)
    query = f"{parts.query}&{encoded}" if parts.query else encoded
    return urlunsplit(parts._replace(query=query))


def _raise_for_status(res: httpx2.Response) -> None:
    """Raises ``httpx2.HTTPStatusError`` for a status from 400 to 599, never for a 3xx."""
    if 400 <= res.status_code < 600:  # noqa: PLR2004 -- the error statuses 3.4.16 raised for
        res.raise_for_status()


def redact_url(url: str) -> str:
    """Returns ``url`` fit for a log message: no query string, and no IDs in its path.

    Every path segment holding a digit becomes ``{id}``: account numbers, order,
    challenge and machine IDs all carry one.

    Args:
        url: The request URL.

    Returns:
        The URL without its query string and fragment, with those segments replaced.

    >>> redact_url("https://api.robinhood.com/accounts/5QR00000/?nonzero=true")
    'https://api.robinhood.com/accounts/{id}/'
    """
    parts = urlsplit(url)
    path = "/".join(
        "{id}" if any(c.isdigit() for c in segment) else segment
        for segment in parts.path.split("/")
    )
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def convert_none_to_string(func: Callable[_P, _R | None]) -> Callable[_P, _R | str]:
    """Decorates a function so that a falsy result becomes an empty string.

    Args:
        func: The function to wrap.

    Returns:
        The wrapped function.
    """

    @wraps(func)
    def string_wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R | str:
        result = func(*args, **kwargs)
        if result:
            return result
        return ""

    return string_wrapper


@overload
def filter_data(data: None, info: str | None) -> None: ...
@overload
def filter_data(data: list[JSONObject] | list[None], info: None) -> list[JSONObject]: ...
@overload
def filter_data(data: list[JSONObject] | list[None], info: str) -> list[Any]: ...
@overload
def filter_data(data: JSONObject, info: None) -> JSONObject: ...
@overload
def filter_data(data: JSONObject, info: str) -> Any: ...
def filter_data(  # noqa: PLR0911 -- one return per reply shape; reshaped in the later refactor
    data: JSONObject | list[Any] | None, info: str | None
) -> Any:
    """Extracts the values of one key from the data ``request_get`` returns.

    Args:
        data: A dictionary or a list of dictionaries, as ``request_get`` returns.
        info: The key whose values to return. If None, ``data`` is returned unchanged.

    Returns:
        The value of ``info`` for a dictionary, or the list of its values for a list.
        If ``info`` is not a key, the error is logged and None (or an empty list for a
        list) is returned. Data of any other type counts as a dictionary without the key.
    """
    if data is None:
        return data
    if data == [None]:
        return []
    if type(data) is list:
        if len(data) == 0:
            return []
        compare_dict = data[0]
        none_type: list[Any] | None = []
    elif type(data) is dict:
        compare_dict = data
        none_type = None
    else:
        compare_dict = {}
        none_type = None

    if info is not None:
        if info in compare_dict and type(data) is list:
            return [x[info] for x in data]
        if info in compare_dict and type(data) is dict:
            return data[info]
        logger.error("%s", error_argument_not_key_in_dictionary(info))
        return none_type
    return data


def inputs_to_set(input_symbols: str | Iterable[object]) -> list[str]:
    """Normalizes one or more tickers into a list without duplicates.

    Args:
        input_symbols: A ticker, or a list, tuple or set of tickers. Items that are
            not strings are skipped.

    Returns:
        The tickers upper-cased and stripped of white space, in their original order,
        each one once.
    """
    symbols_list: list[str] = []
    symbols_set: set[str] = set()

    def add_symbol(symbol: str) -> None:
        symbol = symbol.upper().strip()
        if symbol not in symbols_set:
            symbols_set.add(symbol)
            symbols_list.append(symbol)

    if type(input_symbols) is str:
        add_symbol(input_symbols)
    elif type(input_symbols) in (list, tuple, set):
        input_symbols = [comp for comp in input_symbols if type(comp) is str]
        for item in input_symbols:
            add_symbol(item)

    return symbols_list


def request_document(url: str, payload: Payload | None = None) -> httpx2.Response | None:
    """Sends a GET request for a document and returns the raw response.

    Args:
        url: The URL to send the GET request to.
        payload: Query parameters to add to the URL.

    Returns:
        The ``httpx2.Response``, not its JSON, or None if the request failed with an
        HTTP error.
    """
    res = SESSION.get(_url_with_payload(url, payload))
    try:
        _raise_for_status(res)
    except httpx2.HTTPStatusError:
        logger.info("GET %s failed with status %s", redact_url(url), res.status_code)
        return None

    return res


@overload
def request_get(
    url: str,
    data_type: Literal["regular", "indexzero"] = "regular",
    payload: Payload | None = None,
    jsonify_data: Literal[True] = True,
) -> JSONObject | None: ...
@overload
def request_get(
    url: str,
    data_type: Literal["results", "pagination"],
    payload: Payload | None = None,
    jsonify_data: Literal[True] = True,
) -> list[JSONObject] | list[None]: ...
@overload
def request_get(
    url: str,
    data_type: DataType = "regular",
    payload: Payload | None = None,
    *,
    jsonify_data: Literal[False],
) -> httpx2.Response: ...
@overload
def request_get(
    url: str, data_type: DataType, payload: Payload | None, jsonify_data: Literal[False]
) -> httpx2.Response: ...
def request_get(  # noqa: PLR0911, PLR0912 -- one branch per data_type; split in the later refactor
    url: str,
    data_type: DataType = "regular",
    payload: Payload | None = None,
    jsonify_data: bool = True,
) -> JSONObject | list[JSONObject] | list[None] | httpx2.Response | None:
    """Sends a GET request and returns its data.

    Args:
        url: The URL to send the GET request to.
        data_type: How to filter the data. 'regular' returns the unfiltered data.
            'results' returns data['results']. 'pagination' returns data['results'] and
            appends the results of every page that data['next'] links to. 'indexzero'
            returns data['results'][0].
        payload: Query parameters to add to the URL, as url/?key1=value1&key2=value2.
        jsonify_data: If True, return the decoded JSON, filtered by ``data_type``.
            Otherwise return the ``httpx2.Response`` unchanged.

    Returns:
        The data from the GET request. If ``jsonify_data`` is True and the request fails,
        [None] for the 'results' and 'pagination' data types and None for the others.
    """
    data: Any = [None] if data_type in ("results", "pagination") else None
    res = None
    if jsonify_data:
        try:
            res = SESSION.get(_url_with_payload(url, payload))
            _raise_for_status(res)
            try:
                data = res.json()
            except Exception as json_err:
                logger.info(
                    "JSON decode failed for GET %s (status %s): %s",
                    redact_url(url),
                    res.status_code,
                    json_err,
                )
                return data
        except (httpx2.HTTPStatusError, AttributeError):
            status = res.status_code if res is not None else None
            logger.info("GET %s failed with status %s", redact_url(url), status)
            return data
    else:
        return SESSION.get(_url_with_payload(url, payload))
    # Only continue to filter data if jsonify_data=True, and Session.get returned status code <200>.
    if data_type == "results":
        try:
            data = data["results"]
        except KeyError as message:
            logger.info("%s is not a key in the dictionary", message)
            return [None]
    elif data_type == "pagination":
        counter = 2
        next_data = data
        try:
            data = data["results"]
        except KeyError as message:
            logger.info("%s is not a key in the dictionary", message)
            return [None]

        if next_data["next"]:
            logger.info("Found Additional pages.")
        while next_data["next"]:
            try:
                res = SESSION.get(next_data["next"])
                _raise_for_status(res)
                try:
                    next_data = res.json()
                except Exception as json_err:
                    logger.info(
                        "JSON decode failed for GET %s (status %s): %s",
                        redact_url(next_data["next"]),
                        res.status_code,
                        json_err,
                    )
                    return data
            except (httpx2.HTTPError, httpx2.InvalidURL):
                logger.info("Additional pages exist but could not be loaded.")
                return data
            logger.info("Loading page %s ...", counter)
            counter += 1
            for item in next_data["results"]:
                data.append(item)
    elif data_type == "indexzero":
        try:
            data = data["results"][0]
        except KeyError as message:
            logger.info("%s is not a key in the dictionary", message)
            return None
        except IndexError:
            return None

    return data


@overload
def request_post(
    url: str,
    payload: Payload | None = None,
    *,
    timeout: float = 16,
    json: bool = False,
    jsonify_data: Literal[True] = True,
    raise_for_status: bool = False,
) -> JSONObject | None: ...
@overload
def request_post(
    url: str,
    payload: Payload | None = None,
    *,
    timeout: float = 16,
    json: bool = False,
    jsonify_data: Literal[False],
    raise_for_status: bool = False,
) -> httpx2.Response | None: ...
@overload
def request_post(
    url: str,
    payload: Payload | None = None,
    *,
    timeout: float = 16,
    json: bool = False,
    jsonify_data: bool,
    raise_for_status: bool = False,
) -> JSONObject | httpx2.Response | None: ...
def request_post(  # noqa: PLR0913 -- public signature; reshaped in the later refactor
    url: str,
    payload: Payload | None = None,
    *,
    timeout: float = 16,
    json: bool = False,
    jsonify_data: bool = True,
    raise_for_status: bool = False,
) -> JSONObject | httpx2.Response | None:
    """Sends a POST request and returns its response, which may be other than 200.

    Args:
        url: The URL to send the POST request to.
        payload: The data to send in the request body.
        timeout: The number of seconds to wait for a response. Should be slightly greater
            than a multiple of 3.
        json: If True, send ``payload`` as JSON with the 'Content-Type' header set to
            'application/json'. Otherwise send it form-encoded.
        jsonify_data: If True, return the decoded JSON. Otherwise return the
            ``httpx2.Response``.
        raise_for_status: If True, 4xx status codes count as errors: the error is logged
            and the decoded data is None. Set it for order placement endpoints, so failures
            are not returned as if they succeeded.

    Returns:
        The decoded JSON, or None if the request failed or the body is not JSON. With
        ``jsonify_data`` False, the ``httpx2.Response``, or None if no response arrived.
    """
    data: JSONObject | None = None
    res = None
    try:
        if json:
            update_session("Content-Type", "application/json")
            res = SESSION.post(url, json=payload, timeout=timeout)
            update_session("Content-Type", "application/x-www-form-urlencoded; charset=utf-8")
        else:
            # As form data: the session's own Content-Type stands, as it did in 3.4.16.
            res = SESSION.post(url, content=_encode_pairs(payload), timeout=timeout)
        if raise_for_status:
            _raise_for_status(res)
        elif res.status_code not in [
            200,
            201,
            202,
            204,
            301,
            302,
            303,
            304,
            307,
            400,
            401,
            402,
            403,
        ]:
            raise Exception("Received " + str(res.status_code))
        try:
            data = res.json()
        except Exception as json_err:
            logger.info(
                "JSON decode failed for POST %s (status %s): %s",
                redact_url(url),
                res.status_code,
                json_err,
            )
    except Exception as error:
        logger.info(
            "Error in request_post: POST %s failed with status %s (%s)",
            redact_url(url),
            res.status_code if res is not None else None,
            type(error).__name__,
        )
    if jsonify_data:
        return data
    return res


def request_delete(url: str) -> httpx2.Response | None:
    """Sends a DELETE request and returns its response.

    Args:
        url: The URL to send the DELETE request to.

    Returns:
        The ``httpx2.Response``, or None if the request failed.
    """
    res = None
    try:
        res = SESSION.delete(url)
        _raise_for_status(res)
        data = res
    except Exception as error:
        data = None
        logger.info(
            "Error in request_delete: DELETE %s failed with status %s (%s)",
            redact_url(url),
            res.status_code if res is not None else None,
            type(error).__name__,
        )

    return data


def error_argument_not_key_in_dictionary(keyword: str) -> str:
    """Returns the error message for a key that is not in a dictionary.

    Args:
        keyword: The missing key.

    Returns:
        The error message.
    """
    return f'Error: The keyword "{keyword}" is not a key in the dictionary.'


def error_ticker_does_not_exist(ticker: str) -> str:
    """Returns the warning message for a ticker that does not exist.

    Args:
        ticker: The unknown ticker.

    Returns:
        The warning message.
    """
    return f'Warning: "{ticker}" is not a valid stock ticker. It is being ignored'


def error_must_be_nonzero(keyword: str) -> str:
    """Returns the error message for a parameter that must be a positive integer.

    Args:
        keyword: The parameter's name.

    Returns:
        The error message.
    """
    return f'Error: The input parameter "{keyword}" must be an integer larger than zero and non-negative'


def _open_orders(orders: list[JSONObject] | list[None], cancel_key: str) -> list[JSONObject]:  # pyright: ignore[reportUnusedFunction] -- the stock, option and crypto open-order functions share it until CAP-003 makes the request path private (#60)
    """Returns the orders that can still be cancelled: those whose ``cancel_key`` is set."""
    open_orders: list[JSONObject] = []
    for item in orders:
        if item is None:
            # The TypeError that indexing None raised; #6 changes how a failed request reports.
            raise TypeError("the orders request returned no data")
        if item[cancel_key] is not None:
            open_orders.append(item)
    return open_orders


def positions_url(account_number: str | None = None) -> str:
    """Returns the URL of the stock positions.

    Args:
        account_number: The Robinhood account number to limit the positions to. If None,
            the URL is not limited to one account.

    Returns:
        The URL.
    """
    if account_number:
        return "https://api.robinhood.com/positions/?account_number=" + account_number
    return "https://api.robinhood.com/positions/"


def option_instruments_url(option_id: str | None = None) -> str:
    """Returns the URL of the option instruments, or of one of them.

    Args:
        option_id: The option's ID. If None, the URL that lists all of them.

    Returns:
        The URL.
    """
    if option_id:
        return f"https://api.robinhood.com/options/instruments/{option_id}/"
    return "https://api.robinhood.com/options/instruments/"


def option_orders_url(
    order_id: str | None = None, account_number: str | None = None, start_date: str | None = None
) -> str:
    """Returns the URL of the option orders, or of one of them.

    Args:
        order_id: The order's ID. If None, the URL that lists the orders.
        account_number: The Robinhood account number to limit the orders to.
        start_date: The earliest update date of the orders to list.

    Returns:
        The URL.
    """
    url = "https://api.robinhood.com/options/orders/"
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

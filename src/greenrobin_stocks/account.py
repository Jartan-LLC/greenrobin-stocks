"""Contains functions for getting information related to the user account."""

import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any, overload
from uuid import uuid4

import requests

from greenrobin_stocks.helper import (
    JSONObject,
    filter_data,
    id_for_stock,
    inputs_to_set,
    login_required,
    request_document,
    request_get,
    request_post,
)
from greenrobin_stocks.profiles import load_account_profile, load_portfolio_profile
from greenrobin_stocks.stocks import (
    get_fundamentals,
    get_instrument_by_url,
    get_instruments_by_symbols,
    get_latest_price,
    get_name_by_symbol,
)
from greenrobin_stocks.urls import (
    banktransfers_url,
    cardtransactions_url,
    daytrades_url,
    dividends_url,
    documents_url,
    interest_url,
    linked_url,
    margin_url,
    margininterest_url,
    notifications_url,
    phoenix_url,
    portfolis_historicals_url,
    positions_url,
    referral_url,
    stockloan_url,
    subscription_url,
    unifiedtransfers_url,
    watchlists_url,
    wiretransfers_url,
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


@overload
def get_notifications(info: None = None) -> list[JSONObject]: ...
@overload
def get_notifications(info: str) -> list[Any]: ...
@login_required
def get_notifications(info: str | None = None) -> Any:
    """Returns a list of notifications.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each notification. If ``info`` is given, a
        list of that key's values instead.
    """
    url = notifications_url()
    data = request_get(url, "pagination")

    return filter_data(data, info)


@login_required
def get_latest_notification() -> JSONObject | None:
    """Returns the time of the latest notification.

    Returns:
        A dictionary of key/value pairs, with one key: 'last_viewed_at'.
    """
    url = notifications_url(True)
    return request_get(url)


@overload
def get_wire_transfers(info: None = None) -> list[JSONObject]: ...
@overload
def get_wire_transfers(info: str) -> list[Any]: ...
@login_required
def get_wire_transfers(info: str | None = None) -> Any:
    """Returns a list of wire transfers.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each wire transfer. If ``info`` is given,
        a list of that key's values instead.
    """
    url = wiretransfers_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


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
def withdrawl_funds_to_bank_account(
    ach_relationship: str, amount: float | str, info: None = None
) -> JSONObject | None: ...
@overload
def withdrawl_funds_to_bank_account(
    ach_relationship: str, amount: float | str, info: str
) -> Any: ...
@login_required
def withdrawl_funds_to_bank_account(
    ach_relationship: str, amount: float | str, info: str | None = None
) -> Any:
    """Submits a post request to withdraw a certain amount of money to a bank account.

    Args:
        ach_relationship: The URL of the bank account to withdraw the money to.
        amount: The amount of money to withdraw.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for the transaction.
    """
    url = banktransfers_url()
    payload = {
        "amount": amount,
        "direction": "withdraw",
        "ach_relationship": ach_relationship,
        "ref_id": str(uuid4()),
    }
    data = request_post(url, payload)
    return filter_data(data, info)


@overload
def deposit_funds_to_robinhood_account(
    ach_relationship: str, amount: float | str, info: None = None
) -> JSONObject | None: ...
@overload
def deposit_funds_to_robinhood_account(
    ach_relationship: str, amount: float | str, info: str
) -> Any: ...
@login_required
def deposit_funds_to_robinhood_account(
    ach_relationship: str, amount: float | str, info: str | None = None
) -> Any:
    """Submits a post request to deposit a certain amount of money from a bank account to Robinhood.

    Args:
        ach_relationship: The URL of the bank account to deposit the money from.
        amount: The amount of money to deposit.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for the transaction.
    """
    url = banktransfers_url()
    payload = {
        "amount": amount,
        "direction": "deposit",
        "ach_relationship": ach_relationship,
        "ref_id": str(uuid4()),
    }
    data = request_post(url, payload)
    return filter_data(data, info)


@overload
def get_linked_bank_accounts(info: None = None) -> list[JSONObject]: ...
@overload
def get_linked_bank_accounts(info: str) -> list[Any]: ...
@login_required
def get_linked_bank_accounts(info: str | None = None) -> Any:
    """Returns all linked bank accounts.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each bank.
    """
    url = linked_url()
    data = request_get(url, "results")
    return filter_data(data, info)


@overload
def get_bank_account_info(bank_id: str, info: None = None) -> JSONObject | None: ...
@overload
def get_bank_account_info(bank_id: str, info: str) -> Any: ...
@login_required
def get_bank_account_info(bank_id: str, info: str | None = None) -> Any:
    """Returns a single dictionary of bank information.

    Args:
        bank_id: The bank id.
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary of key/value pairs for the bank. If ``info`` is given, the value of that
        key instead.
    """
    url = linked_url(bank_id)
    data = request_get(url)
    return filter_data(data, info)


@login_required
def unlink_bank_account(bank_id: str) -> JSONObject | None:
    """Unlinks a bank account.

    Args:
        bank_id: The bank id.

    Returns:
        The data the POST request returns.
    """
    url = linked_url(bank_id, True)
    return request_post(url)


@overload
def get_bank_transfers(direction: str | None = None, info: None = None) -> list[JSONObject]: ...
@overload
def get_bank_transfers(direction: str | None, info: str) -> list[Any]: ...
@overload
def get_bank_transfers(direction: str | None = None, *, info: str) -> list[Any]: ...
@login_required
def get_bank_transfers(direction: str | None = None, info: str | None = None) -> Any:
    """Returns all bank transfers made for the account.

    Args:
        direction: None or 'received'. If None, returns the withdrawals and deposits
            initiated from Robinhood. If 'received', returns the transfers initiated from
            your bank rather than Robinhood.
        info: Will filter the results to get a specific value. 'direction' gives whether it
            was a deposit or a withdrawal.

    Returns:
        A list of dictionaries of key/value pairs for each transfer. If ``info`` is given, a
        list of that key's values instead.
    """
    url = banktransfers_url(direction)
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_unified_transfers(info: None = None) -> list[JSONObject]: ...
@overload
def get_unified_transfers(info: str) -> list[Any]: ...
@login_required
def get_unified_transfers(info: str | None = None) -> Any:
    """Returns all transfers made for the account.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each transfer. If ``info`` is given, a
        list of that key's values instead.
    """
    url = unifiedtransfers_url()
    data = request_get(url, "results")
    return filter_data(data, info)


@overload
def get_card_transactions(info: None = None) -> list[JSONObject]: ...
@overload
def get_card_transactions(info: str) -> list[Any]: ...
@login_required
def get_card_transactions(info: str | None = None) -> Any:
    """Returns all debit card transactions made on the account.

    Args:
        info: Will filter the results to get a specific value. 'direction' gives if it was
            debit or credit.

    Returns:
        A list of dictionaries of key/value pairs for each transfer. If ``info`` is given, a
        list of that key's values instead.
    """
    payload = None
    if type:
        payload = {"type": type}

    url = cardtransactions_url()
    data = request_get(url, "pagination", payload)
    return filter_data(data, info)


@overload
def get_stock_loan_payments(info: None = None) -> list[JSONObject]: ...
@overload
def get_stock_loan_payments(info: str) -> list[Any]: ...
@login_required
def get_stock_loan_payments(info: str | None = None) -> Any:
    """Returns a list of loan payments.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each payment. If ``info`` is given, a list
        of that key's values instead.
    """
    url = stockloan_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_interest_payments(info: None = None) -> list[JSONObject]: ...
@overload
def get_interest_payments(info: str) -> list[Any]: ...
@login_required
def get_interest_payments(info: str | None = None) -> Any:
    """Returns a list of interest payments.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each interest payment. If ``info`` is
        given, a list of that key's values instead.
    """
    url = interest_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_margin_interest(info: None = None) -> list[JSONObject]: ...
@overload
def get_margin_interest(info: str) -> list[Any]: ...
@login_required
def get_margin_interest(info: str | None = None) -> Any:
    """Returns a list of margin interest.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each interest. If ``info`` is given, a
        list of that key's values instead.
    """
    url = margininterest_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_subscription_fees(info: None = None) -> list[JSONObject]: ...
@overload
def get_subscription_fees(info: str) -> list[Any]: ...
@login_required
def get_subscription_fees(info: str | None = None) -> Any:
    """Returns a list of subscription fees.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each fee. If ``info`` is given, a list of
        that key's values instead.
    """
    url = subscription_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


@overload
def get_referrals(info: None = None) -> list[JSONObject]: ...
@overload
def get_referrals(info: str) -> list[Any]: ...
@login_required
def get_referrals(info: str | None = None) -> Any:
    """Returns a list of referrals.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each referral. If ``info`` is given, a
        list of that key's values instead.
    """
    url = referral_url()
    data = request_get(url, "pagination")
    return filter_data(data, info)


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


@overload
def get_documents(info: None = None) -> list[JSONObject]: ...
@overload
def get_documents(info: str) -> list[Any]: ...
@login_required
def get_documents(info: str | None = None) -> Any:
    """Returns a list of documents that have been released by Robinhood to the account.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries of key/value pairs for each document. If ``info`` is given, a
        list of that key's values instead.
    """
    url = documents_url()
    data = request_get(url, "pagination")

    return filter_data(data, info)


@login_required
def download_document(
    url: str, name: str | None = None, dirpath: str | None = None
) -> requests.Response:
    """Downloads a document and saves it as a PDF.

    Args:
        url: The URL of the document, as get_documents(info='download_url') lists it.
        name: The name to save the document as. If None, the document's ID from ``url``.
        dirpath: The directory to save the document in, ending with a path separator: the
            file name is appended to it as text. If None, 'robin_documents/' in the current
            directory.

    Returns:
        The ``requests.Response`` of the download.
    """
    data = request_document(url)

    logger.info("Writing PDF...")
    if not name:
        name = url[36:].split("/", 1)[0]

    directory = dirpath or "robin_documents/"

    filename = Path(directory + name + " .pdf")
    filename.parent.mkdir(parents=True, exist_ok=True)

    if data is None:
        # The AttributeError that None.content raised; #6 changes how a failed request reports.
        raise AttributeError("the document request returned no data")
    filename.write_bytes(data.content)
    logger.info("Done - Wrote file %s.pdf to %s", name, filename.resolve())

    return data


@login_required
def download_all_documents(
    doctype: str | None = None, dirpath: str | None = None
) -> list[JSONObject]:
    """Downloads all the documents associated with an account and saves each as a PDF.

    Each file is named from the document's creation date, type and ID:
    ``<YYYY-MM-DD>-<type>-<id>.pdf``.

    Args:
        doctype: The type of document to download, such as 'account_statement'. If None,
            every type.
        dirpath: The directory to save the documents in, ending with a path separator: the
            file names are appended to it as text. If None, 'robin_documents/' in the
            current directory.

    Returns:
        The list of documents, as get_documents() returns it.
    """
    documents = get_documents()

    downloaded_files = False
    directory = dirpath or "robin_documents/"

    counter = 0
    for item in documents:
        if doctype is None or item["type"] == doctype:
            data = request_document(item["download_url"])
            if data:
                name = item["created_at"][0:10] + "-" + item["type"] + "-" + item["id"]
                filename = Path(directory + name + ".pdf")
                filename.parent.mkdir(parents=True, exist_ok=True)
                filename.write_bytes(data.content)
                downloaded_files = True
                counter += 1
                logger.info("Writing PDF %s...", counter)

    if not downloaded_files:
        logger.warning("WARNING: Could not find files of that doctype to download")
    elif counter == 1:
        logger.info("Done - wrote %s file to %s", counter, Path(directory).resolve())
    else:
        logger.info("Done - wrote %s files to %s", counter, Path(directory).resolve())

    return documents


@overload
def get_all_watchlists(info: None = None) -> JSONObject | None: ...
@overload
def get_all_watchlists(info: str) -> Any: ...
@login_required
def get_all_watchlists(info: str | None = None) -> Any:
    """Returns all the watchlists that have been created.

    Everyone has a 'My First List' watchlist.

    Args:
        info: Will filter the results to get a specific value.

    Returns:
        A dictionary whose 'results' key lists the watchlists, each with its
        'display_name' and 'id'. If ``info`` is given, the value of that key instead.
    """
    url = watchlists_url()
    data = request_get(url, "regular")
    return filter_data(data, info)


@overload
def get_watchlist_by_name(name: str = "My First List", info: None = None) -> JSONObject | None: ...
@overload
def get_watchlist_by_name(name: str, info: str) -> Any: ...
@overload
def get_watchlist_by_name(name: str = "My First List", *, info: str) -> Any: ...
@login_required
def get_watchlist_by_name(name: str = "My First List", info: str | None = None) -> Any:
    """Returns a list of information related to the stocks in a single watchlist.

    Args:
        name: The name of the watchlist to get data from.
        info: Will filter the results to get a specific value.

    Returns:
        A list of dictionaries that contain the instrument urls and a url that references
        itself.
    """
    # Get id of requested watchlist
    all_watchlists = get_all_watchlists()
    if all_watchlists is None:
        # The TypeError that indexing None raised; #6 changes how a failed request reports.
        raise TypeError("the watchlists request returned no data")
    watchlist_id = ""
    for wl in all_watchlists["results"]:
        if wl["display_name"] == name:
            watchlist_id = wl["id"]

    url = watchlists_url(name)
    data = request_get(url, "regular", {"list_id": watchlist_id})
    return filter_data(data, info)


@login_required
def post_symbols_to_watchlist(
    input_symbols: str | Iterable[str], name: str = "My First List"
) -> list[JSONObject | None]:
    """Posts multiple stock tickers to a watchlist.

    Args:
        input_symbols: May be a single stock ticker or a list of stock tickers.
        name: The name of the watchlist to post data to.

    Returns:
        A list of the POST requests' data, one per ticker.
    """
    symbols = inputs_to_set(input_symbols)
    ids = get_instruments_by_symbols(symbols, info="id")
    data: list[JSONObject | None] = []
    # Get id of requested watchlist
    all_watchlists = get_all_watchlists()
    if all_watchlists is None:
        # The TypeError that indexing None raised; #6 changes how a failed request reports.
        raise TypeError("the watchlists request returned no data")
    watchlist_id = ""
    for wl in all_watchlists["results"]:
        if wl["display_name"] == name:
            watchlist_id = wl["id"]

    for instrument_id in ids:
        payload = {
            watchlist_id: [
                {"object_type": "instrument", "object_id": instrument_id, "operation": "create"}
            ]
        }
        url = watchlists_url(name)
        data.append(request_post(url, payload, json=True))

    return data


@login_required
def delete_symbols_from_watchlist(
    input_symbols: str | Iterable[str], name: str = "My First List"
) -> list[JSONObject | None]:
    """Deletes multiple stock tickers from a watchlist.

    Args:
        input_symbols: May be a single stock ticker or a list of stock tickers.
        name: The name of the watchlist to delete data from.

    Returns:
        A list of the requests' data, one per ticker.
    """
    symbols = inputs_to_set(input_symbols)
    ids = get_instruments_by_symbols(symbols, info="id")
    data: list[JSONObject | None] = []

    # Get id of requested watchlist
    all_watchlists = get_all_watchlists()
    if all_watchlists is None:
        # The TypeError that indexing None raised; #6 changes how a failed request reports.
        raise TypeError("the watchlists request returned no data")
    watchlist_id = ""
    for wl in all_watchlists["results"]:
        if wl["display_name"] == name:
            watchlist_id = wl["id"]

    for instrument_id in ids:
        payload = {
            watchlist_id: [
                {"object_type": "instrument", "object_id": instrument_id, "operation": "delete"}
            ]
        }
        url = watchlists_url(name)
        data.append(request_post(url, payload, json=True))

    return data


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
            requests.exceptions.RequestException,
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

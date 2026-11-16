"""Contains functions for account documents and watchlists."""

import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any, overload

import requests

from greenrobin_stocks.globals import login_required
from greenrobin_stocks.request import (
    JSONObject,
    filter_data,
    inputs_to_set,
    request_document,
    request_get,
    request_post,
)
from greenrobin_stocks.stocks import get_instruments_by_symbols

logger = logging.getLogger(__name__)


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


def documents_url() -> str:
    """Returns the URL of the account documents."""
    return "https://api.robinhood.com/documents/"


def watchlists_url(name: str | None = None) -> str:
    """Returns the URL of the watchlists, or of a watchlist's items.

    Args:
        name: If given, the URL of the watchlist items. Otherwise the URL of the default
            watchlists.

    Returns:
        The URL.
    """
    if name:
        return "https://api.robinhood.com/midlands/lists/items/"
    return "https://api.robinhood.com/midlands/lists/default/"

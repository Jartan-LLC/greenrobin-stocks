"""The request path's internals: one exception rebuild, no domain URL, a complete ``exchange``."""

import importlib.util
import inspect
import re

import pytest

import greenrobin_stocks
from greenrobin_stocks import GreenrobinStocksError, RemovedNameError, _request
from greenrobin_stocks._documents._watchlists import management
from greenrobin_stocks._request import entries, errors
from tests.docstring_raises import entries as raises_entries

pytestmark = pytest.mark.unit

# A Raises entry whose name is dotted, such as ``httpx2.InvalidURL``, which ``entries`` reads as
# the text of the entry before it.
DOTTED_ENTRY = re.compile(r"^    (\w+\.\w+):", re.MULTILINE)


def exported_exceptions() -> list[type[BaseException]]:
    return [
        value
        for value in (getattr(greenrobin_stocks, name) for name in greenrobin_stocks.__all__)
        if isinstance(value, type) and issubclass(value, BaseException)
    ]


# Every exported exception is rebuilt by the base's __reduce__; RemovedNameError's own calls it


def test_every_exported_exception_but_removed_name_error_takes_the_bases_reduce():
    own = sorted(
        cls.__name__
        for cls in exported_exceptions()
        if cls.__reduce__ is not GreenrobinStocksError.__reduce__
    )

    assert own == [RemovedNameError.__name__]


def test_the_request_errors_module_has_no_rebuild_function_of_its_own():
    assert not hasattr(errors, "_rebuilt")


# The profile URL lives with its one caller; the request path holds no domain URL


def test_the_request_path_has_no_urls_module_and_no_profile_url():
    assert importlib.util.find_spec("greenrobin_stocks._request.urls") is None
    assert not hasattr(_request, "user_profile_url")


def test_the_profile_url_is_the_watchlist_managements_and_exported_nowhere():
    assert management.USER_PROFILE_URL == "https://api.robinhood.com/user/"
    for module in (management, _request, greenrobin_stocks):
        assert "USER_PROFILE_URL" not in getattr(module, "__all__", ())
    assert not hasattr(greenrobin_stocks, "USER_PROFILE_URL")


# exchange, the routine request wraps, names every exception request does


def raises_names(function: object) -> set[str]:
    assert callable(function)
    doc = inspect.getdoc(function) or ""
    raises = doc[doc.index("Raises:") :]
    return set(raises_entries(function)) | set(DOTTED_ENTRY.findall(raises))


def test_exchange_names_every_exception_request_names():
    missing = raises_names(entries.request) - raises_names(entries.exchange)

    assert missing == set()


def test_the_dotted_entry_of_request_is_read():
    assert "httpx2.InvalidURL" in raises_names(entries.request)

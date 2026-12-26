"""The account URL builder and parser in ``_selection``, and the one-field reads the accounts use.

The parser reads the path as sent: a percent-encoded account segment stays encoded, so it
isn't ASCII letters and digits and the URL names no account. The accounts read an entry's
``is_default`` and a dividend's ``account`` with ``read_field``: one field of an entry through
its model, with the model's own value and message, and nothing else of it.
"""

import pytest

import greenrobin_stocks
from greenrobin_stocks import Account, Dividend, UnreadableFieldError, _accounts
from greenrobin_stocks._accounts import _selection
from greenrobin_stocks._accounts._selection import (
    account_url,
    account_url_number,
    account_url_segment,
)
from greenrobin_stocks._models.base import Model
from greenrobin_stocks._models.model import read_field
from greenrobin_stocks._request import JSONValue
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"


@pytest.mark.parametrize("number", ["900000001", "5RX00001", "5rx00001", "ABC", "7"])
def test_a_built_account_url_parses_back_to_its_number(number: str):
    url = account_url(number)

    assert url == f"{API}/accounts/{number}/"
    assert account_url_segment(url) == number
    assert account_url_number(url) == number


@pytest.mark.parametrize(
    ("url", "segment", "number"),
    [
        pytest.param(f"{API}/accounts/12%33/", "12%33", None, id="percent-encoded"),
        pytest.param(f"{API}/accounts/123;x/", "123;x", None, id="semicolon"),
        pytest.param(f"{API}/accounts/1é/", "1%C3%A9", None, id="non-ascii"),
        pytest.param(f"{API}/accounts/5RH01/?a=1#f", "5RH01", "5RH01", id="query-and-fragment"),
        pytest.param(f"{API}/accounts/5RH01/#f", "5RH01", "5RH01", id="fragment"),
        pytest.param(f"{API}/accounts/5RH01", "5RH01", "5RH01", id="no-trailing-slash"),
        pytest.param(f"{API}/accounts//ABC1", "ABC1", "ABC1", id="empty-segment"),
        pytest.param("https://[::1/accounts/5RH01/", None, None, id="unparsable"),
        pytest.param(None, None, None, id="none"),
        pytest.param(f"{API}/user/", None, None, id="other-path"),
        pytest.param(f"{API}/accounts/", None, None, id="listing"),
        pytest.param(f"{API}/accounts/5RH01/positions/", None, None, id="deeper-path"),
        pytest.param("synthetic", None, None, id="not-a-url"),
        pytest.param("", None, None, id="empty"),
    ],
)
def test_the_parser_reads_the_account_segment_as_sent(
    url: str | None, segment: str | None, number: str | None
):
    assert account_url_segment(url) == segment
    assert account_url_number(url) == number


@pytest.mark.parametrize(
    ("model", "entry", "name", "expected"),
    [
        pytest.param(Account, "account", "is_default", "Account: expected a JSON object", id="str"),
        pytest.param(Account, [], "is_default", "Account: expected a JSON object", id="list"),
        pytest.param(
            Account,
            {"is_default": "yes"},
            "is_default",
            "Account.is_default: expected true or false",
            id="non-boolean-is-default",
        ),
        pytest.param(
            Dividend,
            {"account": 5},
            "account",
            "Dividend.account: expected a string",
            id="non-text-account",
        ),
        pytest.param(
            Dividend, None, "account", "Dividend: expected a JSON object", id="null-dividend"
        ),
    ],
)
def test_the_reader_raises_the_models_own_message(
    model: type[Model], entry: JSONValue, name: str, expected: str
):
    with pytest.raises(UnreadableFieldError) as raised:
        read_field(model, entry, name)

    assert str(raised.value) == f"{expected}; {ANSWER_CLAUSE}"
    assert raised.value.__context__ is None


@pytest.mark.parametrize(
    ("model", "entry", "name", "expected"),
    [
        pytest.param(Dividend, {}, "account", None, id="absent-account"),
        pytest.param(Dividend, {"account": ""}, "account", None, id="empty-account"),
        pytest.param(Account, {"is_default": True}, "is_default", True, id="marked"),
        pytest.param(Account, {"is_default": ""}, "is_default", None, id="empty-marker"),
        pytest.param(Account, {"is_default": None}, "is_default", None, id="null-marker"),
    ],
)
def test_the_reader_returns_the_value_as_the_model_reads_it(
    model: type[Model], entry: JSONValue, name: str, expected: object
):
    assert read_field(model, entry, name) == expected


def test_the_reader_reads_only_its_one_field():
    # GIVEN an entry every other field of which is unreadable
    entry: JSONValue = {
        "account": f"{API}/accounts/5RH01/",
        "amount": "abc",
        "paid_at": "yesterday",
        "drip_enabled": "maybe",
    }

    # WHEN one readable field is read THEN nothing else of the entry fails it
    assert read_field(Dividend, entry, "account") == f"{API}/accounts/5RH01/"


@pytest.mark.parametrize("name", ["account_url_segment", "account_url_number"])
def test_the_parser_is_one_object_on_both_import_paths_and_never_exported(name: str):
    assert getattr(_accounts, name) is getattr(_selection, name)
    for namespace in (_accounts, _selection, greenrobin_stocks):
        assert name not in namespace.__all__


def test_the_builder_is_never_exported():
    for namespace in (_accounts, _selection, greenrobin_stocks):
        assert "account_url" not in namespace.__all__

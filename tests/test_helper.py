"""The request layer and the small helpers, pinned as they behave today.

Failed requests return ``None`` or ``[None]`` instead of raising: issue #6 changes that
later, and these tests change with it.
"""

from typing import Any

import pytest
import requests
import responses
from responses import matchers

from greenrobin_stocks import helper
from greenrobin_stocks.globals import SESSION
from greenrobin_stocks.helper import DataType
from tests.conftest import API, CHAIN_ID, EXPIRATION, INSTRUMENT_ID, OPTION_ID, SYMBOL, posts

pytestmark = pytest.mark.unit

URL = f"{API}/things/"
PAGE_2 = f"{API}/things/?cursor=2"


# request_get


def test_get_regular_returns_the_json(http: responses.RequestsMock):
    http.get(URL, match=[matchers.query_param_matcher({"a": "1"})], json={"x": 1})

    assert helper.request_get(URL, payload={"a": "1"}) == {"x": 1}


def test_get_results_returns_the_results_list(http: responses.RequestsMock):
    http.get(URL, json={"results": [{"x": 1}, {"x": 2}]})

    assert helper.request_get(URL, "results") == [{"x": 1}, {"x": 2}]


def test_get_results_without_a_results_key_returns_list_of_none(http: responses.RequestsMock):
    http.get(URL, json={"x": 1})

    assert helper.request_get(URL, "results") == [None]


def test_get_pagination_follows_next(http: responses.RequestsMock):
    http.get(URL, json={"results": [1], "next": PAGE_2})
    http.get(PAGE_2, json={"results": [2], "next": None})

    assert helper.request_get(URL, "pagination") == [1, 2]


def test_get_pagination_returns_the_loaded_pages_when_a_later_page_fails(
    http: responses.RequestsMock,
):
    http.get(URL, json={"results": [1], "next": PAGE_2})
    http.get(PAGE_2, status=500)

    assert helper.request_get(URL, "pagination") == [1]


def test_get_pagination_without_a_results_key_returns_list_of_none(http: responses.RequestsMock):
    http.get(URL, json={"next": None})

    assert helper.request_get(URL, "pagination") == [None]


def test_get_indexzero_returns_the_first_result(http: responses.RequestsMock):
    http.get(URL, json={"results": [{"x": 1}, {"x": 2}]})

    assert helper.request_get(URL, "indexzero") == {"x": 1}


@pytest.mark.parametrize("reply", [{"results": []}, {"x": 1}], ids=["empty", "no-results-key"])
def test_get_indexzero_without_a_first_result_returns_none(
    reply: dict[str, object], http: responses.RequestsMock
):
    http.get(URL, json=reply)

    assert helper.request_get(URL, "indexzero") is None


@pytest.mark.parametrize(
    ("data_type", "empty"),
    [("regular", None), ("indexzero", None), ("results", [None]), ("pagination", [None])],
)
@pytest.mark.parametrize("failure", ["http-error", "not-json"])
def test_get_failure_returns_the_modes_empty_value(
    data_type: DataType, empty: object, failure: str, http: responses.RequestsMock
):
    if failure == "http-error":
        http.get(URL, status=404, json={"detail": "Not found."})
    else:
        http.get(URL, body="<html>not json</html>")

    assert helper.request_get(URL, data_type) == empty


def test_get_without_jsonify_returns_the_response_even_on_error(http: responses.RequestsMock):
    http.get(URL, status=404)

    res = helper.request_get(URL, jsonify_data=False)

    assert isinstance(res, requests.Response)
    assert res.status_code == 404


# request_post


def test_post_sends_a_form_body_by_default(http: responses.RequestsMock):
    http.post(URL, json={"ok": True})

    assert helper.request_post(URL, {"a": "1"}) == {"ok": True}
    assert posts(http) == [("POST", URL, {"a": "1"})]


def test_post_json_sends_json_and_leaves_the_form_content_type(http: responses.RequestsMock):
    http.post(URL, json={"ok": True})

    assert helper.request_post(URL, {"a": 1}, json=True) == {"ok": True}
    [call] = http.calls
    assert call.request.headers["Content-Type"] == "application/json"
    assert posts(http) == [("POST", URL, {"a": 1})]
    assert SESSION.headers["Content-Type"] == "application/x-www-form-urlencoded; charset=utf-8"


@pytest.mark.parametrize("status", [400, 401, 402, 403])
def test_post_returns_the_body_of_an_allowed_client_error(
    status: int, http: responses.RequestsMock
):
    http.post(URL, status=status, json={"detail": "nope"})

    assert helper.request_post(URL) == {"detail": "nope"}


@pytest.mark.parametrize("status", [404, 429, 500])
def test_post_returns_none_for_any_other_error(status: int, http: responses.RequestsMock):
    http.post(URL, status=status, json={"detail": "nope"})

    assert helper.request_post(URL) is None


def test_post_raise_for_status_returns_none_for_a_client_error(http: responses.RequestsMock):
    http.post(URL, status=400, json={"detail": "nope"})

    assert helper.request_post(URL, raise_for_status=True) is None


def test_post_returns_none_for_a_non_json_body(http: responses.RequestsMock):
    http.post(URL, body="not json")

    assert helper.request_post(URL) is None


def test_post_without_jsonify_returns_the_response(http: responses.RequestsMock):
    http.post(URL, status=500)

    res = helper.request_post(URL, jsonify_data=False)

    assert isinstance(res, requests.Response)
    assert res.status_code == 500


# request_delete


def test_delete_returns_the_response(http: responses.RequestsMock):
    http.delete(URL, status=204)

    res = helper.request_delete(URL)

    assert isinstance(res, requests.Response)
    assert res.status_code == 204


def test_delete_returns_none_on_an_http_error(http: responses.RequestsMock):
    http.delete(URL, status=404)

    assert helper.request_delete(URL) is None


# filter_data


@pytest.mark.parametrize(
    ("data", "info", "expected"),
    [
        (None, "x", None),
        ([None], "x", []),
        ([], "x", []),
        ([{"x": 1}, {"x": 2}], "x", [1, 2]),
        ([{"x": 1}], "y", []),
        ({"x": 1}, "x", 1),
        ({"x": 1}, "y", None),
        ([{"x": 1}], None, [{"x": 1}]),
        ({"x": 1}, None, {"x": 1}),
    ],
)
def test_filter_data(data: Any, info: str | None, expected: object):
    assert helper.filter_data(data, info) == expected


@pytest.mark.parametrize("data", ["text", 42, ("x",)], ids=["str", "int", "tuple"])
def test_filter_data_of_other_data_logs_the_key_error_and_returns_none(
    data: Any, caplog: pytest.LogCaptureFixture
):
    assert helper.filter_data(data, "x") is None
    assert caplog.messages == ['Error: The keyword "x" is not a key in the dictionary.']


# inputs_to_set


@pytest.mark.parametrize(
    ("symbols", "expected"),
    [
        (" aapl ", ["AAPL"]),
        (["aapl", "MSFT", "AAPL ", "tsla"], ["AAPL", "MSFT", "TSLA"]),
        (("aapl", 1, None, "msft"), ["AAPL", "MSFT"]),
        ({"aapl"}, ["AAPL"]),
        ({"aapl": 1}, []),
        (42, []),
    ],
)
def test_inputs_to_set(symbols: Any, expected: list[str]):
    assert helper.inputs_to_set(symbols) == expected


# round_price


@pytest.mark.parametrize(
    ("price", "expected"),
    [
        (0.0012345678, 0.001235),
        (0.01, 0.01),
        ("0.123456", 0.1235),
        (1, 1.0),
        (123.456, 123.46),
    ],
)
def test_round_price(price: float | str, expected: float):
    assert helper.round_price(price) == expected


# login_required


def test_login_required_raises_when_logged_out():
    @helper.login_required
    def protected() -> str:
        return "ran"

    with pytest.raises(Exception, match="protected can only be called when logged in"):
        protected()


def test_login_required_calls_through_when_logged_in(logged_in: None):
    @helper.login_required
    def protected(value: str) -> str:
        return value

    assert protected("ran") == "ran"


# id_for_* lookups


def test_id_for_stock(http: responses.RequestsMock, stock_api: None):
    assert helper.id_for_stock(" aapl ") == INSTRUMENT_ID


def test_id_for_stock_of_an_unknown_symbol_is_none(http: responses.RequestsMock):
    http.get(f"{API}/instruments/", json={"results": []})

    assert helper.id_for_stock("NOPE") is None


def test_id_for_stock_of_a_non_string_is_none_without_a_request(http: responses.RequestsMock):
    not_a_string: Any = 42
    assert helper.id_for_stock(not_a_string) is None
    assert len(http.calls) == 0


def test_id_for_chain(http: responses.RequestsMock, stock_api: None):
    assert helper.id_for_chain("aapl") == CHAIN_ID


def test_id_for_chain_of_an_unknown_symbol_is_none(http: responses.RequestsMock):
    http.get(f"{API}/instruments/", json={"results": []})

    assert helper.id_for_chain("NOPE") is None


def test_id_for_group(http: responses.RequestsMock, stock_api: None):
    http.get(
        f"{API}/options/chains/{CHAIN_ID}/", json={"underlying_instruments": [{"id": "GROUP1"}]}
    )

    assert helper.id_for_group(SYMBOL) == "GROUP1"


def test_id_for_group_raises_type_error_when_the_chain_request_fails(
    http: responses.RequestsMock, stock_api: None
):
    http.get(f"{API}/options/chains/{CHAIN_ID}/", status=404)

    with pytest.raises(TypeError):
        helper.id_for_group(SYMBOL)


def test_id_for_option(http: responses.RequestsMock, option_api: None):
    assert helper.id_for_option("aapl", EXPIRATION, "200", "call") == OPTION_ID


def test_id_for_option_with_no_match_on_the_date_is_none(
    http: responses.RequestsMock, stock_api: None
):
    http.get(
        f"{API}/options/instruments/",
        json={"results": [{"id": OPTION_ID, "expiration_date": "2027-01-15"}], "next": None},
    )

    assert helper.id_for_option("aapl", EXPIRATION, "200", "call") is None


def test_id_for_option_raises_type_error_when_the_instruments_request_fails(
    http: responses.RequestsMock, stock_api: None
):
    http.get(f"{API}/options/instruments/", status=404)

    with pytest.raises(TypeError):
        helper.id_for_option("aapl", EXPIRATION, "200", "call")

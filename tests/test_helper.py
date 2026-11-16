"""The request layer and the small helpers, pinned as they behave today.

Failed requests return ``None`` or ``[None]`` instead of raising: issue #6 changes that
later, and these tests change with it.
"""

from typing import Any

import pytest
import requests
import responses
from responses import matchers

from greenrobin_stocks import request
from greenrobin_stocks.globals import SESSION
from greenrobin_stocks.request import DataType
from tests.conftest import API, posts

pytestmark = pytest.mark.unit

URL = f"{API}/things/"
PAGE_2 = f"{API}/things/?cursor=2"


# request_get


def test_get_regular_returns_the_json(http: responses.RequestsMock):
    http.get(URL, match=[matchers.query_param_matcher({"a": "1"})], json={"x": 1})

    assert request.request_get(URL, payload={"a": "1"}) == {"x": 1}


def test_get_results_returns_the_results_list(http: responses.RequestsMock):
    http.get(URL, json={"results": [{"x": 1}, {"x": 2}]})

    assert request.request_get(URL, "results") == [{"x": 1}, {"x": 2}]


def test_get_results_without_a_results_key_returns_list_of_none(http: responses.RequestsMock):
    http.get(URL, json={"x": 1})

    assert request.request_get(URL, "results") == [None]


def test_get_pagination_follows_next(http: responses.RequestsMock):
    http.get(URL, json={"results": [1], "next": PAGE_2})
    http.get(PAGE_2, json={"results": [2], "next": None})

    assert request.request_get(URL, "pagination") == [1, 2]


def test_get_pagination_returns_the_loaded_pages_when_a_later_page_fails(
    http: responses.RequestsMock,
):
    http.get(URL, json={"results": [1], "next": PAGE_2})
    http.get(PAGE_2, status=500)

    assert request.request_get(URL, "pagination") == [1]


def test_get_pagination_without_a_results_key_returns_list_of_none(http: responses.RequestsMock):
    http.get(URL, json={"next": None})

    assert request.request_get(URL, "pagination") == [None]


def test_get_indexzero_returns_the_first_result(http: responses.RequestsMock):
    http.get(URL, json={"results": [{"x": 1}, {"x": 2}]})

    assert request.request_get(URL, "indexzero") == {"x": 1}


@pytest.mark.parametrize("reply", [{"results": []}, {"x": 1}], ids=["empty", "no-results-key"])
def test_get_indexzero_without_a_first_result_returns_none(
    reply: dict[str, object], http: responses.RequestsMock
):
    http.get(URL, json=reply)

    assert request.request_get(URL, "indexzero") is None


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

    assert request.request_get(URL, data_type) == empty


def test_get_without_jsonify_returns_the_response_even_on_error(http: responses.RequestsMock):
    http.get(URL, status=404)

    res = request.request_get(URL, jsonify_data=False)

    assert isinstance(res, requests.Response)
    assert res.status_code == 404


# request_post


def test_post_sends_a_form_body_by_default(http: responses.RequestsMock):
    http.post(URL, json={"ok": True})

    assert request.request_post(URL, {"a": "1"}) == {"ok": True}
    assert posts(http) == [("POST", URL, {"a": "1"})]


def test_post_json_sends_json_and_leaves_the_form_content_type(http: responses.RequestsMock):
    http.post(URL, json={"ok": True})

    assert request.request_post(URL, {"a": 1}, json=True) == {"ok": True}
    [call] = http.calls
    assert call.request.headers["Content-Type"] == "application/json"
    assert posts(http) == [("POST", URL, {"a": 1})]
    assert SESSION.headers["Content-Type"] == "application/x-www-form-urlencoded; charset=utf-8"


@pytest.mark.parametrize("status", [400, 401, 402, 403])
def test_post_returns_the_body_of_an_allowed_client_error(
    status: int, http: responses.RequestsMock
):
    http.post(URL, status=status, json={"detail": "nope"})

    assert request.request_post(URL) == {"detail": "nope"}


@pytest.mark.parametrize("status", [404, 429, 500])
def test_post_returns_none_for_any_other_error(status: int, http: responses.RequestsMock):
    http.post(URL, status=status, json={"detail": "nope"})

    assert request.request_post(URL) is None


def test_post_raise_for_status_returns_none_for_a_client_error(http: responses.RequestsMock):
    http.post(URL, status=400, json={"detail": "nope"})

    assert request.request_post(URL, raise_for_status=True) is None


def test_post_returns_none_for_a_non_json_body(http: responses.RequestsMock):
    http.post(URL, body="not json")

    assert request.request_post(URL) is None


def test_post_without_jsonify_returns_the_response(http: responses.RequestsMock):
    http.post(URL, status=500)

    res = request.request_post(URL, jsonify_data=False)

    assert isinstance(res, requests.Response)
    assert res.status_code == 500


# request_delete


def test_delete_returns_the_response(http: responses.RequestsMock):
    http.delete(URL, status=204)

    res = request.request_delete(URL)

    assert isinstance(res, requests.Response)
    assert res.status_code == 204


def test_delete_returns_none_on_an_http_error(http: responses.RequestsMock):
    http.delete(URL, status=404)

    assert request.request_delete(URL) is None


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
    assert request.filter_data(data, info) == expected


@pytest.mark.parametrize("data", ["text", 42, ("x",)], ids=["str", "int", "tuple"])
def test_filter_data_of_other_data_logs_the_key_error_and_returns_none(
    data: Any, caplog: pytest.LogCaptureFixture
):
    assert request.filter_data(data, "x") is None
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
    assert request.inputs_to_set(symbols) == expected

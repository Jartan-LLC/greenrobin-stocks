"""The shared lookup vocabulary: markers, exceptions, input rules, URL and id checks, assembly."""

import copy
import dataclasses
import pickle
from collections.abc import Callable, Iterator, Mapping
from typing import Any

import pytest

from greenrobin_stocks import GreenrobinStocksError
from greenrobin_stocks._market_data import (
    InstrumentRef,
    NoPrice,
    NotFound,
    UnknownSymbol,
    UnknownSymbolError,
    check_instrument_id,
    normalize_symbol,
    normalize_symbols,
)
from greenrobin_stocks._market_data._lookups import check_instrument_url
from greenrobin_stocks._market_data._shared import Matching, assemble, record_symbol
from greenrobin_stocks._request import IncompleteResponseError, UnexpectedResponseError
from tests.market_data.lookups.fixtures import AAPL_ID, AAPL_URL, API, INSTRUMENTS
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

# Hosts an instrument URL is refused on.
REFUSED_HOSTS = [
    "http://api.robinhood.com/",
    "https://example.com/",
    "https://robinhood.com.example.com/",
    "https://evilrobinhood.com/",
    "https://api.robinhood.com@example.com/",
]
INSTRUMENT_PATH = f"instruments/{AAPL_ID}/"

HOST_RULE = "url must be an https URL on robinhood.com or a subdomain; the value isn't shown"
PATH_RULE = "url must have the path /instruments/<id>/; the value isn't shown"
QUERY_RULE = "url must have no query or fragment; the value isn't shown"
ID_RULE = "stock_id must be an instrument id, 8-4-4-4-12 hexadecimal digits; the value isn't shown"
COMMA_RULE = "holds a comma; give each symbol as its own str"


# Markers


def test_an_unknown_symbol_is_a_frozen_value_naming_its_symbol():
    marker = UnknownSymbol("ZZZZ")

    assert marker == UnknownSymbol("ZZZZ")
    assert marker != UnknownSymbol("YYYY")
    assert hash(marker) == hash(UnknownSymbol("ZZZZ"))
    assert repr(marker) == "UnknownSymbol(symbol='ZZZZ')"
    assert not hasattr(marker, "raw")
    with pytest.raises(dataclasses.FrozenInstanceError):
        marker.symbol = "YYYY"  # pyright: ignore[reportAttributeAccessIssue] -- proving it frozen


def test_a_missing_price_is_a_frozen_value_naming_its_symbol_and_field():
    marker = NoPrice("AAPL", "bid_price")

    assert marker == NoPrice(symbol="AAPL", field="bid_price")
    assert marker != NoPrice("AAPL", "ask_price")
    assert marker != NoPrice("MSFT", "bid_price")
    assert hash(marker) == hash(NoPrice("AAPL", "bid_price"))
    assert repr(marker) == "NoPrice(symbol='AAPL', field='bid_price')"
    assert not hasattr(marker, "raw")
    with pytest.raises(dataclasses.FrozenInstanceError):
        marker.field = "ask_price"  # pyright: ignore[reportAttributeAccessIssue] -- proving it frozen


def test_a_missing_price_survives_pickle():
    marker = NoPrice("AAPL", "bid_price")

    assert pickle.loads(pickle.dumps(marker)) == marker  # noqa: S301 -- our own bytes


def test_not_found_and_instrument_ref_are_frozen_with_their_fields():
    assert [f.name for f in dataclasses.fields(NotFound)] == ["value"]
    assert [f.name for f in dataclasses.fields(InstrumentRef)] == ["symbol", "id"]
    ref = InstrumentRef(symbol="AAPL", id=AAPL_ID)
    assert ref == InstrumentRef("AAPL", AAPL_ID)
    with pytest.raises(dataclasses.FrozenInstanceError):
        NotFound(AAPL_ID).value = "x"  # pyright: ignore[reportAttributeAccessIssue] -- proving it frozen
    with pytest.raises(dataclasses.FrozenInstanceError):
        ref.id = "x"  # pyright: ignore[reportAttributeAccessIssue] -- proving it frozen


# Exceptions


def test_unknown_symbol_error_carries_and_names_the_symbol():
    error = UnknownSymbolError("ZZZZ")

    assert isinstance(error, GreenrobinStocksError)
    assert error.symbol == "ZZZZ"
    assert error.args == ("Robinhood doesn't know the symbol 'ZZZZ'",)


def test_incomplete_response_error_names_the_field_and_the_subject():
    error = IncompleteResponseError("ask_price", subject="AAPL")

    assert isinstance(error, GreenrobinStocksError)
    assert (error.field, error.subject) == ("ask_price", "AAPL")
    assert error.args == (f"Robinhood's answer for 'AAPL' has no ask_price; {ANSWER_CLAUSE}",)


def test_incomplete_response_error_without_a_subject_names_the_whole_answer():
    error = IncompleteResponseError("id")

    assert (error.field, error.subject) == ("id", None)
    assert error.args == (f"Robinhood's answer has no id; {ANSWER_CLAUSE}",)


COPIES: dict[str, Callable[[GreenrobinStocksError], object]] = {
    "pickle": lambda exc: pickle.loads(pickle.dumps(exc)),  # noqa: S301 -- our own bytes
    "copy": copy.copy,
    "deepcopy": copy.deepcopy,
}


@pytest.mark.parametrize("copier", COPIES.values(), ids=list(COPIES))
@pytest.mark.parametrize(
    ("exc", "attributes"),
    [
        (UnknownSymbolError("ZZZZ"), {"symbol": "ZZZZ"}),
        (
            IncompleteResponseError("ask_price", subject="AAPL"),
            {"field": "ask_price", "subject": "AAPL"},
        ),
        (IncompleteResponseError("id"), {"field": "id", "subject": None}),
    ],
    ids=["unknown-symbol", "incomplete-with-subject", "incomplete-without-subject"],
)
def test_the_exception_survives_pickle_and_copy(
    exc: GreenrobinStocksError,
    attributes: dict[str, object],
    copier: Callable[[GreenrobinStocksError], object],
):
    copied = copier(exc)

    assert type(copied) is type(exc)
    assert isinstance(copied, GreenrobinStocksError)
    assert str(copied) == str(exc)
    assert copied.args == exc.args
    assert vars(copied) == vars(exc)
    assert {name: getattr(copied, name) for name in attributes} == attributes


# Input rules


def generated() -> Iterator[str]:
    yield "msft"
    yield " aapl"


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("aapl", ["AAPL"]),
        ([" aapl ", "AAPL", "msft"], ["AAPL", "MSFT"]),
        (generated(), ["MSFT", "AAPL"]),
        ([], []),
        ((), []),
    ],
    ids=["str", "list", "generator", "empty-list", "empty-tuple"],
)
def test_symbols_are_trimmed_upper_cased_and_taken_once_in_first_asked_order(
    given: object, expected: list[str]
):
    assert normalize_symbols(given) == expected


@pytest.mark.parametrize(
    ("given", "error", "message"),
    [
        (42, TypeError, "input_symbols must be a str or an iterable of str, not int"),
        (["AAPL", 42], TypeError, r"input_symbols\[1\] must be a str, not int"),
        ([None], TypeError, r"input_symbols\[0\] must be a str, not NoneType"),
        (["AAPL", "  "], ValueError, r"input_symbols\[1\] must not be empty or blank"),
        ("  ", ValueError, "input_symbols must not be empty or blank"),
        (["AAPL", "MSFT,GOOG"], ValueError, rf"input_symbols\[1\] {COMMA_RULE}"),
        ("AAPL,MSFT", ValueError, f"input_symbols {COMMA_RULE}"),
    ],
)
def test_a_bad_symbol_input_is_refused_naming_the_item(
    given: object, error: type[Exception], message: str
):
    with pytest.raises(error, match=f"^{message}$"):
        normalize_symbols(given)


def test_one_symbol_is_trimmed_and_upper_cased():
    assert normalize_symbol(" aapl ") == "AAPL"


@pytest.mark.parametrize(
    ("given", "error", "message"),
    [
        (42, TypeError, "symbol must be a str, not int"),
        ("  ", ValueError, "symbol must not be empty or blank$"),
        ("AAPL,MSFT", ValueError, "symbol holds a comma"),
    ],
)
def test_a_bad_symbol_is_refused_naming_the_argument(
    given: object, error: type[Exception], message: str
):
    with pytest.raises(error, match=f"^{message}"):
        normalize_symbol(given)
    with pytest.raises(error, match=f"^{message.replace('symbol', 'ticker', 1)}"):
        normalize_symbol(given, argument="ticker")


# Instrument URLs


@pytest.mark.parametrize(
    "url",
    [AAPL_URL, f"{INSTRUMENTS}{AAPL_ID.upper()}/", f"{INSTRUMENTS}{AAPL_ID}"],
    ids=["fixture", "upper-case-id", "no-trailing-slash"],
)
def test_an_instrument_url_on_a_robinhood_host_is_returned_as_given(url: str):
    assert check_instrument_url(url) == url


def test_a_url_that_is_not_a_str_is_refused():
    with pytest.raises(TypeError, match=r"^url must be a str, not NoneType$"):
        check_instrument_url(None)


@pytest.mark.parametrize("origin", REFUSED_HOSTS)
def test_an_instrument_url_off_robinhoods_https_hosts_is_refused(origin: str):
    with pytest.raises(ValueError, match=f"^{HOST_RULE}$"):
        check_instrument_url(f"{origin}{INSTRUMENT_PATH}")


@pytest.mark.parametrize(
    "url",
    [
        f"{API}/quotes/{AAPL_ID}/",
        INSTRUMENTS,
        f"{INSTRUMENTS}not-an-id/",
        f"{AAPL_URL}splits/",
    ],
    ids=["quotes-path", "no-id", "not-an-id", "below-the-instrument"],
)
def test_a_url_without_an_instrument_path_is_refused(url: str):
    with pytest.raises(ValueError, match=f"^{PATH_RULE}$"):
        check_instrument_url(url)


@pytest.mark.parametrize(
    "url",
    [f"{AAPL_URL}?secret=1", f"{AAPL_URL}#part", f"{AAPL_URL}?", f"{AAPL_URL}#"],
    ids=["query", "fragment", "empty-query", "empty-fragment"],
)
def test_a_url_with_a_query_or_fragment_is_refused_without_naming_it(url: str):
    with pytest.raises(ValueError, match=f"^{QUERY_RULE}$") as raised:
        check_instrument_url(url)
    assert "secret" not in str(raised.value)


@pytest.mark.parametrize(
    "userinfo", ["user:secret@", "user@", ":secret@"], ids=["both", "user", "password"]
)
def test_a_url_with_a_user_name_or_password_is_refused_without_naming_them(userinfo: str):
    url = AAPL_URL.replace("https://", f"https://{userinfo}")
    with pytest.raises(
        ValueError, match=r"^url must have no user name or password; the value isn't shown$"
    ) as raised:
        check_instrument_url(url)
    assert "secret" not in str(raised.value)


def test_an_unparsable_url_is_refused_unchained():
    with pytest.raises(
        ValueError, match=r"^url must be a valid URL; the value isn't shown$"
    ) as raised:
        check_instrument_url("https://api.robinhood.com:abc/instruments/")
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None


def test_the_url_check_names_the_argument_it_is_given():
    with pytest.raises(ValueError, match=r"^urls\[2\] must have the path"):
        check_instrument_url(INSTRUMENTS, argument="urls[2]")


# Instrument ids


def test_an_instrument_id_is_lower_cased():
    assert check_instrument_id(AAPL_ID.upper(), argument="stock_id") == AAPL_ID


@pytest.mark.parametrize(
    ("value", "error"),
    [
        (42, TypeError),
        (AAPL_ID[:-1], ValueError),
        (AAPL_ID[:-1] + "g", ValueError),
        (AAPL_ID + "\n", ValueError),
        ("", ValueError),
        (AAPL_ID.replace("-", ""), ValueError),
        ("5QR12345", ValueError),
    ],
    ids=["int", "short", "non-hex", "trailing-newline", "empty", "no-hyphens", "account-number"],
)
def test_a_bad_instrument_id_is_refused_naming_the_argument(value: object, error: type[Exception]):
    message = "^stock_id must be a str, not int$" if error is TypeError else f"^{ID_RULE}$"
    with pytest.raises(error, match=message):
        check_instrument_id(value, argument="stock_id")


# Batched assembly

# What a refused assembly's error carries as its body.
ANSWER = {"results": "as sent"}


def built(_value: str, item: Mapping[str, Any]) -> str:
    return f"record:{item['symbol']}"


BY_SYMBOL = Matching(field="symbol", read=record_symbol, build=built, missing=UnknownSymbol)
BY_ID = Matching(field="id", read=record_symbol, build=built, missing=UnknownSymbol)


def run(
    results: object,
    sent: list[str] | None = None,
    matching: Matching[str, UnknownSymbol] = BY_SYMBOL,
) -> list[str | UnknownSymbol]:
    return assemble(
        sent or ["AAPL", "ZZZZ", "MSFT"], results, matching, url=INSTRUMENTS, body=ANSWER
    )


def assert_refused_with(raised: pytest.ExceptionInfo[UnexpectedResponseError], reason: str):
    assert str(raised.value) == f"unexpected answer: GET {INSTRUMENTS}: {reason}; {ANSWER_CLAUSE}"
    assert raised.value.body is ANSWER
    assert raised.value.status is None


def test_items_are_matched_by_key_not_position_and_a_null_item_gives_the_marker():
    results = [{"symbol": "MSFT"}, None, {"symbol": "AAPL"}]

    assert run(results) == ["record:AAPL", UnknownSymbol("ZZZZ"), "record:MSFT"]


def test_build_is_given_each_value_sent_with_the_item_matched_to_it():
    by_ticker = Matching(
        field="ticker",
        read=record_symbol,
        build=lambda value, item: (value, item["ticker"]),
        missing=UnknownSymbol,
    )

    entries = assemble(
        ["AAPL", "MSFT"],
        [{"ticker": "MSFT"}, {"ticker": "AAPL"}],
        by_ticker,
        url=INSTRUMENTS,
        body=ANSWER,
    )

    assert entries == [("AAPL", "AAPL"), ("MSFT", "MSFT")]


@pytest.mark.parametrize(
    ("results", "reason"),
    [
        ([{"symbol": "AAPL"}, None], "the results don't match the values sent one to one"),
        ({"results": []}, "the answer has no results list"),
        (None, "the answer has no results list"),
    ],
    ids=["shorter", "not-a-list", "none"],
)
def test_a_results_value_that_is_not_a_list_as_long_as_sent_is_refused(
    results: object, reason: str
):
    with pytest.raises(UnexpectedResponseError) as raised:
        run(results)
    assert_refused_with(raised, reason)


@pytest.mark.parametrize(
    ("results", "reason"),
    [
        ([{"id": "AAPL"}, "MSFT", None], "a result isn't an object"),
        ([{"id": "AAPL"}, {"name": "x"}, None], "a result's id matches no value sent"),
        ([{"id": "AAPL"}, {"id": "YYYY"}, None], "a result's id matches no value sent"),
        ([{"id": "AAPL"}, {"id": "AAPL"}, None], "two results have the same id"),
    ],
    ids=["not-an-object", "no-key", "key-not-sent", "repeated-key"],
)
def test_an_item_that_does_not_match_one_value_sent_is_refused_with_the_field(
    results: object, reason: str
):
    with pytest.raises(UnexpectedResponseError) as raised:
        run(results, matching=BY_ID)
    assert_refused_with(raised, reason)


def test_a_build_error_propagates():
    with pytest.raises(KeyError):
        assemble(
            ["AAPL"],
            [{"symbol": "AAPL"}],
            Matching(
                field="symbol",
                read=record_symbol,
                build=lambda _value, item: item["x"],
                missing=UnknownSymbol,
            ),
            url=INSTRUMENTS,
            body=ANSWER,
        )


def test_a_matching_value_keys_an_item_by_its_field_only():
    by_id = Matching(
        field="id",
        read=record_symbol,
        build=lambda value, item: (value, item["symbol"]),
        missing=NotFound,
    )

    assert by_id.key({"id": "X1", "symbol": "ZZ"}) == "X1"
    assert by_id.key({"symbol": "X1", "ticker": "X1"}) is None
    assert assemble(
        ["X1"], [{"id": "X1", "symbol": "ZZ"}], by_id, url=INSTRUMENTS, body=ANSWER
    ) == [("X1", "ZZ")]
    with pytest.raises(UnexpectedResponseError) as raised:
        assemble(["X1"], [{"symbol": "X1", "ticker": "X1"}], by_id, url=INSTRUMENTS, body=ANSWER)
    assert_refused_with(raised, "a result's id matches no value sent")


def test_a_matching_value_reads_the_key_from_the_field_through_its_reader():
    by_lower_id = Matching(
        field="id",
        read=lambda value: value.lower() if isinstance(value, str) else None,
        build=lambda value, _item: value,
        missing=NotFound,
    )

    entries = assemble(
        ["x1", "x2"], [{"id": "X2"}, None], by_lower_id, url=INSTRUMENTS, body=ANSWER
    )

    assert entries == [NotFound("x1"), "x2"]

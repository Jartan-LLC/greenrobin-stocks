"""The crypto export's rows, pairs and failures (AC-002-3 to AC-002-3e, AC-002-4)."""

from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    RequestRefusedError,
    UnknownCryptoPairError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.documents.export.support import (
    BTC_PAIR,
    CRYPTO_HEADER,
    CRYPTO_ORDERS_URL,
    ETH_PAIR,
    PAIRS_URL,
    REMOVED,
    btc_pair,
    crypto_order,
    currency_pair,
    files_under,
    load,
    page,
    read_csv,
    register_pages,
    requested,
)

pytestmark = pytest.mark.unit


def register_history(http: HttpMock, *pages: list[dict[str, Any]]) -> None:
    register_pages(http, CRYPTO_ORDERS_URL, *pages)


def register_pairs(http: HttpMock, *pairs: dict[str, Any]) -> None:
    register_pages(http, PAIRS_URL, list(pairs))


def export(client: Client, folder: Path) -> list[list[str]]:
    return read_csv(client.export_completed_crypto_orders(folder, file_name="crypto"))


# AC-002-3: filled orders not cancellable, BTCUSD, a missing fees key written 0.0


def test_filled_orders_are_written_with_the_pairs_codes(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(
        http,
        [
            crypto_order(1, fees=REMOVED, cancel_url=REMOVED),
            crypto_order(2, fees="0.00"),
            crypto_order(3, cancel_url="https://nummus.robinhood.com/orders/0c7/cancel/"),
            crypto_order(4, state="cancelled"),
        ],
    )
    register_pairs(http, btc_pair())

    path = client.export_completed_crypto_orders(tmp_path, file_name="crypto")

    assert path == (tmp_path / "crypto.csv").resolve()
    assert path.is_absolute()
    assert read_csv(path) == [
        CRYPTO_HEADER,
        [
            "BTCUSD",
            "2026-02-03T04:06:01Z",
            "market",
            "buy",
            "0.0",
            "0.001000000000000000",
            "1.055555550000000000",
        ],
        [
            "BTCUSD",
            "2026-02-03T04:06:02Z",
            "market",
            "buy",
            "0.00",
            "0.002000000000000000",
            "1.055555550000000000",
        ],
    ]


@pytest.mark.parametrize("cancel_url", [REMOVED, None, ""], ids=["absent", "null", "empty"])
def test_a_filled_order_without_a_cancel_url_is_written(
    client: Client, http: HttpMock, tmp_path: Path, cancel_url: Any
):
    register_history(http, [crypto_order(1, cancel_url=cancel_url)])
    register_pairs(http, btc_pair())

    assert [row[0] for row in export(client, tmp_path)[1:]] == ["BTCUSD"]


# AC-002-3b: fees null or "" is an empty cell


@pytest.mark.parametrize("fees", [None, ""], ids=["null", "empty"])
def test_fees_null_or_empty_is_an_empty_cell(
    client: Client, http: HttpMock, tmp_path: Path, fees: Any
):
    register_history(http, [crypto_order(1, fees=fees, average_price=None)])
    register_pairs(http, btc_pair())

    row = export(client, tmp_path)[1]

    assert row[4] == ""
    assert row[6] == ""


# AC-002-3c: the history pages and one pairs read, nothing per order


def test_only_the_history_pages_and_the_pairs_are_read(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(
        http,
        [crypto_order(1, pair=BTC_PAIR), crypto_order(2, pair=ETH_PAIR)],
        [crypto_order(3, pair=ETH_PAIR)],
    )
    register_pairs(http, btc_pair(), currency_pair(ETH_PAIR, "ETH", "USD", "ETH-USD"))

    rows = export(client, tmp_path)

    assert [row[0] for row in rows[1:]] == ["BTCUSD", "ETHUSD", "ETHUSD"]
    assert requested(http) == [
        f"GET {CRYPTO_ORDERS_URL}",
        f"GET {CRYPTO_ORDERS_URL}?cursor=2",
        f"GET {PAIRS_URL}",
    ]


def test_of_pairs_sharing_an_id_the_first_is_used(client: Client, http: HttpMock, tmp_path: Path):
    register_history(http, [crypto_order(1)])
    register_pairs(http, btc_pair(), currency_pair(BTC_PAIR, "ZZZ", "EUR", "ZZZ-EUR"))

    assert export(client, tmp_path)[1][0] == "BTCUSD"


# AC-002-3d: a pair id no usable pair has raises, naming it, with no file


@pytest.mark.parametrize(
    "pair",
    [
        pytest.param(currency_pair(ETH_PAIR, "ETH", "USD", "ETH-USD"), id="no-such-pair"),
        pytest.param(currency_pair(BTC_PAIR, None, "USD", "BTC-USD"), id="asset-null"),
        pytest.param(currency_pair(BTC_PAIR, "BTC", REMOVED, "BTC-USD"), id="quote-without-code"),
    ],
)
def test_an_unusable_pair_raises_naming_the_pair_id(
    client: Client, http: HttpMock, tmp_path: Path, pair: dict[str, Any]
):
    register_history(http, [crypto_order(1)])
    register_pairs(http, pair)

    with pytest.raises(UnknownCryptoPairError) as raised:
        client.export_completed_crypto_orders(tmp_path, file_name="crypto")

    assert raised.value.crypto_id == BTC_PAIR
    assert files_under(tmp_path) == []


def test_an_order_without_a_pair_id_raises(client: Client, http: HttpMock, tmp_path: Path):
    register_history(http, [crypto_order(1, currency_pair_id=REMOVED)])
    register_pairs(http, btc_pair())

    with pytest.raises(IncompleteResponseError) as raised:
        client.export_completed_crypto_orders(tmp_path, file_name="crypto")

    assert raised.value.field == "currency_pair_id"
    assert files_under(tmp_path) == []


# AC-002-3e: the committed empty history gives the header only, and no pairs read


def test_the_committed_empty_history_gives_the_header_only(
    client: Client, http: HttpMock, tmp_path: Path
):
    http.get(CRYPTO_ORDERS_URL, json=load("get_all_crypto_orders"))

    assert export(client, tmp_path) == [CRYPTO_HEADER]
    assert requested(http) == [f"GET {CRYPTO_ORDERS_URL}"]


def test_no_order_to_write_reads_no_pairs(client: Client, http: HttpMock, tmp_path: Path):
    register_history(http, [crypto_order(1, state="cancelled")])

    assert export(client, tmp_path) == [CRYPTO_HEADER]
    assert requested(http) == [f"GET {CRYPTO_ORDERS_URL}"]


# AC-002-4: a failed or unreadable read raises, and no file is written or touched


def register_failure(http: HttpMock, failure: str) -> type[Exception]:
    if failure == "history-page":
        first = page([crypto_order(1)], f"{CRYPTO_ORDERS_URL}?cursor=2")
        http.get(CRYPTO_ORDERS_URL, query={}, json=first)
        http.get(CRYPTO_ORDERS_URL, query={"cursor": "2"}, status=500, body="synthetic")
        return RequestRefusedError
    if failure == "pairs-read":
        register_history(http, [crypto_order(1)])
        http.get(PAIRS_URL, status=500, body="synthetic")
        return RequestRefusedError
    register_history(http, [crypto_order(1), crypto_order(2, quantity="x")])
    return UnreadableFieldError


@pytest.mark.parametrize("failure", ["history-page", "pairs-read", "unreadable-order"])
@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_a_failed_read_raises_and_leaves_the_target_as_it_was(
    client: Client, http: HttpMock, tmp_path: Path, failure: str, existing: bool
):
    error = register_failure(http, failure)
    target = tmp_path / "crypto.csv"
    if existing:
        target.write_bytes(b"kept,as,it,was\r\n")

    with pytest.raises(error):
        client.export_completed_crypto_orders(tmp_path, file_name="crypto")

    if existing:
        assert target.read_bytes() == b"kept,as,it,was\r\n"
    else:
        assert files_under(tmp_path) == []

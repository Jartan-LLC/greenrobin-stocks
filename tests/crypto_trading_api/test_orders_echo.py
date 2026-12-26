"""An official-API placement's reply is compared with the order sent, on every field both hold.

``differing_field`` is checked on its own first, on built models; then each placement, per
kind and amount form, is answered with a reply equal to the order sent except on one field the
body sends: a different value raises the may-have-been-placed kind, and the field left out,
``null`` or ``""`` returns the order. Last, the edge rows: the same value in another form, and
fields the request didn't send.
"""

import copy
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiOrder,
    CryptoApiOrderSentError,
    CryptoApiOrderUnexpectedResponseError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.order_echo import differing_field
from greenrobin_stocks._models.base import UnreadableFieldError, build
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    CLIENT_ORDER_ID,
    ORDER_ID,
    PLACEMENT_URL,
    SYMBOL,
    fix_client_order_id,
    keyed,
    placed_outcome,
    serve_pair,
)
from tests.support import ANSWER_CLAUSE, REMOVED

pytestmark = pytest.mark.unit

Place = Callable[[Client], CryptoApiOrder]
OTHER_CLIENT_ORDER_ID = "cccccccc-0000-4000-8000-000000000009"


def reply(**fields: Any) -> CryptoApiOrder:
    return build(CryptoApiOrder, {"id": ORDER_ID, **fields})


# differing_field on its own

SENT: dict[str, Any] = {
    "symbol": "DOGE-USD",
    "client_order_id": CLIENT_ORDER_ID,
    "side": "buy",
    "type": "limit",
    "limit_order_config": {"asset_quantity": "100", "limit_price": "0.123400"},
}


def test_a_reply_equal_to_the_body_sent_differs_on_no_field():
    assert differing_field(reply(**copy.deepcopy(SENT)), SENT) is None


@pytest.mark.parametrize("absent", ["left-out", None, ""], ids=["left-out", "null", "empty"])
@pytest.mark.parametrize("field", ["symbol", "client_order_id", "side", "type"])
def test_a_field_the_reply_leaves_out_sends_null_or_empty_is_not_compared(
    field: str, absent: str | None
):
    fields = copy.deepcopy(SENT)
    if absent == "left-out":
        del fields[field]
    else:
        fields[field] = absent

    assert differing_field(reply(**fields), SENT) is None


@pytest.mark.parametrize("absent", ["left-out", None, ""], ids=["left-out", "null", "empty"])
def test_a_nested_field_the_reply_leaves_out_sends_null_or_empty_is_not_compared(
    absent: str | None,
):
    fields = copy.deepcopy(SENT)
    if absent == "left-out":
        del fields["limit_order_config"]["limit_price"]
    else:
        fields["limit_order_config"]["limit_price"] = absent

    assert differing_field(reply(**fields), SENT) is None


def test_a_nested_field_that_differs_is_named_by_its_dotted_path():
    fields = copy.deepcopy(SENT)
    fields["limit_order_config"]["limit_price"] = "0.123401"

    assert differing_field(reply(**fields), SENT) == "limit_order_config.limit_price"


def test_the_first_field_that_differs_in_the_order_sent_is_named():
    fields = {**copy.deepcopy(SENT), "symbol": "BTC-USD", "side": "sell"}
    side_first = {"side": "buy", "symbol": "DOGE-USD"}

    assert differing_field(reply(**fields), SENT) == "symbol"
    assert differing_field(reply(**fields), side_first) == "side"


def test_text_in_another_letter_case_is_the_same_value():
    fields = {
        **copy.deepcopy(SENT),
        "symbol": "doge-usd",
        "client_order_id": CLIENT_ORDER_ID.upper(),
        "side": "BUY",
        "type": "Limit",
    }

    assert differing_field(reply(**fields), SENT) is None


def test_a_letter_only_unicode_folding_would_equal_differs():
    # str.lower() gives "ä" for "Ä"; ASCII lower-casing leaves it.
    sent = {"symbol": "äoge-usd"}

    assert differing_field(reply(symbol="ÄOGE-USD"), sent) == "symbol"


@pytest.mark.parametrize(
    ("replied", "sent"),
    [
        pytest.param("0.1", "0.10", id="trailing-zeros"),
        pytest.param("100.000", "100", id="trailing-fraction-zeros"),
        pytest.param("1E+2", "100", id="exponent"),
        pytest.param(0.1, "0.10", id="json-number"),
        pytest.param(100, "100", id="json-integer"),
    ],
)
def test_a_number_written_in_another_form_is_the_same_value(replied: object, sent: str):
    built = reply(limit_order_config={"limit_price": replied})

    assert differing_field(built, {"limit_order_config": {"limit_price": sent}}) is None


def test_a_number_of_another_value_differs():
    built = reply(limit_order_config={"limit_price": "0.1"})

    assert differing_field(built, {"limit_order_config": {"limit_price": "0.11"}}) == (
        "limit_order_config.limit_price"
    )


@pytest.mark.parametrize(
    ("fields", "sent", "path"),
    [
        pytest.param({"symbol": "5"}, {"symbol": 5}, "symbol", id="sent-a-json-number"),
        pytest.param(
            {"symbol": "DOGE-USD"}, {"symbol": {"code": "DOGE-USD"}}, "symbol", id="sent-object"
        ),
        pytest.param(
            {"limit_order_config": {"limit_price": "0.1"}},
            {"limit_order_config": {"limit_price": "synthetic"}},
            "limit_order_config.limit_price",
            id="sent-text-not-a-number",
        ),
    ],
)
def test_a_pair_other_than_text_or_a_number_against_its_text_differs(
    fields: dict[str, Any], sent: dict[str, Any], path: str
):
    assert differing_field(reply(**fields), sent) == path


def test_a_key_the_model_doesnt_declare_is_not_compared():
    assert differing_field(reply(), {"not_a_field": "synthetic"}) is None


# Each placement, per kind and amount form


@dataclass(frozen=True)
class Kind:
    """One placement: its id, the call, its kind and the configuration it sends."""

    name: str
    place: Place
    order_type: str
    config: dict[str, str]

    def body(self) -> dict[str, Any]:
        """The body the call sends."""
        return {
            "symbol": SYMBOL,
            "client_order_id": CLIENT_ORDER_ID,
            "side": "buy",
            "type": self.order_type,
            f"{self.order_type}_order_config": dict(self.config),
        }

    def echo(self) -> dict[str, Any]:
        """The reply equal to the order sent, with the id and state the body doesn't carry."""
        return {"id": ORDER_ID, "state": "open", **self.body()}

    def paths(self) -> list[str]:
        """Each field the body sends, as a dotted path."""
        config = f"{self.order_type}_order_config"
        return ["symbol", "client_order_id", "side", "type"] + [
            f"{config}.{key}" for key in self.config
        ]


KINDS = [
    Kind(
        "market-quantity",
        lambda c: c.order_crypto_api_market(SYMBOL, "100", "buy"),
        "market",
        {"asset_quantity": "100"},
    ),
    Kind(
        "limit-quantity",
        lambda c: c.order_crypto_api_limit(SYMBOL, "100", "buy", "0.123400"),
        "limit",
        {"asset_quantity": "100", "limit_price": "0.123400"},
    ),
    Kind(
        "limit-price",
        lambda c: c.order_crypto_api_limit(
            SYMBOL, "12.340000", "buy", "0.123400", amount_in="price"
        ),
        "limit",
        {"quote_amount": "12.340000", "limit_price": "0.123400"},
    ),
    Kind(
        "stop_loss-quantity",
        lambda c: c.order_crypto_api_stop_loss(SYMBOL, "100", "buy", "0.120000"),
        "stop_loss",
        {"asset_quantity": "100", "stop_price": "0.120000", "time_in_force": "gtc"},
    ),
    Kind(
        "stop_loss-price",
        lambda c: c.order_crypto_api_stop_loss(
            SYMBOL, "12.340000", "buy", "0.120000", amount_in="price", time_in_force="gfd"
        ),
        "stop_loss",
        {"quote_amount": "12.340000", "stop_price": "0.120000", "time_in_force": "gfd"},
    ),
    Kind(
        "stop_limit-quantity",
        lambda c: c.order_crypto_api_stop_limit(
            SYMBOL, "100", "buy", "0.123400", "0.120000", time_in_force="gfw"
        ),
        "stop_limit",
        {
            "asset_quantity": "100",
            "limit_price": "0.123400",
            "stop_price": "0.120000",
            "time_in_force": "gfw",
        },
    ),
    Kind(
        "stop_limit-price",
        lambda c: c.order_crypto_api_stop_limit(
            SYMBOL, "12.340000", "buy", "0.123400", "0.120000", amount_in="price"
        ),
        "stop_limit",
        {
            "quote_amount": "12.340000",
            "limit_price": "0.123400",
            "stop_price": "0.120000",
            "time_in_force": "gtc",
        },
    ),
]
STOP_LIMIT = next(kind for kind in KINDS if kind.name == "stop_limit-quantity")
CASES = [
    pytest.param(kind, path, id=f"{kind.name}-{path}") for kind in KINDS for path in kind.paths()
]

# A value other than the one sent, for each field the body can send.
OTHER_VALUES: dict[str, Callable[[str], str]] = {
    "symbol": lambda _: "BTC-USD",
    "client_order_id": lambda _: OTHER_CLIENT_ORDER_ID,
    "side": lambda _: "sell",
    "type": lambda sent: "limit" if sent == "market" else "market",
    "asset_quantity": lambda sent: str(Decimal(sent) + 1),
    "quote_amount": lambda sent: str(Decimal(sent) + 1),
    "limit_price": lambda sent: str(Decimal(sent) + 1),
    "stop_price": lambda sent: str(Decimal(sent) + 1),
    "time_in_force": lambda sent: "gtc" if sent == "gfd" else "gfd",
}


def with_value(answer: dict[str, Any], path: str, value: object) -> tuple[dict[str, Any], Any]:
    """Return a copy of ``answer`` with ``path`` set to ``value``, and the value it held there.

    ``REMOVED`` removes the field instead.
    """
    changed = copy.deepcopy(answer)
    *parents, key = path.split(".")
    holder = changed
    for parent in parents:
        holder = holder[parent]
    held = holder.get(key)
    if value is REMOVED:
        del holder[key]
    else:
        holder[key] = value
    return changed, held


def placed_with(
    client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    place: Place,
    answer: object,
    **reply_settings: Any,
) -> CryptoApiOrder:
    """Place with ``place``, its POST answered ``answer`` as JSON, or by ``reply_settings``.

    The pair's price increment is fine enough for every price here.
    """
    fix_client_order_id(monkeypatch)
    serve_pair(http, quote_increment="0.0000000000000000001")
    http.post(PLACEMENT_URL, status=201, **(reply_settings or {"json": answer}))
    return place(keyed(client))


def test_every_kind_and_amount_form_is_covered():
    assert {kind.name for kind in KINDS} == {
        "market-quantity",
        *(f"{k}-{f}" for k in ("limit", "stop_loss", "stop_limit") for f in ("quantity", "price")),
    }


@pytest.mark.parametrize(("kind", "path"), CASES)
def test_a_reply_differing_on_a_field_sent_says_the_order_may_have_been_placed(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, kind: Kind, path: str
):
    original = with_value(kind.body(), path, REMOVED)[1]
    other = OTHER_VALUES[path.rsplit(".", 1)[-1]](original)
    answer, _ = with_value(kind.echo(), path, other)

    with pytest.raises(CryptoApiOrderUnexpectedResponseError) as raised:
        placed_with(client, http, monkeypatch, kind.place, answer)

    error = raised.value
    assert isinstance(error, UnexpectedResponseError)
    assert isinstance(error, CryptoApiOrderSentError)
    assert error.client_order_id == CLIENT_ORDER_ID
    assert (error.status, error.body) == (201, answer)
    assert str(error).endswith(
        f"the reply can't be read as an order (its {path} isn't the one sent); "
        f"{ANSWER_CLAUSE}; {placed_outcome()}"
    )
    # The reason names neither value; the outcome after it names the client order id sent.
    reason = str(error).removesuffix(placed_outcome())
    assert original not in reason
    assert other not in str(error)
    assert [call.request.method for call in http.calls] == ["GET", "POST"]


@pytest.mark.parametrize("absent", [REMOVED, None, ""], ids=["left-out", "null", "empty"])
@pytest.mark.parametrize(("kind", "path"), CASES)
def test_a_reply_leaving_out_a_field_sent_returns_the_order(  # noqa: PLR0913, PLR0917 -- three parameters
    client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    kind: Kind,
    path: str,
    absent: object,
):
    answer, _ = with_value(kind.echo(), path, absent)

    placed = placed_with(client, http, monkeypatch, kind.place, answer)

    assert placed.id == ORDER_ID
    assert placed.raw == answer


@pytest.mark.parametrize("kind", KINDS, ids=[kind.name for kind in KINDS])
def test_a_reply_equal_to_the_order_sent_returns_it(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, kind: Kind
):
    answer = kind.echo()

    placed = placed_with(client, http, monkeypatch, kind.place, answer)

    assert placed.raw == answer


# The edge rows: the same value in another form, and fields the request didn't send


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"client_order_id": CLIENT_ORDER_ID.upper()}, id="client-order-id-upper"),
        pytest.param({"symbol": SYMBOL.lower()}, id="symbol-lower"),
        pytest.param({"side": "BUY", "type": "STOP_LIMIT"}, id="side-and-type-upper"),
        pytest.param({"stop_limit_order_config.time_in_force": "GFW"}, id="time-in-force-upper"),
        pytest.param(
            {
                "stop_limit_order_config.asset_quantity": "100.000",
                "stop_limit_order_config.limit_price": "0.1234",
            },
            id="trailing-zeros",
        ),
        pytest.param(
            {
                "stop_limit_order_config.asset_quantity": 100,
                "stop_limit_order_config.limit_price": 0.1234,
                "stop_limit_order_config.stop_price": 0.12,
            },
            id="json-numbers",
        ),
        pytest.param(
            {
                "account_number": "synthetic-account-0009",
                "state": "synthetic",
                "market_order_config": {"asset_quantity": "999"},
                "limit_order_config": {"limit_price": "9.99"},
            },
            id="fields-not-sent",
        ),
    ],
)
def test_the_same_value_in_another_form_or_a_field_not_sent_returns_the_order(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, changes: dict[str, Any]
):
    answer = STOP_LIMIT.echo()
    for path, value in changes.items():
        answer, _ = with_value(answer, path, value)

    placed = placed_with(client, http, monkeypatch, STOP_LIMIT.place, answer)

    assert placed.raw == answer


# A JSON number is compared exactly, never through a float: these two prices are one float.
FINE_PRICE = "0.1234567890123456789"
FINE_NEIGHBOUR = "0.1234567890123456788"


def fine_reply(price: str) -> str:
    return (
        f'{{"id": "{ORDER_ID}", "symbol": "{SYMBOL}", "type": "limit", '
        f'"limit_order_config": {{"limit_price": {price}}}}}'
    )


def test_the_two_fine_prices_are_one_float():
    assert float(FINE_PRICE) == float(FINE_NEIGHBOUR)


def test_a_json_number_reply_equal_past_a_floats_digits_returns_the_order(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    placed = placed_with(
        client,
        http,
        monkeypatch,
        lambda c: c.order_crypto_api_limit(SYMBOL, "100", "buy", FINE_PRICE),
        None,
        body=fine_reply(FINE_PRICE),
        headers={"Content-Type": "application/json"},
    )

    assert placed.limit_order_config is not None
    assert placed.limit_order_config.limit_price == Decimal(FINE_PRICE)


def test_a_json_number_reply_differing_past_a_floats_digits_raises(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    with pytest.raises(
        CryptoApiOrderUnexpectedResponseError,
        match=r"\(its limit_order_config\.limit_price isn't the one sent\)",
    ):
        placed_with(
            client,
            http,
            monkeypatch,
            lambda c: c.order_crypto_api_limit(SYMBOL, "100", "buy", FINE_PRICE),
            None,
            body=fine_reply(FINE_NEIGHBOUR),
            headers={"Content-Type": "application/json"},
        )


def test_a_reply_value_its_field_cant_read_raises_from_the_build(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    answer = {**STOP_LIMIT.echo(), "symbol": 5}

    with pytest.raises(CryptoApiOrderUnexpectedResponseError) as raised:
        placed_with(client, http, monkeypatch, STOP_LIMIT.place, answer)

    assert isinstance(raised.value.__cause__, UnreadableFieldError)
    assert "(CryptoApiOrder.symbol: expected a string)" in str(raised.value)

"""The order models, read from the order shape v1 places and v2 lists.

Decimal strings keep every digit and trailing zero; the order's JSON-number fields
(``average_price``, ``filled_asset_quantity``) are written here from Python floats, so they
keep at most 15 significant digits and are compared by value.
"""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    CryptoApiOrder,
    CryptoApiOrderConfig,
    CryptoApiOrderExecution,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import build, declared_fields
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_NUMBER,
    CLIENT_ORDER_ID,
    ORDER_ID,
    order,
)

pytestmark = pytest.mark.unit

FIELDS = {
    CryptoApiOrder: (
        "id",
        "account_number",
        "symbol",
        "client_order_id",
        "side",
        "type",
        "state",
        "average_price",
        "filled_asset_quantity",
        "created_at",
        "updated_at",
        "executions",
        "market_order_config",
        "limit_order_config",
        "stop_loss_order_config",
        "stop_limit_order_config",
    ),
    CryptoApiOrderConfig: (
        "asset_quantity",
        "quote_amount",
        "limit_price",
        "stop_price",
        "time_in_force",
    ),
    CryptoApiOrderExecution: ("effective_price", "quantity", "timestamp"),
}


@pytest.mark.parametrize("model", FIELDS, ids=lambda m: m.__name__)
def test_each_model_declares_its_fields(model: type[CryptoApiOrder]):
    assert set(declared_fields(model)) >= set(FIELDS[model])


# The fee and tax values: v2 sends the fees as null, even on a filled order, and no answer has
# held the tax fields, so none has a shape to type


RAW_ONLY = (
    "fee_charged",
    "estimated_fee_remaining",
    "tax_withheld_amount",
    "estimated_tax_withholding_amount_remaining",
)


def test_the_fee_and_tax_values_are_no_attributes_and_stay_in_raw_as_sent():
    sent = {
        "fee_charged": None,
        "estimated_fee_remaining": None,
        "tax_withheld_amount": "0.050000",
        "estimated_tax_withholding_amount_remaining": "synthetic",
    }

    read = build(CryptoApiOrder, order(**sent))

    assert set(RAW_ONLY).isdisjoint(declared_fields(CryptoApiOrder))
    assert not any(hasattr(read, name) for name in RAW_ONLY)
    assert {name: read.raw[name] for name in RAW_ONLY} == sent


def test_every_field_reads_its_kind():
    payload = order(
        stop_limit_order_config={
            "quote_amount": "12.340000",
            "limit_price": "0.123400",
            "stop_price": "0.120000",
            "time_in_force": "gfd",
        },
    )

    read = build(CryptoApiOrder, payload)

    assert (read.id, read.account_number, read.symbol, read.client_order_id) == (
        ORDER_ID,
        ACCOUNT_NUMBER,
        "DOGE-USD",
        CLIENT_ORDER_ID,
    )
    assert (read.side, read.type, read.state) == ("buy", "limit", "open")
    assert read.average_price == Decimal("0.1234")
    assert read.filled_asset_quantity == Decimal(25)
    assert read.created_at == datetime(
        2026, 11, 19, 1, 2, 3, 456789, tzinfo=timezone(timedelta(hours=-4))
    )
    assert read.updated_at == datetime(2026, 11, 19, 1, 2, 4, tzinfo=UTC)
    (execution,) = read.executions or []
    assert isinstance(execution, CryptoApiOrderExecution)
    assert str(execution.effective_price) == "0.123400"
    assert str(execution.quantity) == "25.00"
    assert execution.timestamp == datetime(2026, 11, 19, 1, 2, 4, tzinfo=UTC)
    assert execution.raw is payload["executions"][0]
    limit = read.limit_order_config
    assert isinstance(limit, CryptoApiOrderConfig)
    assert (str(limit.asset_quantity), str(limit.limit_price)) == ("100", "0.123400")
    assert limit.raw is payload["limit_order_config"]
    stop_limit = read.stop_limit_order_config
    assert stop_limit is not None
    assert [
        str(stop_limit.quote_amount),
        str(stop_limit.limit_price),
        str(stop_limit.stop_price),
    ] == [
        "12.340000",
        "0.123400",
        "0.120000",
    ]
    assert stop_limit.time_in_force == "gfd"
    assert stop_limit.asset_quantity is None
    assert read.market_order_config is None
    assert read.stop_loss_order_config is None


@pytest.mark.parametrize("absent", ["missing", None, ""])
def test_an_absent_null_or_empty_field_reads_none(absent: Any):
    payload = order()
    for name in ("state", "average_price", "created_at", "limit_order_config", "executions"):
        if absent == "missing":
            del payload[name]
        else:
            payload[name] = absent

    read = build(CryptoApiOrder, payload)

    assert (
        read.state,
        read.average_price,
        read.created_at,
        read.limit_order_config,
        read.executions,
    ) == (
        None,
        None,
        None,
        None,
        None,
    )


def test_raw_is_the_payload_with_unknown_fields_reachable():
    payload = order(fee_charged="0.01", synthetic_new_field={"nested": True})

    read = build(CryptoApiOrder, payload)

    assert read.raw is payload
    assert read.raw["synthetic_new_field"] == {"nested": True}
    assert not hasattr(read, "synthetic_new_field")


@pytest.mark.parametrize(
    ("fields", "path"),
    [
        ({"average_price": "synthetic"}, "CryptoApiOrder.average_price: expected a decimal number"),
        ({"state": 5}, "CryptoApiOrder.state: expected a string"),
        ({"created_at": "synthetic"}, "CryptoApiOrder.created_at: expected"),
        (
            {"executions": [{"quantity": "synthetic"}]},
            "CryptoApiOrder.executions[0].quantity: expected a decimal number",
        ),
        ({"executions": "synthetic"}, "CryptoApiOrder.executions: expected a list of JSON objects"),
        (
            {"limit_order_config": {"limit_price": "synthetic"}},
            "CryptoApiOrder.limit_order_config.limit_price: expected a decimal number",
        ),
    ],
)
def test_an_unreadable_value_names_model_and_field_not_the_value(fields: dict[str, Any], path: str):
    with pytest.raises(UnreadableFieldError) as raised:
        build(CryptoApiOrder, order(**fields))

    assert str(raised.value).startswith(path)
    assert "synthetic" not in str(raised.value)


@pytest.mark.parametrize("state", ["pending", "synthetic_new_state"])
def test_a_side_type_or_state_reads_as_given_even_when_unlisted(state: str):
    read = build(CryptoApiOrder, order(state=state, side="synthetic_side", type="synthetic_type"))

    assert (read.state, read.side, read.type) == (state, "synthetic_side", "synthetic_type")

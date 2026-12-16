"""The event-contract models: a quote; the account, its positions and its orders.

Each follows the shape of Robinhood's answer to its read. Every field is snake_case: a field
whose key is camelCase, as Ceres's keys are, reads it through its class's ``keys``, and its
Attributes entry names the key. No contract model exists: no known Robinhood endpoint looks
up or lists event contracts.
"""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    guaranteed,
    id_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)

__all__: list[str] = [
    "EventContractAccount",
    "EventContractOrder",
    "EventContractOrderLeg",
    "EventContractPosition",
    "EventContractQuote",
]


class EventContractQuote(Model):
    """An event contract's quote, with its exact Yes ask price.

    Robinhood's quote holds more keys than the model declares; they stay in ``.raw``.
    ``instrument_id`` is always set: every quote read refuses a quote naming no id it sent. Every
    other field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.

    Attributes:
        instrument_id: The contract's id, a hyphenated UUID.
        symbol: The contract's symbol, as text.
        yes_ask_price: The price of buying Yes, an exact ``Decimal`` between 0 and 1, such
            as ``Decimal("0.37")``.
        updated_at: When the quote was made, a timezone-aware timestamp.
    """

    instrument_id: str = guaranteed(id_field())
    symbol: str | None = text_field()
    yes_ask_price: Decimal | None = number_field()
    updated_at: datetime.datetime | None = timestamp_field()


class EventContractAccount(
    Model,
    keys={
        "account_type": "accountType",
        "rhs_account_number": "rhsAccountNumber",
        "rhf_account_number": "rhfAccountNumber",
    },
):
    """The login's event-contract account: its entry of Robinhood's Ceres accounts list.

    Robinhood's answers show no balance field on the list, so none is declared; every key
    Robinhood sends stays in ``.raw``. Every field is ``None`` when Robinhood leaves it out,
    sends ``null`` or sends ``""``.

    Attributes:
        id: The account's id, a hyphenated UUID: the one its positions and orders are read
            under.
        account_type: The kind of account, as text: ``"SWAP"``; Robinhood's ``accountType``.
        rhs_account_number: The number of the Robinhood brokerage account it is tied to, as
            text; Robinhood's ``rhsAccountNumber``.
        rhf_account_number: The account's own derivatives account number, as text, where
            Robinhood sends one; Robinhood's ``rhfAccountNumber``.
    """

    id: str | None = id_field()
    account_type: str | None = text_field()
    rhs_account_number: str | None = text_field()
    rhf_account_number: str | None = text_field()


class EventContractPosition(Model, keys={"contract_id": "contractId"}):
    """One position of the event-contract account.

    Only ``contract_id`` is modelled; every other key stays in ``.raw``.

    Attributes:
        contract_id: The id of the contract held, a hyphenated UUID, as the quote reads
            take it; Robinhood's ``contractId``.
    """

    contract_id: str | None = id_field()


class EventContractOrderLeg(Model, keys={"contract_id": "contractId", "order_side": "orderSide"}):
    """One leg of an event-contract order: a contract bought or sold.

    Attributes:
        contract_id: The id of the leg's contract, a hyphenated UUID; Robinhood's
            ``contractId``.
        order_side: The leg's side, as text: ``"BUY"`` or ``"SELL"``; Robinhood's
            ``orderSide``.
    """

    contract_id: str | None = id_field()
    order_side: str | None = text_field()


class EventContractOrder(
    Model,
    keys={
        "order_id": "orderId",
        "order_legs": "orderLegs",
        "position_effect_at_placement_time": "positionEffectAtPlacementTime",
    },
):
    """One event-contract order, as ``get_all_event_contract_orders`` reads it.

    Only the order's id, legs and position effect are modelled, not its state, price or
    quantity; every other key stays in ``.raw``. Every field is ``None`` when Robinhood
    leaves it out, sends ``null`` or sends ``""``. Robinhood's ``id`` isn't an attribute:
    read it from ``.raw`` when the answer holds it.

    Attributes:
        order_id: The order's id, a hyphenated UUID; Robinhood's ``orderId``.
        order_legs: The order's legs; Robinhood's ``orderLegs``.
        position_effect_at_placement_time: Whether the order opened or closed a position when
            placed, as text: ``"OPENING"`` or ``"CLOSING"``; Robinhood's
            ``positionEffectAtPlacementTime``.
    """

    order_id: str | None = id_field()
    order_legs: list[EventContractOrderLeg] | None = model_list_field(EventContractOrderLeg)
    position_effect_at_placement_time: str | None = text_field()

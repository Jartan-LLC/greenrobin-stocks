# ruff: noqa: N815 -- a model's fields are named as their payload keys, camelCase on Ceres
"""The event-contract models: a quote; the account, its positions and its orders.

Each rests on its entry of the reachability finding
(``specs/release-4.0.0/futures-and-event-contracts.md``, ``## Event contracts``). No
contract model exists: the finding shows no contract lookup or listing for event contracts.
"""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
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

    Robinhood's quote holds more keys than the finding names; they stay in ``.raw``. Every
    field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.

    Attributes:
        instrument_id: The contract's id, a hyphenated UUID.
        symbol: The contract's symbol, as text.
        yes_ask_price: The price of buying Yes, an exact ``Decimal`` between 0 and 1, such
            as ``Decimal("0.37")``.
        updated_at: When the quote was made, a timezone-aware timestamp.
    """

    instrument_id: str | None = id_field()
    symbol: str | None = text_field()
    yes_ask_price: Decimal | None = number_field()
    updated_at: datetime.datetime | None = timestamp_field()


class EventContractAccount(Model):
    """The login's event-contract account: its entry of Robinhood's Ceres accounts list.

    The finding shows no balance field on the list, so none is declared; every key
    Robinhood sends stays in ``.raw``. Every field is ``None`` when Robinhood leaves it out,
    sends ``null`` or sends ``""``.

    Attributes:
        id: The account's id, a hyphenated UUID: the one its positions and orders are read
            under.
        accountType: The kind of account, as text: ``"SWAP"``.
        rhsAccountNumber: The number of the Robinhood brokerage account it is tied to, as
            text.
        rhfAccountNumber: The account's own derivatives account number, as text, where
            Robinhood sends one.
    """

    id: str | None = id_field()
    accountType: str | None = text_field()
    rhsAccountNumber: str | None = text_field()
    rhfAccountNumber: str | None = text_field()


class EventContractPosition(Model):
    """One position of the event-contract account.

    ``contractId`` is the one field public evidence shows; every other key stays in
    ``.raw``.

    Attributes:
        contractId: The id of the contract held, a hyphenated UUID, as the quote reads
            take it.
    """

    contractId: str | None = id_field()


class EventContractOrderLeg(Model):
    """One leg of an event-contract order: a contract bought or sold.

    Attributes:
        contractId: The id of the leg's contract, a hyphenated UUID.
        orderSide: The leg's side, as text: ``"BUY"`` or ``"SELL"``.
    """

    contractId: str | None = id_field()
    orderSide: str | None = text_field()


class EventContractOrder(Model):
    """One event-contract order, as ``get_all_event_contract_orders`` reads it.

    Public evidence shows the order's id, legs and position effect, and no state, price
    or quantity; every other key stays in ``.raw``. Every field is ``None`` when Robinhood
    leaves it out, sends ``null`` or sends ``""``.

    Attributes:
        orderId: The order's id, a hyphenated UUID; Robinhood may send it as ``id``
            instead.
        id: The order's id, where Robinhood sends it under this key.
        orderLegs: The order's legs.
        positionEffectAtPlacementTime: Whether the order opened or closed a position when
            placed, as text: ``"OPENING"`` or ``"CLOSING"``.
    """

    orderId: str | None = id_field()
    id: str | None = id_field()
    orderLegs: list[EventContractOrderLeg] | None = model_list_field(EventContractOrderLeg)
    positionEffectAtPlacementTime: str | None = text_field()

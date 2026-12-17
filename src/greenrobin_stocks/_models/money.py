"""Robinhood's money object, read the same way on every area's records."""

from decimal import Decimal

from greenrobin_stocks._models.base import Model, id_field, number_field, text_field


class Money(Model):
    """An amount of money and its currency, as Robinhood sends it on a record.

    It declares the fields below; every other key is in ``.raw``, the money object as received.
    Every field may be ``None`` when Robinhood leaves it out, sends it null or sends an empty
    string.

    Attributes:
        amount: The amount.
        currency_code: The currency's code, such as ``"USD"``.
        currency_id: The currency's id, a UUID.
    """

    amount: Decimal | None = number_field()
    currency_code: str | None = text_field()
    currency_id: str | None = id_field()

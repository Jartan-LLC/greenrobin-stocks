"""The bank-read sub-package's own model: one record of the unified transfer list."""

from decimal import Decimal

from greenrobin_stocks._models.base import Model, number_field, text_field


class UnifiedTransfer(Model):
    """One transfer between accounts, from Robinhood's unified transfer list.

    On a record whose ``transfer_type`` is ``"internal"`` and whose ``direction`` is
    ``"push"``, both account ids are the login's account numbers (``Account.account_number``).
    On the one such record whose direction was checked, a transfer sent through the API, the
    money left the originating account for the receiving one. On an internal ``"pull"``, only
    ``receiving_account_id`` is one of the login's account numbers. On any other record, what
    the account ids name and which side the money left are unconfirmed.

    Attributes:
        id: The transfer's id.
        originating_account_id: The id of the originating side.
        originating_account_type: The kind of the originating side.
        receiving_account_id: The id of the receiving side.
        receiving_account_type: The kind of the receiving side.
        transfer_type: The kind of transfer.
        amount: The amount.
        currency: The currency.
        direction: The transfer's direction.
        state: The transfer's state.

    Every other field Robinhood sends is in ``raw``.
    """

    id: str | None = text_field()
    originating_account_id: str | None = text_field()
    originating_account_type: str | None = text_field()
    receiving_account_id: str | None = text_field()
    receiving_account_type: str | None = text_field()
    transfer_type: str | None = text_field()
    amount: Decimal | None = number_field()
    currency: str | None = text_field()
    direction: str | None = text_field()
    state: str | None = text_field()

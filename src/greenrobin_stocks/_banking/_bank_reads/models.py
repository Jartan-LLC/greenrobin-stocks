"""The bank-read sub-package's own model: one record of the unified transfer list."""

from decimal import Decimal

from greenrobin_stocks._models.base import Model, number_field, text_field


class UnifiedTransfer(Model):
    """One transfer between accounts, from Robinhood's unified transfer list.

    No recorded reply has shown these fields, so their names and types are unconfirmed.
    Nothing shows the account ids equal ``Account.account_number``.

    Attributes:
        id: The transfer's id.
        originating_account_id: The id of the account the money left.
        originating_account_type: The kind of that account.
        receiving_account_id: The id of the account the money reached.
        receiving_account_type: The kind of that account.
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

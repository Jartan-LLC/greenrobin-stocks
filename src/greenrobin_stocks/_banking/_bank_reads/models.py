"""The bank-read sub-package's own model: one record of the unified transfer list."""

from decimal import Decimal

from greenrobin_stocks._models.base import Model, number_field, text_field


class UnifiedTransfer(Model):
    """One transfer between accounts, from Robinhood's unified transfer list.

    The fields follow the shape other libraries report for this endpoint. The originating
    and receiving account ids and types name each side's account; whether those ids equal
    ``Account.account_number`` awaits a read-only capture.

    Attributes:
        id: The transfer's id, as text.
        originating_account_id: The id of the account the money left, as text.
        originating_account_type: The kind of that account, such as ``rhs_account``, as
            text.
        receiving_account_id: The id of the account the money reached, as text.
        receiving_account_type: The kind of that account, such as ``rhs_roth_ira``, as
            text.
        transfer_type: The kind of transfer, such as ``internal``, as text.
        amount: The amount, a decimal number (an exact ``Decimal``).
        currency: The currency, such as ``usd``, as text.
        direction: The transfer's direction, such as ``push``, as text.
        state: The transfer's state, such as ``completed``, as text.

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

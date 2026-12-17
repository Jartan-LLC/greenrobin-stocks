"""The internal-transfer sub-package's own model: Robinhood's reply to a transfer."""

from greenrobin_stocks._models.base import Model, guaranteed, text_field


class InternalTransfer(Model):
    """Robinhood's reply to a transfer of cash between two of the login's accounts.

    The transfer's record in ``get_unified_transfers()`` is the ``UnifiedTransfer`` whose
    ``id`` equals ``transfer_id``.

    Attributes:
        transfer_id: The transfer's id; never empty on an ``InternalTransfer`` that
            ``transfer_funds_between_accounts`` returns.

    Every other field Robinhood sends is in ``raw``.
    """

    transfer_id: str = guaranteed(text_field())

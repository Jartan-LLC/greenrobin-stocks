"""The account documents' response model."""

import datetime
from typing import cast

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    date_field,
    guaranteed,
    id_field,
    text_field,
    timestamp_field,
)


class Document(Model):
    """One of the login's documents: a statement, a trade confirmation, a tax form.

    ``account_number`` is the number of the account it belongs to, read from its ``account``
    URL. Every field but ``account``, which the read keeps a document by, may be ``None``
    when Robinhood leaves it out or sends it empty. Fields not
    listed here stay reachable through ``.raw``.

    Attributes:
        id: The document's id.
        url: The document's record URL.
        account: The URL of the account it belongs to, ending in the account number.
        type: The kind of document, such as ``"account_statement"`` or ``"trade_confirm"``.
        download_url: The URL its PDF is read from.
        date: The day the document is dated.
        insert_1_url: The URL of an insert sent with it, if any.
        insert_2_url: The URL of a second insert, if any.
        insert_3_url: The URL of a third insert, if any.
        insert_4_url: The URL of a fourth insert, if any.
        insert_5_url: The URL of a fifth insert, if any.
        insert_6_url: The URL of a sixth insert, if any.
        filetype: The file type Robinhood records for it.
        updated_at: When Robinhood last changed it.
        created_at: When Robinhood created it.
        is_from_rhs: Whether it comes from Robinhood Securities.
    """

    id: str | None = id_field()
    url: str | None = text_field()
    account: str = guaranteed(text_field())
    type: str | None = text_field()
    download_url: str | None = text_field()
    date: datetime.date | None = date_field()
    insert_1_url: str | None = text_field()
    insert_2_url: str | None = text_field()
    insert_3_url: str | None = text_field()
    insert_4_url: str | None = text_field()
    insert_5_url: str | None = text_field()
    insert_6_url: str | None = text_field()
    filetype: str | None = text_field()
    updated_at: datetime.datetime | None = timestamp_field()
    created_at: datetime.datetime | None = timestamp_field()
    is_from_rhs: bool | None = boolean_field()

    @property
    def account_number(self) -> str | None:
        """The number of the account the document is of, read from its ``account`` URL.

        In the listing's spelling: the read matches the number against the account listing,
        and this is the listed number it matched, as ``StockHolding.account_number`` holds it.
        ``None`` on a model not built by a client method.
        """
        return cast("str | None", vars(self).get("_account_number"))

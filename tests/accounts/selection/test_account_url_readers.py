"""A reader of an account URL other than dividends treats a percent-encoded segment as no account.

``account_url_number`` reads the segment as sent, without percent-decoding, so a document whose
``account`` is ``.../accounts/12%33/`` names no account, not account ``123``. The documents read
raises what its Raises give for an ``account`` that isn't an account URL. Each
case runs on ``Client`` and ``AsyncClient``; the payloads are made up here.
"""

import pytest

from greenrobin_stocks import Client, UnexpectedResponseError
from tests.accounts.selection.support import (
    ACCOUNTS,
    API,
    DEFAULT,
    LISTING_QUERY,
    entries,
    page,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE, encoded_last

pytestmark = pytest.mark.unit

DOCUMENTS_URL = f"{API}/documents/"
DOCUMENT_ID = "d0c00000-0000-4000-8000-0000000000a6"


@pytest.mark.parametrize(
    "segment",
    [
        pytest.param(encoded_last(DEFAULT), id="percent-encoded-asked-number"),
        pytest.param("12%33", id="percent-encoded"),
    ],
)
def test_a_document_whose_account_segment_is_percent_encoded_raises(
    client: Client, http: HttpMock, segment: str
):
    # GIVEN the listing, and a documents page holding one document of an encoded account segment
    http.get(ACCOUNTS, query=LISTING_QUERY, json=page(*entries()))
    document = {
        "id": DOCUMENT_ID,
        "url": f"{DOCUMENTS_URL}{DOCUMENT_ID}/",
        "account": f"{API}/accounts/{segment}/",
        "type": "account_statement",
    }
    http.get(DOCUMENTS_URL, json={"next": None, "previous": None, "results": [document]})

    # WHEN the default account's documents are read
    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_documents()

    # THEN the read refuses the document as naming no account, with the document as its body
    error = raised.value
    assert (error.method, error.url, error.body) == ("GET", DOCUMENTS_URL, document)
    assert str(error).endswith(f"a document's account isn't an account URL; {ANSWER_CLAUSE}")

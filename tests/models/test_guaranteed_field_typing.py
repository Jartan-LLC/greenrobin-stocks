# pyright: reportUnnecessaryTypeIgnoreComment=true
"""A guaranteed id goes from one model into the next call with no cast, under pyright strict.

``make check`` runs pyright over this file. ``contract_of_quote`` hands a futures quote's
``instrument_id`` straight to ``get_futures_contract_by_id``, which takes a ``str``, with no
cast and no assert: were the field typed ``str | None`` again, pyright would fail on that
argument and on the ``assert_type``.
"""

from typing import assert_type

import pytest

from greenrobin_stocks import Client, FuturesContract
from tests.conftest import HttpMock
from tests.futures.fixtures.futures_payloads import (
    CONTRACT_ID,
    QUOTES_URL,
    contract,
    contract_by_id_url,
    item,
    quote,
    quotes_answer,
)
from tests.futures.support import sent_requests

pytestmark = pytest.mark.unit


def contract_of_quote(rh: Client, contract_id: str) -> FuturesContract:
    quote = rh.get_futures_quote_by_id(contract_id)
    assert_type(quote.instrument_id, str)
    return rh.get_futures_contract_by_id(quote.instrument_id)


def test_a_quotes_instrument_id_reads_its_contract(client: Client, http: HttpMock):
    http.get(QUOTES_URL, query={"ids": CONTRACT_ID}, json=quotes_answer(item(quote())))
    sent = contract()
    http.get(contract_by_id_url(CONTRACT_ID), query={}, json=sent)

    found = contract_of_quote(client, CONTRACT_ID)

    assert found.raw == sent
    assert sent_requests(http) == [("GET", QUOTES_URL), ("GET", contract_by_id_url(CONTRACT_ID))]

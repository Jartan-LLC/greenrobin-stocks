"""The ``Raises:`` sections of a two-request quote read and of the id-batch instrument routine.

``get_stock_quote_by_symbol``'s second request reads the quote by id, which Robinhood may refuse
with an error status. ``instruments_for_ids`` reads its batches through ``paginate``, which
refuses a page that isn't one, and builds each record, which refuses an unreadable value; the
holdings and watchlist authors build their own ``Raises:`` from it.
"""

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._market_data._lookups.instruments import instruments_for_ids
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_quote_by_symbol_names_a_refused_request(cls: type[Client] | type[AsyncClient]):
    assert RequestRefusedError in raised(cls.get_stock_quote_by_symbol)


def test_the_id_batch_routine_names_an_unexpected_answer_and_an_unreadable_field():
    assert {UnexpectedResponseError, UnreadableFieldError} <= raised(instruments_for_ids)

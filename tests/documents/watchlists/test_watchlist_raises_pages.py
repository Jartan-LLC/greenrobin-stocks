"""Every watchlist method's ``Raises:`` lists ``UnexpectedResponseError``.

The methods that read the lists page by page word the paging case as the document methods
do, so a reader comparing the two areas sees one contract for the same ``paginate`` failure.
``create_watchlist`` reads no page: its entry is the created outcome of its POST's reply.
"""

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.docstring_raises import entries

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]

# The document methods' sentence (``_account_documents/__init__.py``).
PAGING = "A page isn't a page of results, or links off Robinhood's hosts"

# What each list reader's entry says was sent when the page fails: the reads send no write,
# the edits post nothing, rename changes nothing and delete deletes nothing.
PAGE_READERS: dict[str, str | None] = {
    "get_all_watchlists": None,
    "get_watchlist_by_name": None,
    "get_option_watchlist_by_name": None,
    "post_symbols_to_watchlist": "nothing is posted",
    "delete_symbols_from_watchlist": "nothing is posted",
    "rename_watchlist": "nothing is changed",
    "delete_watchlist": "nothing is deleted",
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", list(PAGE_READERS))
def test_each_list_reader_names_the_paging_failure(cls: type, name: str):
    entry = entries(getattr(cls, name))["UnexpectedResponseError"]

    assert PAGING in entry
    outcome = PAGE_READERS[name]
    if outcome is not None:
        assert outcome in entry.partition(PAGING)[2]


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_addition_also_names_the_quotes_read(cls: type[Client | AsyncClient]):
    entry = entries(cls.post_symbols_to_watchlist)["UnexpectedResponseError"]

    assert "quotes" in entry
    assert "one to one" in entry


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_create_names_its_created_outcome_and_no_page(cls: type[Client | AsyncClient]):
    entry = entries(cls.create_watchlist)["UnexpectedResponseError"]

    assert "may have been created" in entry
    assert PAGING not in entry

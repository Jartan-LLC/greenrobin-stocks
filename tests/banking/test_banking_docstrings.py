"""The banking docstrings state what the calls raise, on both clients.

Each bank and activity read names ``UnexpectedResponseError``: the paged ones for a page that
isn't a page of results or links off Robinhood's hosts, ``get_bank_account_info`` for an
answer that isn't JSON; the read cases no other banking test covers are run here.
``unlink_bank_account`` names it for its success reply. A deposit or withdrawal states its
success-reply case once, in ``UnexpectedResponseError``, while ``RequestFailedError`` keeps the
note that the transfer may have been made. The internal ``unlink`` routine names its bank-id
checks.
"""

from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, UnexpectedResponseError
from greenrobin_stocks._banking._transfers import routines
from tests.banking.activity import support as activity
from tests.banking.bank_reads import support as bank_reads
from tests.banking.transfers.support import TRANSFER_NAMES
from tests.conftest import HttpMock
from tests.docstring_raises import entries

pytestmark = pytest.mark.unit

CLASSES = [Client, AsyncClient]
# Every read that goes through the paged read, by method name.
PAGED_READS = [
    "get_linked_bank_accounts",
    "get_bank_transfers",
    "get_unified_transfers",
    *activity.READ_NAMES,
]
# Each paged read, called as its first page's URL is registered: case id, name, kwargs, URL.
PAGED_CALLS: list[tuple[str, str, dict[str, Any], str]] = [
    *((case, name, kwargs, url) for case, name, kwargs, url, _ in bank_reads.LISTS),
    *((name, name, {}, url) for name, url, _ in activity.READS),
]
OFF_HOST_LINK = "https://example.com/next/?cursor=synthetic"
# The success-reply statement a deposit or withdrawal makes once, in UnexpectedResponseError.
SUCCESS_REPLY_CASES = ["isn't a JSON object", "has no id", "with no body"]
# Its pieces, none of which the RequestFailedError entry may repeat.
REPEATED_PIECES = ["JSON object", "no id", "no ``id``", "no body", "can't read"]


def unexpected_entry(cls: type, name: str) -> str:
    """The ``UnexpectedResponseError`` entry of ``cls.name``'s Raises section."""
    found = entries(getattr(cls, name))
    assert "UnexpectedResponseError" in found, f"{cls.__name__}.{name}"
    return found["UnexpectedResponseError"]


# The reads


@pytest.mark.parametrize("name", PAGED_READS)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_paged_read_names_the_page_case(cls: type, name: str):
    entry = unexpected_entry(cls, name)

    assert "isn't a page of results" in entry
    assert "links off Robinhood's hosts" in entry


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_details_read_names_an_answer_that_isnt_json(cls: type):
    entry = unexpected_entry(cls, "get_bank_account_info")

    assert "isn't JSON" in entry
    assert "page" not in entry


@pytest.mark.parametrize(
    ("name", "kwargs", "url"),
    [(name, kwargs, url) for _, name, kwargs, url in PAGED_CALLS],
    ids=[case for case, *_ in PAGED_CALLS],
)
def test_a_first_page_linking_off_robinhoods_hosts_raises_after_one_get(
    client: Client, http: HttpMock, name: str, kwargs: dict[str, Any], url: str
):
    page: dict[str, Any] = {"next": OFF_HOST_LINK, "previous": None, "results": []}
    http.get(url, json=page)
    method: Any = getattr(client, name)

    with pytest.raises(UnexpectedResponseError) as raised:
        method(**kwargs)

    assert (raised.value.method, raised.value.url, raised.value.body) == ("GET", url, page)
    assert len(http.calls) == 1
    assert str(http.calls[0].request.url) == url


def test_a_details_answer_that_isnt_json_raises(client: Client, http: HttpMock):
    url = bank_reads.info_url(bank_reads.RELATIONSHIP_ID)
    http.get(url, body=b"<html>synthetic</html>", headers={"Content-Type": "text/html"})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_bank_account_info(bank_reads.RELATIONSHIP_ID)

    assert raised.value.body == "<html>synthetic</html>"
    bank_reads.only_get(http, url)


# The transfers and unlinking


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_unlinking_names_the_success_reply_case(cls: type):
    entry = unexpected_entry(cls, "unlink_bank_account")

    assert "isn't a JSON object" in entry
    assert "has no id" in entry
    assert "may have been unlinked" in entry


@pytest.mark.parametrize("name", TRANSFER_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_a_transfer_states_its_success_reply_case_once(cls: type, name: str):
    found = entries(getattr(cls, name))

    for case in SUCCESS_REPLY_CASES:
        assert case in found["UnexpectedResponseError"], case
    for piece in REPEATED_PIECES:
        assert piece not in found["RequestFailedError"], piece
    assert "may have been made" in found["RequestFailedError"]


@pytest.mark.parametrize("exception", ["TypeError", "ValueError"])
def test_the_unlink_routine_names_its_bank_id_checks(exception: str):
    assert "nothing is sent" in entries(routines.unlink)[exception]

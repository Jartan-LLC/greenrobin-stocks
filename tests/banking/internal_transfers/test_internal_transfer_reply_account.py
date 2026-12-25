"""An internal transfer whose create reply names another account raises once create is sent.

The transfer sends each side's transfer-account id as ``source.id`` and ``sink.id``. A create
reply whose ``source`` or ``sink`` names another account raises ``UnexpectedResponseError``: the
transfer may have been made, between accounts the caller didn't ask for. The message says so and
names no account. A reply naming the accounts asked for, in any letter case, or naming none,
returns its record as before.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, InternalTransfer, UnexpectedResponseError
from tests.banking.internal_transfers.support import (
    ALL_FIVE,
    CREATE_URL,
    FROM_ACCOUNT_ID,
    FROM_NUMBER,
    MAY_HAVE,
    TO_ACCOUNT_ID,
    TO_NUMBER,
    create_reply,
    notes,
    register,
    requests_sent,
    transfer,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

OTHER_ACCOUNT_ID = "tra-0000000000000009"
ANOTHER_ACCOUNT = (
    f"unexpected answer: POST {CREATE_URL}, status 200: the reply can't be read as an "
    f"InternalTransfer (it names an account other than the one asked for); {MAY_HAVE}; "
    f"{ANSWER_CLAUSE}"
)


def side(account_id: object) -> dict[str, Any]:
    return {"id": account_id, "type": "rhs"}


def sides(source: object, sink: object) -> dict[str, Any]:
    return {"source": source, "sink": sink}


ASKED = sides(side(FROM_ACCOUNT_ID), side(TO_ACCOUNT_ID))


@pytest.mark.parametrize(
    "names",
    [
        pytest.param(sides(side(OTHER_ACCOUNT_ID), side(TO_ACCOUNT_ID)), id="source"),
        pytest.param(sides(side(FROM_ACCOUNT_ID), side(OTHER_ACCOUNT_ID)), id="sink"),
        pytest.param(sides(side(TO_ACCOUNT_ID), side(FROM_ACCOUNT_ID)), id="swapped"),
        pytest.param({"source": side(OTHER_ACCOUNT_ID)}, id="source-without-sink"),
        pytest.param({"sink": side(OTHER_ACCOUNT_ID)}, id="sink-without-source"),
    ],
)
def test_a_reply_naming_another_account_raises_saying_the_transfer_may_have_been_made(
    client: Client, http: HttpMock, names: dict[str, Any]
):
    # GIVEN a create reply naming an account other than the one sent on that side
    reply = create_reply(**names)
    register(http, create=reply)

    # WHEN the transfer is sent
    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    # THEN it raises with the reply, says the transfer may have been made, and names no account
    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", CREATE_URL, 200, reply)
    assert str(error) == ANOTHER_ACCOUNT
    for value in (OTHER_ACCOUNT_ID, FROM_ACCOUNT_ID, TO_ACCOUNT_ID, FROM_NUMBER, TO_NUMBER):
        assert value not in str(error)
    assert error.__cause__ is None
    assert notes(error) == []
    assert requests_sent(http) == ALL_FIVE


@pytest.mark.parametrize(
    "names",
    [
        pytest.param(sides(side(5), side(TO_ACCOUNT_ID)), id="numeric-source-id"),
        pytest.param(sides(side(FROM_ACCOUNT_ID), side([TO_ACCOUNT_ID])), id="list-sink-id"),
        pytest.param(sides(FROM_ACCOUNT_ID, side(TO_ACCOUNT_ID)), id="string-source"),
        pytest.param(sides(side(FROM_ACCOUNT_ID), [side(TO_ACCOUNT_ID)]), id="list-sink"),
        pytest.param(sides(side(FROM_ACCOUNT_ID), 5), id="numeric-sink"),
    ],
)
def test_a_side_or_id_that_cant_be_read_raises_as_another_account(
    client: Client, http: HttpMock, names: dict[str, Any]
):
    reply = create_reply(**names)
    register(http, create=reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    assert (raised.value.status, raised.value.body) == (200, reply)
    assert str(raised.value) == ANOTHER_ACCOUNT
    assert requests_sent(http) == ALL_FIVE


@pytest.mark.parametrize(
    "names",
    [
        pytest.param({}, id="no-sides"),
        pytest.param(sides(None, None), id="null-sides"),
        pytest.param(sides(side(None), {}), id="sides-without-ids"),
        pytest.param(ASKED, id="the-accounts-asked-for"),
        pytest.param(
            sides(side(FROM_ACCOUNT_ID.upper()), side(TO_ACCOUNT_ID.upper())),
            id="the-accounts-asked-for-in-another-letter-case",
        ),
    ],
)
def test_a_reply_naming_the_accounts_asked_for_or_none_returns_its_record(
    client: Client, http: HttpMock, names: dict[str, Any]
):
    reply = create_reply(**names)
    register(http, create=reply)

    record = transfer(client, "1")

    assert isinstance(record, InternalTransfer)
    assert record.raw == reply
    assert requests_sent(http) == ALL_FIVE

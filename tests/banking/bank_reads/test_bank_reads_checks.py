"""Refused inputs: a bank id or a direction the reads can't send (AC-001-4c, AC-002-2, 2b).

Each refusal raises before anything is sent and logs nothing. A ``ValueError``'s message is
the fixed constant, so it can't hold the value given; the equality is the proof, since a
substring check would misfire on ``"receive"``, which the fixed message contains. A
``TypeError`` for a bank id names the parameter and the type only. Nothing is chained.
"""

import logging
from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.banking.bank_reads.support import (
    BANK_ID_MESSAGE,
    DIRECTION_MESSAGE,
    RELATIONSHIP_URL,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

REFUSED_BANK_IDS = ["", RELATIONSHIP_URL, "../transfers", "ab/cd", "ab?x=1", "ab cd", "%2F", "ab\n"]
REFUSED_DIRECTIONS: list[object] = ["", "RECEIVED", "receive", "deposit", "withdraw", 1, True, []]


def assert_refused_quietly(
    error: BaseException, http: HttpMock, caplog: pytest.LogCaptureFixture
) -> None:
    """A refusal sent nothing, logged nothing and chains nothing."""
    assert http.calls == []
    assert [r for r in caplog.records if r.name.startswith("greenrobin_stocks")] == []
    assert error.__cause__ is None
    assert error.__context__ is None


@pytest.fixture(autouse=True)
def watch_logs(caplog: pytest.LogCaptureFixture) -> None:
    """Capture every record of the package, from DEBUG up."""
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")


# AC-001-4c


@pytest.mark.parametrize("bank_id", REFUSED_BANK_IDS)
def test_a_malformed_bank_id_is_refused_with_the_fixed_message(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, bank_id: str
):
    with pytest.raises(ValueError) as caught:  # noqa: PT011 -- the message is compared whole
        client.get_bank_account_info(bank_id)

    assert caught.value.args == (BANK_ID_MESSAGE,)
    assert str(caught.value) == BANK_ID_MESSAGE
    assert_refused_quietly(caught.value, http, caplog)


@pytest.mark.parametrize(("bank_id", "type_name"), [(None, "NoneType"), (7, "int")])
def test_a_bank_id_that_is_not_a_str_is_refused_naming_the_type_only(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    bank_id: object,
    type_name: str,
):
    with pytest.raises(TypeError) as caught:
        client.get_bank_account_info(bank_id)  # pyright: ignore[reportArgumentType]

    assert caught.value.args == (f"bank_id must be a str, not {type_name}",)
    assert_refused_quietly(caught.value, http, caplog)


# AC-002-2


@pytest.mark.parametrize("direction", REFUSED_DIRECTIONS, ids=repr)
def test_a_direction_other_than_none_or_received_is_refused_with_the_fixed_message(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, direction: object
):
    with pytest.raises(ValueError) as caught:  # noqa: PT011 -- the message is compared whole
        client.get_bank_transfers(direction=direction)  # pyright: ignore[reportArgumentType]

    assert caught.value.args == (DIRECTION_MESSAGE,)
    assert str(caught.value) == DIRECTION_MESSAGE
    assert_refused_quietly(caught.value, http, caplog)


# AC-002-2b


def test_a_direction_passed_by_position_is_refused(client: Client, http: HttpMock):
    method: Any = client.get_bank_transfers

    with pytest.raises(TypeError):
        method("received")

    assert http.calls == []

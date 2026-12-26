"""Refused inputs: a bank id or a direction the reads can't send.

Each refusal raises before anything is sent and logs nothing. A bank id's ``ValueError`` is a
fixed message that never holds the value given; a direction's shows the value. Both are
compared whole, since a substring check would misfire on ``"receive"``, which the direction
message's rule contains. A ``TypeError`` for a bank id names the parameter and the type only.
Nothing is chained.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.banking.bank_reads.support import (
    BANK_ID_MESSAGE,
    RELATIONSHIP_URL,
    direction_message,
)
from tests.banking.support import assert_refused_quietly, watch_logs
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

REFUSED_BANK_IDS = ["", RELATIONSHIP_URL, "../transfers", "ab/cd", "ab?x=1", "ab cd", "%2F", "ab\n"]
REFUSED_DIRECTIONS = ["", "RECEIVED", "receive", "deposit", "withdraw"]


class _ShownAsReceived(str):
    """A ``str`` whose own ``__repr__`` gives other text than its value."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "'received'"


@pytest.fixture(autouse=True)
def logs_watched(caplog: pytest.LogCaptureFixture) -> None:
    """Capture every record of the package, from DEBUG up."""
    watch_logs(caplog)


@pytest.mark.parametrize("bank_id", REFUSED_BANK_IDS)
def test_a_malformed_bank_id_is_refused_without_showing_it(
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


def test_a_refused_bank_id_shows_no_part_of_a_bank_account_number(client: Client, http: HttpMock):
    with pytest.raises(ValueError) as caught:  # noqa: PT011 -- the message is searched below
        client.get_bank_account_info("1234 5678")

    assert "1234" not in str(caught.value)
    assert "5678" not in str(caught.value)
    assert http.calls == []


@pytest.mark.parametrize("direction", REFUSED_DIRECTIONS, ids=repr)
def test_a_direction_other_than_none_or_received_is_refused_showing_it(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, direction: str
):
    with pytest.raises(ValueError) as caught:  # noqa: PT011 -- the message is compared whole
        client.get_bank_transfers(direction=direction)  # pyright: ignore[reportArgumentType]

    assert caught.value.args == (direction_message(direction),)
    assert str(caught.value) == direction_message(direction)
    assert_refused_quietly(caught.value, http, caplog)


def test_a_refused_str_subclass_direction_is_shown_by_its_value_not_its_repr(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    with pytest.raises(ValueError) as caught:  # noqa: PT011 -- the message is compared whole
        client.get_bank_transfers(direction=_ShownAsReceived("deposit"))  # pyright: ignore[reportArgumentType]

    assert caught.value.args == (direction_message("deposit"),)
    assert_refused_quietly(caught.value, http, caplog)


def test_a_direction_passed_by_position_is_refused(client: Client, http: HttpMock):
    method: Any = client.get_bank_transfers

    with pytest.raises(TypeError):
        method("received")

    assert http.calls == []

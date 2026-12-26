"""A listed chain's ``symbol``, read alone from the chain's record.

``_chain_symbol`` reads only ``symbol``, so a refusal names ``OptionChain.symbol`` even when
another field of the record can't be read, and that other field never stops a readable
symbol.
"""

import re
from typing import Any

import pytest

from greenrobin_stocks import UnreadableFieldError
from greenrobin_stocks._options._lookups.indexes import _chain_symbol
from greenrobin_stocks._request import IncompleteResponseError
from tests.options.index.payloads import CHAIN_A, chain_record
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

SUBJECT = f"SPX chain {CHAIN_A}"


def test_a_symbol_that_isnt_a_string_is_named_though_the_id_before_it_is_unreadable():
    with pytest.raises(
        UnreadableFieldError,
        match=rf"^OptionChain\.symbol: expected a string; {re.escape(ANSWER_CLAUSE)}$",
    ):
        _chain_symbol({"id": "not-a-uuid", "symbol": 5}, subject=SUBJECT)


def test_a_readable_symbol_reads_though_another_field_is_unreadable():
    record: dict[str, Any] = {**chain_record(CHAIN_A, "SPXW"), "id": "not-a-uuid"}

    assert _chain_symbol(record, subject=SUBJECT) == "SPXW"


@pytest.mark.parametrize(
    "record",
    [
        pytest.param({"id": CHAIN_A}, id="absent"),
        pytest.param({"id": CHAIN_A, "symbol": None}, id="null"),
        pytest.param({"id": CHAIN_A, "symbol": ""}, id="empty"),
    ],
)
def test_a_missing_symbol_raises_incomplete_response_error(record: dict[str, Any]):
    with pytest.raises(IncompleteResponseError) as raised:
        _chain_symbol(record, subject=SUBJECT)

    assert raised.value.field == "symbol"
    assert raised.value.subject == SUBJECT

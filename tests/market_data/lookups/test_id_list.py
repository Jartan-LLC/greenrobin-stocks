"""The one id-list reader: the two model fields that hold a list of Robinhood ids.

``NewsArticle.related_instruments`` and ``IndexRecord.tradable_chain_ids`` both read through
``id_list``, so a value either can't read names the ids it expects, and a valid list reads as
sent.
"""

from typing import Any

import pytest

from greenrobin_stocks import NewsArticle, UnreadableFieldError
from greenrobin_stocks._market_data import _shared
from greenrobin_stocks._market_data._company import models as company_models
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._options._lookups import indexes
from greenrobin_stocks._options._lookups.indexes import IndexRecord
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

# Made-up ids.
FIRST = "0b6f1a2c-3d4e-4f50-8a1b-2c3d4e5f6a7b"
SECOND = "9c8d7e6f-5a4b-4c3d-9e2f-1a0b9c8d7e6f"

FIELDS = [
    pytest.param(NewsArticle, "related_instruments", id="news"),
    pytest.param(IndexRecord, "tradable_chain_ids", id="index"),
]

REFUSED = [
    # Not a list: one id as a string, an object, a number.
    pytest.param(FIRST, id="a-str"),
    pytest.param({"id": FIRST}, id="an-object"),
    pytest.param({FIRST: SECOND}, id="an-object-keyed-by-ids"),
    pytest.param(5, id="a-number"),
    # A list holding an item that isn't a str.
    pytest.param([FIRST, 5], id="a-number-item"),
    pytest.param([None], id="a-null-item"),
    pytest.param([[FIRST]], id="a-list-item"),
    # A list holding a str that isn't an id.
    pytest.param([FIRST, "not-an-id"], id="a-word"),
    pytest.param([FIRST.replace("-", "")], id="no-hyphens"),
    pytest.param([f"{{{FIRST}}}"], id="braces"),
    pytest.param([""], id="an-empty-item"),
    pytest.param(["../" + FIRST[3:]], id="a-path-segment"),
]

READ = [
    pytest.param([FIRST, SECOND], id="two"),
    pytest.param([SECOND.upper(), FIRST], id="mixed-case"),
    pytest.param([FIRST, FIRST], id="listed-twice"),
    pytest.param([], id="empty"),
]


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize(("model", "field"), FIELDS)
def test_a_value_that_isnt_a_list_of_ids_names_what_it_expects(
    model: type[Model], field: str, value: Any
):
    with pytest.raises(UnreadableFieldError) as raised:
        build(model, {field: value})

    assert str(raised.value) == (
        f"{model.__name__}.{field}: expected a list of hyphenated UUIDs; {ANSWER_CLAUSE}"
    )


@pytest.mark.parametrize("value", READ)
@pytest.mark.parametrize(("model", "field"), FIELDS)
def test_a_list_of_ids_reads_as_sent(model: type[Model], field: str, value: list[str]):
    assert getattr(build(model, {field: list(value)}), field) == value


def test_both_fields_import_the_one_reader_and_the_old_converters_are_gone():
    assert company_models.id_list is _shared.id_list
    assert indexes.id_list is _shared.id_list
    assert not hasattr(company_models, "_instrument_ids")
    assert not hasattr(indexes, "read_chain_ids")

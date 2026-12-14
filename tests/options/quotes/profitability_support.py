"""Profitability replies and readers, shared by the profitability tests."""

from typing import Any

from greenrobin_stocks import QuotedOption
from tests.conftest import HttpMock
from tests.options.quotes.fixtures import (
    OPTION_ID,
    answer_instrument,
    answer_market_data,
    answer_search,
    batch,
    load,
)

FIXTURE = "find_options_by_specific_profitability"
DATE = {"expiration_dates": "2026-01-02"}


def committed_entry(**changes: Any) -> dict[str, Any]:
    record = load(FIXTURE, 5)["results"][0]
    record.update(changes)
    return record


def answer_committed(http: HttpMock, market: dict[str, Any], **filters: str) -> None:
    answer_instrument(http, json=load(FIXTURE))
    answer_search(http, load(FIXTURE, 3), **(filters or DATE))
    answer_market_data(http, [OPTION_ID], json=batch(market))


def ids_of(results: list[Any]) -> list[str | None]:
    return [r.option.id for r in results if isinstance(r, QuotedOption)]

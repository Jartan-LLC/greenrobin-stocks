"""The holdings tests' fixtures, synthetic variants and request helpers.

The fixtures are the captured ``build_holdings`` payloads, copied once: one position, the
portfolio and the three-account listing with the scrubbed account number replaced by
``700000001`` (``700000002`` and ``700000003`` for the listing's other two accounts); the
distinct instrument records in fixture order, active, unlisted and inactive, with their
symbols replaced by ``HD01`` and up, and the quotes, renamed alike, and fundamentals of the
non-inactive ones, each count (``volume`` and the like) written with six zero decimal
places, so it reads as the whole number the count rule requires; and the captured
``inactive_instruments`` 400 body. The instruments' ids, names, list dates
and Bloomberg ids are made up, the fundamentals' company details, share counts and volumes
invented, and every price scaled by a fixed factor per instrument. Each loader parses its
file afresh, so a case that edits its copy into a variant never changes another case's.

Every registration spells its query out, so a request with another query matches no reply
and fails the run.
"""

import copy
import json
from collections.abc import Iterable, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any

import httpx2

from greenrobin_stocks import Client, StockHolding
from tests.conftest import HttpMock
from tests.support import REMOVED, edited

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
ACCOUNTS = f"{API}/accounts/"
PORTFOLIOS = f"{API}/portfolios/"
POSITIONS = f"{API}/positions/"
INSTRUMENTS = f"{API}/instruments/"
QUOTES = f"{API}/quotes/"
FUNDAMENTALS = f"{API}/fundamentals/"
DIVIDENDS = f"{API}/dividends/"
LISTING_QUERY = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}
OPEN = {"nonzero": "true"}

# The listed accounts' numbers, in the copied listing's order; the first is the marked default.
A, B, C = NUMBERS = ("700000001", "700000002", "700000003")
COPIED_NUMBER = A

Request = tuple[str, str, dict[str, str]]
Record = dict[str, Any]


def load(name: str) -> Any:
    """A fresh parse of ``fixtures/<name>.json``."""
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@cache
def _cached(name: str) -> Any:
    return load(name)


def fresh(name: str) -> Any:
    """A fresh deep copy of ``fixtures/<name>.json``, read once per run."""
    return copy.deepcopy(_cached(name))


def renumbered(value: Any, number: str) -> Any:
    """``value`` with the copied account number replaced by ``number`` in every string."""
    if isinstance(value, str):
        return value.replace(COPIED_NUMBER, number)
    if isinstance(value, list):
        return [renumbered(item, number) for item in value]  # pyright: ignore[reportUnknownVariableType] -- a JSON list holds untyped items
    if isinstance(value, dict):
        return {key: renumbered(item, number) for key, item in value.items()}  # pyright: ignore[reportUnknownVariableType] -- a JSON object holds untyped values
    return value


def account_url(number: str) -> str:
    return f"{ACCOUNTS}{number}/"


def portfolio_url(number: str) -> str:
    return f"{PORTFOLIOS}{number}/"


# The account listing and the portfolio


def accounts() -> list[Record]:
    """The copied listing's three accounts, ``A`` marked as the default."""
    return fresh("accounts")["results"]


def account(number: str) -> Record:
    """The listed account numbered ``number``."""
    [entry] = [entry for entry in accounts() if entry["account_number"] == number]
    return entry


def default_last() -> list[Record]:
    """The three accounts reordered so the marked default, ``A``, is listed last."""
    first, *rest = accounts()
    return [*rest, first]


def marked(*markers: object) -> list[Record]:
    """The three accounts with ``is_default`` set to ``markers``, in listed order."""
    return [
        edited(entry, is_default=marker) for entry, marker in zip(accounts(), markers, strict=True)
    ]


def portfolio(number: str = A, **fields: object) -> Record:
    """The copied portfolio record, renumbered to ``number``'s account, with ``fields`` set."""
    return edited(renumbered(fresh("portfolio"), number), **fields)


# Instruments, quotes and fundamentals


def instruments() -> list[Record]:
    """The copied instrument records, in fixture order."""
    return fresh("instruments")


def by_state(state: str) -> list[Record]:
    """The copied instrument records whose ``state`` is ``state``, in fixture order."""
    return [record for record in instruments() if record["state"] == state]


def synthetic_record(index: int) -> Record:
    """An active instrument record beyond the copied ones, in their shape: id, URL, symbol new."""
    record = by_state("active")[0]
    instrument_id = f"{index:08x}-0000-4000-8000-00000000abcd"
    return edited(
        record,
        id=instrument_id,
        url=f"{INSTRUMENTS}{instrument_id}/",
        symbol=f"HX{index:02d}",
    )


def records_for(count: int) -> list[Record]:
    """``count`` distinct non-inactive records: the copied active and unlisted ones, then synthetic."""
    copied = [record for record in instruments() if record["state"] != "inactive"]
    extra = [synthetic_record(index) for index in range(1, max(count - len(copied), 0) + 1)]
    return [*copied, *extra][:count]


def quote_for(record: Record) -> Record:
    """The quote item of ``record``'s instrument: the copied one, else one in its shape."""
    for item in fresh("quotes"):
        if item["instrument_id"] == record["id"]:
            return item
    return edited(
        fresh("quotes")[0],
        symbol=record["symbol"],
        instrument_id=record["id"],
        instrument=record["url"],
    )


def fundamentals_for(record: Record) -> Record:
    """The fundamentals item of ``record``'s instrument: the copied one, else one in its shape."""
    for item in fresh("fundamentals"):
        if item["instrument"] == record["url"]:
            return item
    return edited(fresh("fundamentals")[0], instrument=record["url"])


def inactive_400() -> Record:
    """The captured 400 body Robinhood sends when every symbol asked is inactive."""
    return fresh("inactive_400")


# Positions


def position(record: Record, number: str = A, **fields: object) -> Record:
    """A copy of the captured position of ``number``'s account, over ``record``'s instrument."""
    entry = renumbered(fresh("position"), number)
    entry["instrument"] = record["url"]
    entry["instrument_id"] = record["id"]
    entry["symbol"] = record["symbol"]
    entry["url"] = f"{POSITIONS}{number}/{record['id']}/"
    return edited(entry, **fields)


def positions(records: Iterable[Record], number: str = A) -> list[Record]:
    """One copied position of ``number``'s account per record, in order."""
    return [position(record, number) for record in records]


# The answers' shapes


def page(items: Sequence[Record | None], link: str | None = None) -> dict[str, Any]:
    """A page of ``items`` in the captured shape."""
    return {"next": link, "previous": None, "results": list(items)}


def link(url: str, **query: str) -> str:
    """The second page's link of a read of ``url``: HTTPS on Robinhood's host, with ``query``."""
    return str(httpx2.URL(url, params={**query, "cursor": "page2"}))


def answer_listing(http: HttpMock, entries: Sequence[Record]) -> None:
    http.get(ACCOUNTS, query=LISTING_QUERY, json=page(entries))


def positions_query(number: str) -> dict[str, str]:
    return {**OPEN, "account_number": number}


def answer_positions(http: HttpMock, number: str, *pages: Sequence[Record]) -> None:
    """Register ``number``'s open positions on ``pages``: each page links the next one."""
    query = positions_query(number)
    first, *rest = pages or ([],)
    second = link(POSITIONS, **query)
    http.get(POSITIONS, query=query, json=page(first, second if rest else None))
    for later in rest:
        http.get(POSITIONS, query={**query, "cursor": "page2"}, json=page(later))


def answer_portfolio(http: HttpMock, number: str, record: Record | None = None) -> None:
    http.get(portfolio_url(number), query={}, json=portfolio(number) if record is None else record)


def distinct(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def ids_query(ids: Iterable[str]) -> dict[str, str]:
    return {"ids": ",".join(distinct(ids))}


def symbols_query(symbols: Iterable[str]) -> dict[str, str]:
    return {"symbols": ",".join(symbols)}


def instrument_items(
    records: Sequence[Record], *, null_inactive: bool = True
) -> list[Record | None]:
    """The instruments answer's items for ``records``' distinct ids, in order.

    An inactive instrument is a ``null`` item, or, with ``null_inactive=False``, its record.
    """
    seen: dict[str, Record | None] = {}
    for record in records:
        inactive = record["state"] == "inactive"
        seen.setdefault(record["id"], None if inactive and null_inactive else record)
    return list(seen.values())


def answer_instruments(
    http: HttpMock,
    records: Sequence[Record],
    *,
    null_inactive: bool = True,
    split: int | None = None,
) -> None:
    """Register the instruments read of ``records``' ids: one page, or two split at ``split``."""
    query = ids_query(record["id"] for record in records)
    items = instrument_items(records, null_inactive=null_inactive)
    if split is None:
        http.get(INSTRUMENTS, query=query, json=page(items))
        return
    http.get(INSTRUMENTS, query=query, json=page(items[:split], link(INSTRUMENTS, **query)))
    http.get(INSTRUMENTS, query={**query, "cursor": "page2"}, json=page(items[split:]))


def asked(records: Sequence[Record]) -> list[Record]:
    """The distinct non-inactive records with a usable symbol, first seen first: those asked for.

    A usable symbol isn't blank and holds no comma.
    """
    found: dict[str, Record] = {}
    for record in records:
        symbol = record.get("symbol") or ""
        if record["state"] != "inactive" and symbol.strip() and "," not in symbol:
            found.setdefault(record["symbol"].upper(), record)
    return list(found.values())


def symbols_of(records: Sequence[Record]) -> list[str]:
    """The symbols sent for ``records``: the distinct non-inactive ones, in order."""
    return [record["symbol"].upper() for record in asked(records)]


def answer_quotes(
    http: HttpMock, records: Sequence[Record], items: Sequence[Record | None] | None = None
) -> None:
    """Register the quotes read of ``records``' symbols, ``items`` or each one's quote."""
    sent = asked(records)
    answer = [quote_for(record) for record in sent] if items is None else items
    http.get(QUOTES, query=symbols_query(symbols_of(sent)), json=page(answer))


def answer_fundamentals(
    http: HttpMock, records: Sequence[Record], items: Sequence[Record | None] | None = None
) -> None:
    """Register the fundamentals read of ``records``' symbols, ``items`` or each one's record."""
    sent = asked(records)
    answer = [fundamentals_for(record) for record in sent] if items is None else items
    answer_body = page(answer)
    del answer_body["next"], answer_body["previous"]
    http.get(FUNDAMENTALS, query=symbols_query(symbols_of(sent)), json=answer_body)


def answer_market(http: HttpMock, records: Sequence[Record], *, null_inactive: bool = True) -> None:
    """Register the instruments, quotes and fundamentals reads of ``records``' positions."""
    answer_instruments(http, records, null_inactive=null_inactive)
    if asked(records):
        answer_quotes(http, records)
        answer_fundamentals(http, records)


def answer_account(
    http: HttpMock,
    number: str,
    records: Sequence[Record],
    *,
    split: int | None = None,
) -> None:
    """Register ``number``'s positions over ``records``, its portfolio and the market reads."""
    held = positions(records, number)
    answer_positions(http, number, *([held] if split is None else [held[:split], held[split:]]))
    if records:
        answer_portfolio(http, number)
        answer_market(http, records)


# What was sent


def sent(http: HttpMock) -> list[Request]:
    """Each request as (method, URL without its query, query parameters), in order."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


def get(url: str, **query: str) -> Request:
    return ("GET", url, query)


def assert_no_error_reply(http: HttpMock) -> None:
    """Every reply the mock served was a response with a status below 400."""
    for call in http.calls:
        assert isinstance(call.response, httpx2.Response), call.request.url
        assert call.response.status_code < 400, call.request.url


LISTING = get(ACCOUNTS, **LISTING_QUERY)


def positions_reads(number: str, pages: int = 1) -> list[Request]:
    query = positions_query(number)
    later = [get(POSITIONS, **query, cursor="page2")] if pages > 1 else []
    return [get(POSITIONS, **query), *later]


def portfolio_read(number: str) -> Request:
    return get(portfolio_url(number))


def instruments_read(records: Sequence[Record]) -> Request:
    return get(INSTRUMENTS, **ids_query(record["id"] for record in records))


def quotes_read(records: Sequence[Record]) -> Request:
    return get(QUOTES, **symbols_query(symbols_of(records)))


def fundamentals_read(records: Sequence[Record]) -> Request:
    return get(FUNDAMENTALS, **symbols_query(symbols_of(records)))


def market_reads(records: Sequence[Record]) -> list[Request]:
    """The instruments, quotes and fundamentals requests holdings send for ``records``."""
    reads = [instruments_read(records)]
    if asked(records):
        reads += [quotes_read(records), fundamentals_read(records)]
    return reads


def dividend(record: Record, number: str, amount: str = "0.10", rate: str = "0.05") -> Record:
    """A paid dividend of ``number``'s account on ``record``'s instrument, in a dividend's shape."""
    return {
        "id": "11111111-2222-4333-8444-555555555555",
        "url": f"{DIVIDENDS}11111111-2222-4333-8444-555555555555/",
        "account": account_url(number),
        "instrument": record["url"],
        "amount": amount,
        "rate": rate,
        "position": "1.00000000",
        "withholding": "0.00",
        "record_date": "2026-01-02",
        "payable_date": "2026-01-09",
        "paid_at": "2026-01-09T03:04:05.000000Z",
        "state": "paid",
        "drip_enabled": False,
        "nra_withholding": "0",
    }


def answer_dividends(http: HttpMock, number: str, entries: Sequence[Record]) -> None:
    """Register ``number``'s dividends read, filtered to it, answering ``entries``."""
    http.get(DIVIDENDS, query={"account_numbers": number}, json=page(entries))


def dividends_read(number: str) -> Request:
    return get(DIVIDENDS, account_numbers=number)


RECORD = by_state("active")[0]
# The formula case's figures, field by field.
POSITION = {"quantity": "2", "average_buy_price": "4.00", "intraday_average_buy_price": "5.00"}
PORTFOLIO = {"equity": "1200.00", "extended_hours_equity": "1000.00"}
ACCOUNT = {"cash": "150.00", "uncleared_deposits": "50.00"}


def one_holding(  # noqa: PLR0913 -- the client and mock, then the case's figures by record
    client: Client,
    http: HttpMock,
    *,
    position_fields: Mapping[str, object],
    portfolio_fields: Mapping[str, object],
    account_fields: Mapping[str, object],
    price: str = "5.00",
) -> StockHolding:
    """``build_holdings`` of ``A`` holding one position over ``RECORD``, priced at ``price``."""
    answer_listing(http, [edited(account(A), **account_fields)])
    answer_positions(http, A, [position(RECORD, A, **position_fields)])
    answer_portfolio(http, A, portfolio(A, **portfolio_fields))
    answer_instruments(http, [RECORD])
    quote = edited(
        quote_for(RECORD),
        last_trade_price=price,
        last_extended_hours_trade_price=None,
        last_non_reg_trade_price=None,
    )
    answer_quotes(http, [RECORD], [quote])
    answer_fundamentals(http, [RECORD], [edited(fundamentals_for(RECORD), pe_ratio=REMOVED)])
    [result] = client.build_holdings().values()
    return result

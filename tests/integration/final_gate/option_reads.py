"""The final gate's read-only option checks.

They cover market-data batches, a finder, an index chain and a filter.

Each check sends GETs only, which the gate passes with no approval screen, and returns its
step line's outcome in names, counts and statuses: never an account number, an id, a price
or any other value from an answer. The market-data check finds every option of the XSP
contract's expiration and type, enough of them to cross the library's market-data batch;
the finder check asks for the contract's strike and type and counts the results off
either; the chain check reads the index's chain through its ``indexes/`` record. The filter
check reads ``options/orders/`` with a raw GET twice, its ``account_numbers`` blank and
then naming two of the login's accounts, which the library's own methods refuse to send,
and then the gate account's history through ``get_all_option_orders``, whose model refuses
an id that isn't a UUID. A read that raises out of a check is its caller's to word.
"""

import datetime
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, cast

from greenrobin_stocks import (
    Client,
    NoTradableChain,
    OptionInstrument,
    QuotedOption,
    RequestRefusedError,
    UnknownSymbol,
)
from greenrobin_stocks._core import run_sync
from greenrobin_stocks._option_orders._history.vocabulary import OPTION_ORDERS_URL
from greenrobin_stocks._options._quotes.batch import MARKET_DATA_BATCH
from greenrobin_stocks._request import request
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.output import error_kind
from tests.integration.report import counted

UNKNOWN_SYMBOL: Final = "symbol unknown"
NO_TRADABLE_CHAIN: Final = "no tradable chain"
FEWER_THAN_TWO: Final = "skipped, fewer than two accounts"


@dataclass(frozen=True)
class Contract:
    """An option's contract, as the by-contract order methods and the finders take it.

    Attributes:
        symbol: The symbol of its chain.
        expiration_date: Its expiration date, ``YYYY-MM-DD``.
        strike: Its strike price.
        option_type: ``call`` or ``put``.
    """

    symbol: str
    expiration_date: str
    strike: Decimal
    option_type: Literal["call", "put"]


def contract_of(instrument: OptionInstrument) -> Contract | None:
    """Read an option's contract from its record.

    Args:
        instrument: The option's record, read by its id.

    Returns:
        Its contract, the strike without the record's trailing zeros (``600`` for
        ``600.0000``), as the searches then send it; ``None`` when the record lacks its chain
        symbol, expiration date or strike, or its type is neither ``call`` nor ``put``.
    """
    expires: datetime.date | None = instrument.expiration_date
    symbol, strike, option_type = (
        instrument.chain_symbol,
        instrument.strike_price,
        instrument.type,
    )
    if symbol is None or expires is None or strike is None or option_type not in ("call", "put"):
        return None
    plain = Decimal(format(strike.normalize(), "f"))
    return Contract(symbol, expires.isoformat(), plain, option_type)


def market_data_batches(client: Client, contract: Contract) -> str:
    """Find every option of the contract's expiration and type, with its market data.

    Args:
        client: The gate's client.
        contract: The XSP contract.

    Returns:
        ``<n> options in <b> market-data requests``, ``b`` the batches the library sends,
        then ``, batch size not crossed`` when ``n`` fits in one batch; ``symbol unknown``
        when Robinhood doesn't know the symbol; ``no tradable chain`` when the symbol has none.
    """
    found = client.find_options_by_expiration(
        contract.symbol,
        contract.expiration_date,
        option_type=contract.option_type,
    )
    options = _quoted(found)
    if isinstance(options, str):
        return options
    batches = -(-len(options) // MARKET_DATA_BATCH)
    requests = counted(batches, "market-data request", "market-data requests")
    outcome = f"{counted(len(options), 'option', 'options')} in {requests}"
    if len(options) <= MARKET_DATA_BATCH:
        outcome += ", batch size not crossed"
    return outcome


def finder_by_strike(client: Client, contract: Contract) -> str:
    """Find the options of the contract's strike and type, and count those off either.

    Args:
        client: The gate's client.
        contract: The XSP contract.

    Returns:
        ``<n> options, <k> off the strike or type``; ``symbol unknown`` when Robinhood
        doesn't know the symbol; ``no tradable chain`` when the symbol has none.
    """
    found = client.find_options_by_strike(
        contract.symbol,
        contract.strike,
        option_type=contract.option_type,
    )
    options = _quoted(found)
    if isinstance(options, str):
        return options
    off = sum(
        1
        for result in options
        if result.option.strike_price != contract.strike
        or result.option.type != contract.option_type
    )
    return f"{counted(len(options), 'option', 'options')}, {off} off the strike or type"


def index_chain(client: Client, contract: Contract) -> str:
    """Read the contract's index chain through the index's ``indexes/`` record.

    Args:
        client: The gate's client.
        contract: The XSP contract, whose symbol names the index.

    Returns:
        ``<chain symbol> chain, <n> expiration dates``, ``no symbol`` in place of a chain
        symbol the answer lacks.
    """
    chain = client.get_chains(contract.symbol)
    dates = counted(len(chain.expiration_dates or []), "expiration date", "expiration dates")
    return f"{chain.symbol or 'no symbol'} chain, {dates}"


def order_account_filter(client: Client, account_numbers: Sequence[str]) -> str:
    """Read the option orders with ``account_numbers`` blank, then naming two, then the gate's.

    Each part is worded alone, so a part that fails or is refused leaves the others read.

    Args:
        client: The gate's client.
        account_numbers: The login's account numbers, the gate account's first.

    Returns:
        ``blank: <part>; two named: <part>; history: <n> orders``. A raw read's part is
        ``<n> orders of <k> accounts`` from its answer's first page, the two named ones'
        followed by ``, <m> of other accounts``; ``refused, status <n>`` when Robinhood
        refused it. A part that raised anything else is ``<class name>, <status>``.
    """
    blank = _part(lambda: _orders_page(client, "", ()))
    if len(account_numbers) < 2:
        named = FEWER_THAN_TWO
    else:
        two = tuple(account_numbers[:2])
        named = _part(lambda: _orders_page(client, ",".join(two), two))
    history = _part(
        lambda: counted(
            len(client.get_all_option_orders(account_number=account_numbers[0])), "order", "orders"
        )
    )
    return f"blank: {blank}; two named: {named}; history: {history}"


def _orders_page(client: Client, numbers: str, named: Sequence[str]) -> str:
    try:
        answer = run_sync(
            client._state,
            request(client._state, "GET", OPTION_ORDERS_URL, params={"account_numbers": numbers}),
        )
    except RequestRefusedError as exc:
        return f"refused, status {exc.status}"
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        return "no results list"
    owners = [
        cast("dict[str, object]", item).get("account_number")
        for item in results
        if isinstance(item, dict)
    ]
    accounts = len(set(owners))
    orders = counted(len(results), "order", "orders")
    outcome = f"{orders} of {counted(accounts, 'account', 'accounts')}"
    if named:
        others = sum(1 for owner in owners if owner not in named)
        outcome += f", {others} of other accounts"
    return outcome


def _part(read: Callable[[], str]) -> str:
    return attempt(read, error_kind)


def _quoted(
    found: Sequence[QuotedOption | UnknownSymbol | NoTradableChain],
) -> list[QuotedOption] | str:
    if any(isinstance(result, UnknownSymbol) for result in found):
        return UNKNOWN_SYMBOL
    if any(isinstance(result, NoTradableChain) for result in found):
        return NO_TRADABLE_CHAIN
    return [result for result in found if isinstance(result, QuotedOption)]

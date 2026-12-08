"""The final-gate tool's picks: the instrument of each role the owner didn't name.

A stock role takes :data:`DEFAULT_STOCK` and the crypto pair :data:`DEFAULT_CRYPTO_PAIR`,
with no read. An option role is picked with GETs only: the chain's nearest expiration at
least :data:`DAYS_OUT` days away, then, among that expiration's calls out of the money (a
delta below :data:`OUT_OF_THE_MONEY_DELTA`) whose bid is at least :data:`MIN_BID` and whose
cost at the ask is at most :data:`COST_CAP`, the one furthest from the money. The bid floor
keeps half the bid, the buy limit's price, several ticks above zero; the cap keeps the cost
of a fill small. The debit spread's second leg is the nearest strike further out on the
bought leg's expiration and type whose quote leaves the spread a price, so its bid, the
bought leg's bid less the sold leg's ask, is positive and its half at least one cent. The
SPX spreads, the on-tick control and the spread off the tick, share two calls of SPX's own
chain (:data:`OFF_TICK_SERIES`), at its nearest expiration at least :data:`DAYS_OUT` days away,
tradable on both of Robinhood's tradability fields: the narrowest strike gap whose spread
prices off and above the legs' and the chain's multi-leg tick at a cost of at most
:data:`COST_CAP`. Each spread's legs must also price with each leg's quote moved against the
spread by its own bid-ask width (``adverse_spread_quote``), so the price the step computes from
the quotes it reads again holds. When no call of that series is tradable and one of SPXW's is,
the legs come from SPXW, still under the ``SPX`` symbol. An option with no market data yet is
never picked, and a spread whose bought leg has none has no sold leg.

Whether the thresholds have been checked against a real chain is in the final-gate run
sheet. A role no contract meets is picked as none, with the reason, and the run skips the
steps that need it.
"""

import bisect
import datetime
import heapq
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, NamedTuple, TypeVar

from greenrobin_stocks import (
    Client,
    FullLoginRequiredError,
    OptionInstrument,
    OptionTickSchedule,
    QuotedOption,
)
from tests.integration.final_gate.option_reads import Contract, contract_of
from tests.integration.final_gate.output import error_kind
from tests.integration.final_gate.safeguards import (
    TRADABLE,
    Quote,
    adverse_spread_quote,
    most_option,
    off_tick_spread_price,
    spread_price,
    spread_quote,
)

_T = TypeVar("_T")

DEFAULT_STOCK: Final = "SPY"
"""The stock of the stock roles: a large, heavily traded fund."""

DEFAULT_CRYPTO_PAIR: Final = "BTC"
"""The crypto pair of the crypto role."""

DAYS_OUT: Final = 7
"""The fewest calendar days from today to a picked option's expiration."""

MIN_BID: Final = Decimal("0.20")
"""The lowest bid a picked option may have."""

COST_CAP: Final = Decimal(100)
"""The most, in dollars, one picked contract may cost at its ask, multiplier included."""

OUT_OF_THE_MONEY_DELTA: Final = Decimal("0.5")
"""A call is out of the money when its delta is below this."""

NONE_SHOWN: Final = "none"
NO_USABLE_CONTRACT: Final = "no usable contract"
NO_EXPIRATION: Final = f"no expiration at least {DAYS_OUT} days out"
NO_CALL: Final = "no call meets the rule"
HEADROOM: Final = "each leg's quote moved against it by its bid-ask width, at least a cent"
"""The headroom a spread pick needs, as the confirmation screen words it."""
NO_LEG: Final = f"no further strike leaves the spread a price with {HEADROOM}"
NOT_ON_ITS_CHAIN: Final = "the bought leg isn't on its own expiration's chain"
NO_BOUGHT_QUOTE: Final = "the bought leg has no market data yet"
INCOMPLETE: Final = "the option's record lacks its contract"
STOCK_WHY: Final = "the default, a large, heavily traded fund"
PAIR_WHY: Final = "the default pair"
CALL_WHY: Final = (
    f"the call furthest out of the money with a bid of at least {MIN_BID} and a cost at the "
    f"ask of at most ${COST_CAP}, at the nearest expiration at least {DAYS_OUT} days out"
)
LEG_WHY: Final = f"the nearest strike further out that leaves the spread a price with {HEADROOM}"
SPX_SYMBOL: Final = "SPX"
"""The index the SPX spreads are sent under, whichever of its chains their legs are on."""

OFF_TICK_SERIES: Final = "SPX"
"""The chain the SPX spreads' legs are picked on: SPX's own. Changed to ``SPXW`` (the legs then
on SPXW, still under the ``SPX`` symbol) only by a reviewed edit, never by a flag."""

SPXW_SERIES: Final = "SPXW"
"""The index's weekly chain, whose legs are picked when no call of :data:`OFF_TICK_SERIES` is
tradable."""

NO_OFF_TICK_PAIR: Final = (
    f"no pair of the expiration prices a spread off and above every tick at most ${COST_CAP}, "
    f"also with {HEADROOM}"
)
NO_TRADABLE_PAIR: Final = "no tradable index pair"
OFF_TICK_WHY: Final = (
    "the narrowest strike gap whose spread prices off and above the legs' and the multi-leg "
    f"tick at a cost of at most ${COST_CAP}, also with {HEADROOM}"
)


@dataclass(frozen=True)
class Pick:
    """One role's instrument and why the run trades it.

    Attributes:
        role: The role, as the confirmation screen names it.
        value: What the run sends for the role, a symbol, pair or option id; ``None`` when
            no contract met the rule.
        shown: The instrument as the confirmation screen shows it.
        why: ``given by <flag>``, why the tool picked it, or why no contract was usable.
        option: The picked option's record; ``None`` for a stock, a pair, a named option and
            a role no contract met.
    """

    role: str
    value: str | None
    shown: str
    why: str
    option: OptionInstrument | None = None


def given(role: str, value: str, flag: str) -> Pick:
    """Pick ``value``, which the owner named with ``flag``: shown as named, ``given by <flag>``."""
    return Pick(role, value, value, f"given by {flag}")


def default(role: str, value: str, why: str) -> Pick:
    """Pick the default ``value``, which needs no read, shown as itself, for reason ``why``."""
    return Pick(role, value, value, why)


def unusable(role: str, reason: str) -> Pick:
    """Pick nothing for an option role, its reason ``no usable contract: <reason>``."""
    return Pick(role, None, NONE_SHOWN, f"{NO_USABLE_CONTRACT}: {reason}")


def nearest_expiration(
    dates: Iterable[datetime.date], today: datetime.date
) -> datetime.date | None:
    """The earliest of ``dates`` at least :data:`DAYS_OUT` days after ``today``, or ``None``."""
    earliest = today + datetime.timedelta(days=DAYS_OUT)
    return min((date for date in dates if date >= earliest), default=None)


def far_call(found: Iterable[QuotedOption]) -> QuotedOption | None:
    """Choose the call furthest out of the money among those the rule allows.

    Args:
        found: The options of one expiration, with their market data.

    Returns:
        Among the calls with an id, a whole contract and market data, a delta below
        :data:`OUT_OF_THE_MONEY_DELTA`, a bid of at least :data:`MIN_BID` and a cost at the
        ask of at most :data:`COST_CAP`, the one with the highest strike; ``None`` when none
        qualifies.
    """
    allowed: list[tuple[Decimal, QuotedOption]] = []
    for result in found:
        contract = contract_of(result.option)
        quote = result.quote
        if quote is None:
            continue
        delta, bid, ask = quote.delta, quote.bid_price, quote.ask_price
        if (
            contract is not None
            and result.option.id
            and contract.option_type == "call"
            and delta is not None
            and delta < OUT_OF_THE_MONEY_DELTA
            and bid is not None
            and bid >= MIN_BID
            and ask is not None
            and most_option(ask, Decimal(1), result.option.trade_value_multiplier) <= COST_CAP
        ):
            allowed.append((contract.strike, result))
    return max(allowed, key=lambda candidate: candidate[0])[1] if allowed else None


def spread_leg(found: Iterable[QuotedOption], bought: QuotedOption) -> QuotedOption | None:
    """Choose the leg a debit spread buying ``bought`` sells.

    Args:
        found: The options of ``bought``'s expiration and type, with their market data.
        bought: The leg the spread buys, with its market data.

    Returns:
        Among the options of ``bought``'s chain, expiration and type with an id, market data
        and a strike further out of the money (above for a call, below for a put), the nearest
        whose quote leaves the spread a price by ``spread_price`` with each leg's quote moved
        against it (``adverse_spread_quote``), and so without the move; ``None`` when none
        does or ``bought`` has no market data.
    """
    contract = contract_of(bought.option)
    if contract is None or bought.quote is None:
        return None
    bought_quote = Quote(bought.quote.bid_price, bought.quote.ask_price)
    allowed: list[tuple[Decimal, QuotedOption]] = []
    for other, result, sold_quote in _series(found, contract):
        distance = other.strike - contract.strike
        if contract.option_type != "call":
            distance = -distance
        if distance > 0 and isinstance(
            spread_price(adverse_spread_quote(bought_quote, sold_quote)), Decimal
        ):
            allowed.append((distance, result))
    return min(allowed, key=lambda candidate: candidate[0])[1] if allowed else None


def off_tick_pair(
    found: Iterable[QuotedOption], multileg: OptionTickSchedule | None
) -> tuple[QuotedOption, QuotedOption] | None:
    """Choose the legs of the spreads that ask whether Robinhood holds a net price to a tick.

    Args:
        found: Calls of one chain and expiration, with their market data.
        multileg: The chain's ``min_ticks_multileg``.

    Returns:
        Among the pairs of those calls with an id, a whole contract and market data, the sold
        leg at a higher strike than the bought one, those whose spread
        ``off_tick_spread_price`` prices at a cost, multiplier included, of at most
        :data:`COST_CAP`, and prices also with each leg's quote moved against it
        (``adverse_spread_quote``); of them, the narrowest strike gap, and of equal gaps the
        lowest net price, so the debit held is small. ``None`` when no pair qualifies.
    """
    legs: list[tuple[Decimal, QuotedOption, Quote]] = []
    for result in found:
        contract = contract_of(result.option)
        if contract is None or not result.option.id or result.quote is None:
            continue
        legs.append(
            (contract.strike, result, Quote(result.quote.bid_price, result.quote.ask_price))
        )
    by_strike = sorted(range(len(legs)), key=lambda index: legs[index][0])
    strikes = [legs[index][0] for index in by_strike]
    # A full chain's pick stops after its first gap that qualifies instead of pricing every
    # pair. Of equal gaps and prices, the pair first in the listing wins: (bought, sold) by
    # their places in ``found``.
    best: tuple[Decimal, Decimal, int, int] | None = None
    for gap, bought_at, sold_at in _pairs_by_gap(strikes):
        if best is not None and gap > best[0]:
            break
        bought_index, sold_index = by_strike[bought_at], by_strike[sold_at]
        _, bought, bought_quote = legs[bought_index]
        _, sold, sold_quote = legs[sold_index]
        ticks = (bought.option.min_ticks, sold.option.min_ticks, multileg)
        price = off_tick_spread_price(spread_quote(bought_quote, sold_quote), *ticks)
        moved = off_tick_spread_price(adverse_spread_quote(bought_quote, sold_quote), *ticks)
        if not isinstance(price, Decimal) or not isinstance(moved, Decimal):
            continue
        cost = most_option(price, Decimal(1), bought.option.trade_value_multiplier)
        found_pair = (gap, price, bought_index, sold_index)
        if cost <= COST_CAP and (best is None or found_pair < best):
            best = found_pair
    return None if best is None else (legs[best[2]][1], legs[best[3]][1])


def _pairs_by_gap(strikes: Sequence[Decimal]) -> Iterator[tuple[Decimal, int, int]]:
    """Each pair of places in sorted ``strikes``, the sold one at a higher strike, by gap.

    Yields ``(gap, bought_at, sold_at)``, narrowest gap first, off a heap that holds one pair
    for each bought place: its next wider pair goes in as it comes out.
    """
    gaps: list[tuple[Decimal, int, int]] = []
    for bought_at, strike in enumerate(strikes):
        sold_at = bisect.bisect_right(strikes, strike)
        if sold_at < len(strikes):
            gaps.append((strikes[sold_at] - strike, bought_at, sold_at))
    heapq.heapify(gaps)
    while gaps:
        gap, bought_at, sold_at = heapq.heappop(gaps)
        if sold_at + 1 < len(strikes):
            wider = strikes[sold_at + 1] - strikes[bought_at]
            heapq.heappush(gaps, (wider, bought_at, sold_at + 1))
        yield gap, bought_at, sold_at


def tradable_on_both(option: OptionInstrument) -> bool:
    """Whether an option is ``tradable`` on both ``tradability`` and ``rhs_tradability``."""
    return option.tradability == TRADABLE and option.rhs_tradability == TRADABLE


class OffTickLegs(NamedTuple):
    """The SPX spreads' legs, as :func:`pick_off_tick_pair` picks them.

    Attributes:
        bought: The bought leg.
        sold: The sold leg.
        multileg: The chain's ``min_ticks_multileg`` when a pair was picked, which the send
            checks the price against again; else no value.
    """

    bought: Pick
    sold: Pick
    multileg: OptionTickSchedule | None


def pick_off_tick_pair(client: Client, roles: tuple[str, str], today: datetime.date) -> OffTickLegs:
    """Pick the SPX spreads' bought and sold legs by :func:`off_tick_pair`.

    Reads SPX's chain through ``get_chains``, then its nearest expiration's calls, with
    their market data, through ``find_options_by_expiration``: GETs only. The legs are calls
    of :data:`OFF_TICK_SERIES` tradable on both fields, or, when none of that series is, of
    :data:`SPXW_SERIES`.

    Args:
        client: The gate's client.
        roles: The bought leg's role and the sold leg's.
        today: Today's date.

    Returns:
        The two legs, each shown as :func:`pick_call` shows a contract, and the chain's
        ``min_ticks_multileg``, which the send checks the price against again; or no value
        for either leg, with the reason, when no expiration, series or pair qualifies or a
        read fails.
    """

    def pick() -> OffTickLegs:
        chain = client.get_chains(SPX_SYMBOL)
        expiration = nearest_expiration(chain.expiration_dates or (), today)
        if expiration is None:
            return OffTickLegs(*_none_of(roles, NO_EXPIRATION), None)
        found = client.find_options_by_expiration(
            SPX_SYMBOL, expiration.isoformat(), option_type="call"
        )
        quoted = [result for result in found if isinstance(result, QuotedOption)]
        legs = _first_tradable_series(quoted)
        if not legs:
            return OffTickLegs(*_none_of(roles, NO_TRADABLE_PAIR), None)
        # SPX's chain record prices SPXW legs too; the run sheet's SPX legs entry says why.
        pair = off_tick_pair(legs, chain.min_ticks_multileg)
        if pair is None:
            return OffTickLegs(*_none_of(roles, NO_OFF_TICK_PAIR), None)
        return OffTickLegs(
            _picked(roles[0], pair[0], OFF_TICK_WHY),
            _picked(roles[1], pair[1], OFF_TICK_WHY),
            chain.min_ticks_multileg,
        )

    return _reading(pick, lambda reason: OffTickLegs(*_none_of(roles, reason), None))


def _first_tradable_series(quoted: Sequence[QuotedOption]) -> list[QuotedOption]:
    """The calls of :data:`OFF_TICK_SERIES` tradable on both fields, else of :data:`SPXW_SERIES`."""
    for series in dict.fromkeys((OFF_TICK_SERIES, SPXW_SERIES)):
        legs = [
            result
            for result in quoted
            if result.option.chain_symbol == series and tradable_on_both(result.option)
        ]
        if legs:
            return legs
    return []


def _series(
    found: Iterable[QuotedOption], contract: Contract
) -> list[tuple[Contract, QuotedOption, Quote]]:
    """Each option of ``contract``'s symbol, expiration and type with an id and market data."""
    kept: list[tuple[Contract, QuotedOption, Quote]] = []
    for result in found:
        other = contract_of(result.option)
        if other is None or not result.option.id or result.quote is None:
            continue
        series = (other.symbol, other.expiration_date, other.option_type)
        if series == (contract.symbol, contract.expiration_date, contract.option_type):
            kept.append((other, result, Quote(result.quote.bid_price, result.quote.ask_price)))
    return kept


def _none_of(roles: tuple[str, str], reason: str) -> tuple[Pick, Pick]:
    return unusable(roles[0], reason), unusable(roles[1], reason)


def pick_call(client: Client, role: str, symbol: str, today: datetime.date) -> Pick:
    """Pick ``symbol``'s call by :func:`far_call`, at the nearest expiration it allows.

    Reads the chain through ``get_chains``, then that expiration's calls on the chain, with
    their market data, through ``find_options_by_expiration``: GETs only.

    Args:
        client: The gate's client.
        role: The role.
        symbol: The underlying's symbol.
        today: Today's date.

    Returns:
        The picked contract, shown with its expiration, strike, bid and ask; or no value,
        with the reason, when no expiration or call qualifies or a read fails.
    """

    def pick() -> Pick:
        chain = client.get_chains(symbol)
        expiration = nearest_expiration(chain.expiration_dates or (), today)
        if expiration is None:
            return unusable(role, NO_EXPIRATION)
        found = client.find_options_by_expiration(
            symbol, expiration.isoformat(), option_type="call"
        )
        on_chain = [
            result
            for result in found
            if isinstance(result, QuotedOption) and result.option.chain_symbol == chain.symbol
        ]
        picked = far_call(on_chain)
        return unusable(role, NO_CALL) if picked is None else _picked(role, picked, CALL_WHY)

    return _reading(pick, lambda reason: unusable(role, reason))


def pick_leg(client: Client, role: str, bought: OptionInstrument) -> Pick:
    """Pick the debit spread's sold leg by :func:`spread_leg`.

    Reads ``bought``'s expiration and type through ``find_options_by_expiration``, which
    also gives ``bought``'s own market data: GETs only.

    Args:
        client: The gate's client.
        role: The role.
        bought: The record of the leg the spread buys.

    Returns:
        The picked leg, shown as :func:`pick_call` shows a contract; or no value, with the
        reason, when ``bought`` has no market data, no strike qualifies or a read fails.
    """
    contract = contract_of(bought)
    if contract is None:
        return unusable(role, INCOMPLETE)

    def pick() -> Pick:
        found = client.find_options_by_expiration(
            contract.symbol, contract.expiration_date, option_type=contract.option_type
        )
        quoted = [result for result in found if isinstance(result, QuotedOption)]
        own = [result for result in quoted if result.option.id == bought.id]
        if len(own) != 1:
            return unusable(role, NOT_ON_ITS_CHAIN)
        if own[0].quote is None:
            return unusable(role, NO_BOUGHT_QUOTE)
        picked = spread_leg(quoted, own[0])
        return unusable(role, NO_LEG) if picked is None else _picked(role, picked, LEG_WHY)

    return _reading(pick, lambda reason: unusable(role, reason))


def _reading(pick: Callable[[], _T], unread: Callable[[str], _T]) -> _T:
    try:
        return pick()
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        return unread(f"read failed, {error_kind(exc)}")


def _picked(role: str, result: QuotedOption, why: str) -> Pick:
    contract = contract_of(result.option)
    quote = result.quote
    bid, ask = (None, None) if quote is None else (quote.bid_price, quote.ask_price)
    if contract is None or not result.option.id:
        return unusable(role, INCOMPLETE)
    shown = (
        f"{contract.symbol} {contract.expiration_date} {contract.option_type} {contract.strike}, "
        f"bid {_plain(bid)}, ask {_plain(ask)}"
    )
    return Pick(role, result.option.id, shown, why, result.option)


def _plain(price: Decimal | None) -> str:
    return "none" if price is None else f"{price:f}"

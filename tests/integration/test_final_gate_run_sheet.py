"""The final-gate run sheet, offline: its steps against the tool's step table, and its content.

The tool reads nothing from the run sheet, so only its ``## Steps`` section is compared, up to
the next ``##`` heading: a section appended after it changes no step. The pick thresholds it
gives are compared with the constants that hold them, and each step's ``Expected answer:``
items with the outcome words its runner writes (:func:`outcome_disagreements`). The warnings it
repeats keep their marked copies in one wording each (:func:`warning_differences`). The file is
read inside each test, never at import.
"""

import importlib
import re
import sys
from collections.abc import Mapping
from http import HTTPStatus
from typing import Final

import pytest

from greenrobin_stocks import RequestRefusedError
from tests.integration.final_gate import (
    bank_link,
    crypto,
    crypto_trading_api,
    internal_transfer,
    option_reads,
    product_section,
    refresh_check,
    spread_prices,
    stock_section,
    watchlists,
    withdrawal,
)
from tests.integration.final_gate.command import parse_arguments
from tests.integration.final_gate.confirmation import NO_OPTIONS_LEVEL
from tests.integration.final_gate.internal_transfer import READ_BACK_SECONDS
from tests.integration.final_gate.option_section import XSP_INCOMPLETE
from tests.integration.final_gate.orders import (
    CASH_SHORT,
    NOT_BACK_LINE,
    OUTSIDE_SESSION,
    RELEASE_SECONDS,
    WAIT_LINE,
    XSP_HELD_BACK,
)
from tests.integration.final_gate.output import (
    DECLINED,
    FILLED,
    HELD,
    NOT_SENT,
    PARKED,
    RAISED_BEFORE_SENDING,
    RESTED,
    body_keys,
    error_kind,
    failed,
    rejected,
    skipped,
)
from tests.integration.final_gate.picks import (
    COST_CAP,
    DAYS_OUT,
    MIN_BID,
    NO_USABLE_CONTRACT,
    OFF_TICK_COST_CAP,
    OVER_CAP,
    SCHEDULE_COST_CAP,
)
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    STOP_TICKS,
    TOO_NEAR,
)
from tests.integration.final_gate.spread_prices import (
    OFF_TICK_PRICE,
    SCHEDULE_HELD_PRICE,
)
from tests.integration.final_gate.spread_section import CONTROL_NOT_RESTED, OPTION_LEVEL_3
from tests.integration.final_gate.spreads import (
    HOLD_SECONDS,
    LIBRARY_REFUSED,
    STATE_WAIT_SECONDS,
)
from tests.integration.final_gate.steps import (
    ACCOUNT_READS,
    CRYPTO_API_CANCEL,
    CRYPTO_API_COOKIES,
    CRYPTO_API_DUPLICATE,
    CRYPTO_API_LIMIT_BUY,
    CRYPTO_API_ORDER_STATES,
    CRYPTO_API_RAW_LIMIT_BUY,
    CRYPTO_API_STATE_FILTER,
    CRYPTO_API_STOPS,
    CRYPTO_LIMIT_BUY,
    CRYPTO_ROUND_TRIP,
    DEPOSIT,
    EQUITY_OPTION_BUY,
    EXTENDED_HOURS_LIMIT_BUY,
    FRACTIONAL_ROUND_TRIP,
    INDEX_CHAIN,
    INDEX_OPTION_STEPS,
    INTERNAL_TRANSFER,
    LIMIT_BUY,
    LIMIT_BUY_TRAILING_ZEROS,
    LIMIT_SELL,
    NO_CRYPTO_ACCOUNT_CHECK,
    OPTION_FINDER,
    OPTION_MARKET_DATA,
    OPTION_ORDER_FILTER,
    PENNY_ROUND_TRIP,
    PRODUCT_ORDER,
    REFRESH_AFTER_401,
    SPX_CONTROL_SPREAD,
    SPX_OFF_TICK_SPREAD,
    SPX_SCHEDULE_SPREAD,
    STEPS,
    STOP_LIMIT_BUY,
    STOP_LOSS_SELL,
    TAX_LOT_SELL,
    TRAILING_STOP_SELL,
    WATCHLIST_CREATE,
    WATCHLIST_DELETE,
    WATCHLIST_DUPLICATE,
    WATCHLIST_RENAME,
    WITHDRAWAL,
    XSP_BUY,
    XSP_CONTRACT_BUY,
    XSP_DEBIT_SPREAD,
    XSP_QUANTITY_BUY,
    XSP_STOP_LIMIT_BUY,
    Step,
)
from tests.integration.final_gate.transfer_day import INTERNAL_TRANSFERS_A_DAY
from tests.integration.report import NO_STATUS
from tests.integration.run_sheet_support import STEPS_HEADING, read_run_sheet, section

pytestmark = pytest.mark.unit

CRYPTO_GATES_HEADING = "## The crypto gates"
ITEM_PREFIX = "- "
NAME_END = " — "
NESTED_LABELS = ("Purpose:", "Safeguard:", "Session:", "Expected answer:")

NAMED_TERMS = (
    "#44",
    "#46",
    "#47",
    "#90",
    "tax-lot limit sell",
    "XSP buy limit",
    "product order",
    "$1 deposit",
    "account_id",
)

CRYPTO_GATES_IN_ORDER = (
    "crypto-section-alone run",
    "the owner opens the crypto account",
    "the full final gate",
)
"""The gates' order: #90's proof alone first, then the account, then the full gate."""

EXPECTED_LABEL = "  - Expected answer:"
NESTED_LABEL = "  - "
SPAN = re.compile(r"`([^`]+)`")
PLACEHOLDER = r"<[^<>]*>"
SEPARATOR = r"[\s,;:()\[\]]"
"""What a runner writes between its outcome words: commas, semicolons, colons, brackets, spaces."""

REPEATED_WARNINGS: Final = {"rerun-transfers": 3, "xsp-open-order": 2}
"""Each warning the run sheet repeats, by its copy markers' id, and how many copies it keeps:
one at each point where the owner acts, since each guards a second real $1 transfer or an XSP
order. The text is the run sheet's alone; the test compares its copies with each other."""
COPY_MARKER = re.compile(r"<!-- (?:copy (?P<warning>\S+)|(?P<end>end copy)) -->")

_REFUSAL: Final = RequestRefusedError(
    method="POST",
    url="https://api.robinhood.com/orders/",
    status=HTTPStatus.BAD_REQUEST.value,
    body={},
)
"""A sample refusal, through which the words the tool's composing helpers write are read."""
_KIND: Final = error_kind(_REFUSAL)

REJECTED: Final = rejected(_REFUSAL).removesuffix(f", {_KIND}")
FAILED: Final = failed(_REFUSAL).removesuffix(f", {_KIND}")
SKIPPED: Final = skipped(NO_QUOTE).words.removesuffix(f", {NO_QUOTE}")
STATUS: Final = _KIND.removeprefix(f"{RequestRefusedError.__name__}, ").removesuffix(
    f" {_REFUSAL.status}"
)
REFUSED: Final = rejected(_REFUSAL).removesuffix(f", {STATUS} {_REFUSAL.status}")
"""Robinhood's refusal, ``rejected, RequestRefusedError``, the answer of the steps that ask."""


def _body_keys_words() -> str:
    keys = body_keys({"key": None})
    assert keys is not None
    return keys.removesuffix(" key")


BODY_KEYS: Final = _body_keys_words()


def _skip(reason: str) -> str:
    return skipped(reason).words


HELPER_WORDS: Final = (SKIPPED, REJECTED, FAILED, STATUS, NO_STATUS)
"""The words the tool's composing helpers write around what they name, on any step's line."""

GENERAL_OUTCOMES: Final = (
    DECLINED.words,
    NOT_SENT,
    _skip(OUTSIDE_SESSION),
    _skip(CASH_SHORT),
    _skip(NO_QUOTE),
    _skip(TOO_NEAR),
    _skip(OVER_CAP.format(cap=COST_CAP)),
    _skip(XSP_HELD_BACK),
)
"""The outcomes of the approval screen, the order desk's checks and the far-price rule, which
many steps' runners write. The Steps introduction states them for every step, so a step's entry
holding one may find it there."""

_SCREEN = (DECLINED.words,)
_ORDER = (DECLINED.words, NOT_SENT)
_CASH = (_skip(CASH_SHORT),)
_FAR = (_skip(NO_QUOTE), _skip(TOO_NEAR))
_COST_CAP = (_skip(OVER_CAP.format(cap=COST_CAP)),)
_SESSION = (_skip(OUTSIDE_SESSION),)
_PICK = (_skip(NO_USABLE_CONTRACT),)
_XSP_CONTRACT = (_skip(XSP_INCOMPLETE),)
_STOCK_BUY = (*_ORDER, *_CASH, *_FAR, RESTED)
_STOCK_SELL = (*_ORDER, *_FAR, RESTED)
_ROUND_TRIP = (*_ORDER, *_CASH, _skip(NO_QUOTE), *_SESSION, FILLED, HELD.words)
_XSP_READ = (*_PICK, *_XSP_CONTRACT, FAILED)
_INDEX_ORDER = (*_ORDER, *_CASH, *_FAR, *_SESSION, _skip(XSP_HELD_BACK), *_PICK)
_XSP_ORDER = (*_INDEX_ORDER, *_COST_CAP)
_SPREAD = (*_INDEX_ORDER, OPTION_LEVEL_3, _skip(spread_prices.NO_TICK))
_CONTROL_FIRST = (_skip(CONTROL_NOT_RESTED), REFUSED)
_NO_CRYPTO_ACCOUNT = _skip(crypto.ACCOUNT_NOT_READ)
_API_KEYS = (_skip(crypto_trading_api.NO_KEY_FILE), _skip(crypto_trading_api.KEY_FILE_NOT_LOADED))
_API_ORDER = (
    *_API_KEYS,
    *_ORDER,
    *_FAR,
    _skip(crypto_trading_api.ORDER_NOT_SENT),
    _skip(crypto_trading_api.BUYING_POWER_SHORT),
)
_API_ON_RESTING = (*_API_KEYS, _skip(crypto_trading_api.NO_ORDER_RESTING))
_WATCHLIST_WRITE = (*_SCREEN, watchlists.MAY_HAVE_BEEN_MADE, FAILED)
_WATCHLIST_AFTER_CREATE = (*_WATCHLIST_WRITE, _skip(watchlists.NOT_CREATED))
_BANK_TRANSFER = (
    *_SCREEN,
    bank_link.ACCOUNT_MATCHES,
    bank_link.ACCOUNT_DIFFERS,
    bank_link.ACCOUNT_NOT_SHOWN,
    bank_link.CHECK_HISTORY,
    bank_link.ANSWERED,
    RAISED_BEFORE_SENDING,
    REFUSED,
    _skip(bank_link.TRANSFER_NOT_SENT),
    _skip(bank_link.LINKS_NOT_READ),
    _skip(bank_link.NO_SINGLE_LINK),
    _skip(bank_link.NO_SINGLE_DEFAULT),
    _skip(bank_link.NO_DEFAULT_NUMBER),
)
_NO_SECOND_ACCOUNT = tuple(
    _skip(reason)
    for reason in (
        internal_transfer.GATE_NOT_INDIVIDUAL,
        internal_transfer.NO_SINGLE_DEFAULT,
        internal_transfer.DEFAULT_IS_GATE,
        internal_transfer.DEFAULT_NOT_INDIVIDUAL,
        internal_transfer.DEFAULT_DEACTIVATED,
    )
)

STEP_OUTCOMES: Final[Mapping[Step, tuple[str, ...]]] = {
    ACCOUNT_READS: (NO_OPTIONS_LEVEL,),
    REFRESH_AFTER_401: (
        *_SCREEN,
        refresh_check.RENEWED_ROTATED,
        refresh_check.RENEWED_KEPT,
        refresh_check.NOT_RENEWED,
        refresh_check.REFRESH_REFUSED,
        refresh_check.NO_CAUSE,
        BODY_KEYS,
        FAILED,
        _skip(refresh_check.NO_SESSION),
    ),
    LIMIT_BUY: _STOCK_BUY,
    LIMIT_BUY_TRAILING_ZEROS: (*_STOCK_BUY, REFUSED),
    LIMIT_SELL: (*_STOCK_SELL, _skip(stock_section.NO_POSITION)),
    STOP_LOSS_SELL: (*_STOCK_SELL, _skip(stock_section.NO_POSITION)),
    STOP_LIMIT_BUY: _STOCK_BUY,
    TRAILING_STOP_SELL: (*_ORDER, RESTED, _skip(stock_section.NO_POSITION)),
    EXTENDED_HOURS_LIMIT_BUY: (*_STOCK_BUY, *_SESSION),
    TAX_LOT_SELL: (*_STOCK_SELL, _skip(stock_section.NO_LOT)),
    OPTION_MARKET_DATA: (*_XSP_READ, option_reads.UNKNOWN_SYMBOL, option_reads.NO_TRADABLE_CHAIN),
    OPTION_FINDER: (*_XSP_READ, option_reads.UNKNOWN_SYMBOL, option_reads.NO_TRADABLE_CHAIN),
    INDEX_CHAIN: _XSP_READ,
    OPTION_ORDER_FILTER: (option_reads.FEWER_THAN_TWO,),
    EQUITY_OPTION_BUY: (*_ORDER, *_CASH, *_FAR, *_COST_CAP, *_SESSION, *_PICK, RESTED),
    PENNY_ROUND_TRIP: _ROUND_TRIP,
    FRACTIONAL_ROUND_TRIP: _ROUND_TRIP,
    NO_CRYPTO_ACCOUNT_CHECK: (
        *_SCREEN,
        *_CASH,
        *_FAR,
        RAISED_BEFORE_SENDING,
        crypto.NOT_APPLICABLE.words,
        _NO_CRYPTO_ACCOUNT,
    ),
    CRYPTO_LIMIT_BUY: (*_ORDER, *_CASH, *_FAR, RESTED, PARKED.words, _NO_CRYPTO_ACCOUNT),
    CRYPTO_ROUND_TRIP: (
        *_ORDER,
        *_CASH,
        _skip(NO_QUOTE),
        FILLED,
        PARKED.words,
        _NO_CRYPTO_ACCOUNT,
    ),
    CRYPTO_API_LIMIT_BUY: _API_ORDER,
    CRYPTO_API_DUPLICATE: (*_API_ORDER, _skip(crypto_trading_api.NO_ORDER_RESTING)),
    CRYPTO_API_STATE_FILTER: (*_API_ON_RESTING, FAILED),
    CRYPTO_API_CANCEL: _API_ON_RESTING,
    **dict.fromkeys(CRYPTO_API_STOPS, _API_ORDER),
    CRYPTO_API_RAW_LIMIT_BUY: (*_API_ORDER, _skip(crypto_trading_api.NO_API_ACCOUNT_NUMBER)),
    CRYPTO_API_COOKIES: _API_KEYS,
    CRYPTO_API_ORDER_STATES: (*_API_KEYS, FAILED),
    WATCHLIST_CREATE: _WATCHLIST_WRITE,
    WATCHLIST_DUPLICATE: (*_WATCHLIST_AFTER_CREATE, watchlists.DUPLICATE_ACCEPTED, REFUSED),
    WATCHLIST_RENAME: _WATCHLIST_AFTER_CREATE,
    WATCHLIST_DELETE: (*_WATCHLIST_AFTER_CREATE, watchlists.NOT_FOUND),
    PRODUCT_ORDER: (
        *_ORDER,
        *_CASH,
        *_FAR,
        *_COST_CAP,
        _skip(product_section.NO_PRODUCT_STEP),
        RESTED,
        _skip(product_section.NOT_ENABLED),
        _skip(product_section.NO_CONTRACT),
    ),
    DEPOSIT: _BANK_TRANSFER,
    WITHDRAWAL: (
        *_BANK_TRANSFER,
        withdrawal.NOT_READ_BACK,
        withdrawal.NOT_FOUND,
        _skip(withdrawal.CASH_SHORT),
        _skip(withdrawal.CASH_NOT_READ),
    ),
    INTERNAL_TRANSFER: (
        *_SCREEN,
        *_CASH,
        *_NO_SECOND_ACCOUNT,
        internal_transfer.COMPLETED,
        internal_transfer.CHECK_HISTORY,
        REFUSED,
        BODY_KEYS,
        _skip(internal_transfer.TRANSFER_NOT_SENT),
        internal_transfer.NOT_SENT_AFTER_PRE_CREATE,
        internal_transfer.DECLINED_AFTER_PRE_CREATE.words,
    ),
    XSP_BUY: _XSP_ORDER,
    XSP_CONTRACT_BUY: (*_XSP_ORDER, *_XSP_CONTRACT),
    XSP_QUANTITY_BUY: (*_XSP_ORDER, *_XSP_CONTRACT, REFUSED),
    XSP_STOP_LIMIT_BUY: (*_XSP_ORDER, *_XSP_CONTRACT),
    XSP_DEBIT_SPREAD: (*_SPREAD, *_COST_CAP),
    SPX_CONTROL_SPREAD: (
        *_SPREAD,
        *_COST_CAP,
        _skip(spread_prices.OFF_TICK_NONE),
        _skip(spread_prices.ON_TICK_NONE),
    ),
    SPX_OFF_TICK_SPREAD: (
        *_SCREEN,
        *_CASH,
        *_FAR,
        *_SESSION,
        _skip(XSP_HELD_BACK),
        *_PICK,
        OPTION_LEVEL_3,
        _skip(spread_prices.NO_TICK),
        _skip(CONTROL_NOT_RESTED),
        _skip(spread_prices.OFF_TICK_PRICE_NONE),
        _skip(OVER_CAP.format(cap=OFF_TICK_COST_CAP)),
        LIBRARY_REFUSED,
    ),
    SPX_SCHEDULE_SPREAD: (
        *_SPREAD,
        *_CONTROL_FIRST,
        _skip(spread_prices.SCHEDULE_NONE),
        _skip(OVER_CAP.format(cap=SCHEDULE_COST_CAP)),
    ),
}
"""Each step's outcome words, every outcome and skip its runner can write on its step line:
tool constants, and the tool's helpers' words around them, never outcome text typed here.

Left out, since no constant holds them: words a runner passes through from elsewhere, such as
an exception's class, a pick's reason after ``no usable contract:`` or a state Robinhood
answered, which are the run sheet's ``<...>`` placeholders; and the read a failed read's skip
names (``<read> not read, <error>``), written at each call, whose form the Steps introduction
gives. Words a runner composes inline are covered item by item (:data:`INLINE_OUTCOMES`). Stop
causes, reason lines, cancel-reply lines and screen notes aren't step-line outcomes.

Each fragment must appear in one of the step's ``Expected answer:`` items, in those of a step
its passage defers to (:data:`DEFERS_TO`), or, for :data:`GENERAL_OUTCOMES`, in the Steps
introduction.
"""

DEFERS_TO: Final[Mapping[Step, tuple[Step, ...]]] = {
    **dict.fromkeys(
        (OPTION_MARKET_DATA, OPTION_FINDER, INDEX_CHAIN, XSP_BUY, XSP_CONTRACT_BUY),
        (EQUITY_OPTION_BUY,),
    ),
    **dict.fromkeys((XSP_QUANTITY_BUY, XSP_STOP_LIMIT_BUY), (EQUITY_OPTION_BUY, XSP_CONTRACT_BUY)),
    **dict.fromkeys((CRYPTO_LIMIT_BUY, CRYPTO_ROUND_TRIP), (NO_CRYPTO_ACCOUNT_CHECK,)),
    **dict.fromkeys(
        (
            CRYPTO_API_DUPLICATE,
            CRYPTO_API_STATE_FILTER,
            CRYPTO_API_CANCEL,
            *CRYPTO_API_STOPS,
            CRYPTO_API_RAW_LIMIT_BUY,
            CRYPTO_API_COOKIES,
            CRYPTO_API_ORDER_STATES,
        ),
        (CRYPTO_API_LIMIT_BUY,),
    ),
    **dict.fromkeys((WATCHLIST_DUPLICATE, WATCHLIST_RENAME, WATCHLIST_DELETE), (WATCHLIST_CREATE,)),
    WITHDRAWAL: (DEPOSIT,),
    **dict.fromkeys(
        (SPX_CONTROL_SPREAD, SPX_OFF_TICK_SPREAD, SPX_SCHEDULE_SPREAD), (XSP_DEBIT_SPREAD,)
    ),
}
"""Steps whose passage leaves outcomes to another's, which states them for both: the XSP steps
and read-only option checks to the equity option's pick skip (and the later XSP orders to the
by-contract buy's), the crypto steps to the no crypto account check's, the official API's to
its limit buy's "for the whole section", the watchlist writes to the create's, the withdrawal
to the deposit's and the SPX spreads to the XSP spread's."""

_STOP_ITEM = "rested, cancel confirmed, reply <shape>; time in force answered: {}"
_XSP_REST = "option_section.OptionSection._xsp_rest"
_SPREAD_END = "spreads.after_cancel"
_HELD_STOCK = "stock_section.StockSection._held_stock"
_NO_POSITION_ITEM = (
    "skipped, no held position fits (<n> with a whole share available for sells, none kept)"
)
_API = "crypto_trading_api.CryptoTradingApiSection"
_SHARED_NAME_ITEM = "skipped, two lists may share the name <name>; delete both in the app"

INLINE_OUTCOMES: Final[Mapping[tuple[Step, str], str]] = {
    (ACCOUNT_READS, "<type>, <options level>, <count> day trades"): "run._Run._read_account",
    (ACCOUNT_READS, "margin, option_level_3, 0 day trades"): "run._Run._read_account",
    (LIMIT_SELL, _NO_POSITION_ITEM): _HELD_STOCK,
    (STOP_LOSS_SELL, _NO_POSITION_ITEM): _HELD_STOCK,
    (TRAILING_STOP_SELL, _NO_POSITION_ITEM): _HELD_STOCK,
    (
        OPTION_MARKET_DATA,
        "<n> options in <b> market-data requests",
    ): "option_reads.market_data_batches",
    (OPTION_FINDER, "<n> options, 0 off the strike or type"): "option_reads.finder_by_strike",
    (INDEX_CHAIN, "XSP chain, <n> expiration dates"): "option_reads.index_chain",
    (
        OPTION_ORDER_FILTER,
        "blank: <n> orders of <k> accounts; two named: <n> orders of <k> accounts, <m> of other "
        "accounts; history: <n> orders",
    ): "option_reads.order_account_filter",
    (CRYPTO_API_LIMIT_BUY, "resting, time in force answered: <word>"): f"{_API}._limit_buy",
    (
        CRYPTO_API_STATE_FILTER,
        "open: lists it; partially_filled: doesn't list it; orders with its client order id: 1",
    ): f"{_API}._state_filter",
    (
        CRYPTO_API_CANCEL,
        "cancelled, reply application/json, status 200; read back canceled",
    ): f"{_API}._cancelled",
    **{
        (stop, _STOP_ITEM.format(stop.name.rsplit(" ", 1)[1])): f"{_API}._stop_loss"
        for stop in CRYPTO_API_STOPS
    },
    (
        CRYPTO_API_RAW_LIMIT_BUY,
        _STOP_ITEM.format(crypto_trading_api.RAW_TIME_IN_FORCE),
    ): f"{_API}._raw_limit_buy",
    (CRYPTO_API_COOKIES, "none set"): f"{_API}._cookie_check",
    (
        CRYPTO_API_ORDER_STATES,
        "canceled <n>, ...; outside the five known: none",
    ): "crypto_trading_api._count_states",
    (
        WATCHLIST_CREATE,
        "created, reply Watchlist, fields <names>; owner matches profile: yes",
    ): "watchlists.WatchlistSection._create",
    (
        WATCHLIST_CREATE,
        "sent, may have been made, UnreadableFieldError, no status, Watchlist: expected a JSON "
        "object",
    ): "watchlists.WatchlistSection._failure",
    (WATCHLIST_RENAME, "renamed, reply <shape>"): "watchlists.WatchlistSection._rename",
    (WATCHLIST_RENAME, _SHARED_NAME_ITEM): "watchlists.WatchlistSection._check_alone",
    (WATCHLIST_DELETE, "deleted, reply <shape>"): "watchlists.WatchlistSection._delete",
    (WATCHLIST_DELETE, _SHARED_NAME_ITEM): "watchlists.WatchlistSection._check_alone",
    (INTERNAL_TRANSFER, "sent, read back, state completed"): "internal_transfer._read_back",
    (XSP_BUY, "rested (state <word>), cancel confirmed"): _XSP_REST,
    (XSP_CONTRACT_BUY, "rested (state <word>), cancel confirmed"): _XSP_REST,
    (XSP_QUANTITY_BUY, "rested (state <word>), cancel confirmed"): _XSP_REST,
    (XSP_STOP_LIMIT_BUY, "rested (state <word>), cancel confirmed"): _XSP_REST,
    (
        XSP_DEBIT_SPREAD,
        "rested (state confirmed), cancel confirmed, price kept: <yes, no or unknown>",
    ): _SPREAD_END,
    (
        XSP_DEBIT_SPREAD,
        "skipped, gate account not margin at option_level_3 (<type>, <options level>)",
    ): "spread_section.SpreadSection._check_allowed",
    (
        SPX_CONTROL_SPREAD,
        "rested (state confirmed), cancel confirmed, price kept: yes",
    ): _SPREAD_END,
    (
        SPX_SCHEDULE_SPREAD,
        "rested (state confirmed), cancel confirmed, price kept: yes",
    ): _SPREAD_END,
}
"""Items whose outcome words a runner composes inline, keyed by step and item as the run sheet
writes it, each naming the tool function that composes them (``module.Class.function`` under
``final_gate``). An exempt item reworded, removed, or now accounted for by fragments is stale."""


def step_items(text: str) -> list[tuple[str, list[str]]]:
    """Each top-level item of the Steps section: its name and the lines nested under it."""
    items: list[tuple[str, list[str]]] = []
    for line in section(text, STEPS_HEADING):
        if line.startswith(ITEM_PREFIX):
            name = line.removeprefix(ITEM_PREFIX).split(NAME_END, 1)[0]
            items.append((name, []))
        elif items and line.startswith(" "):
            items[-1][1].append(line)
    return items


def step_names(text: str) -> list[str]:
    return [name for name, _ in step_items(text)]


def names_term(text: str, term: str) -> bool:
    """Whether ``text`` holds ``term`` as a whole term, not inside a longer one."""
    return re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", text) is not None


def steps_introduction(text: str) -> str:
    """The Steps section's text before its first step, on one line."""
    lines = section(text, STEPS_HEADING)
    first = next(index for index, line in enumerate(lines) if line.startswith(ITEM_PREFIX))
    return " ".join(" ".join(lines[:first]).split())


def general_spans(text: str) -> list[str]:
    """The Steps introduction's spans a general outcome may be found in.

    A span that opens on a placeholder, such as the line format ``<step>: <outcome>``, holds any
    fragment that has its literal text, so it would let through a general outcome the
    introduction never states.
    """
    return [
        span for span in SPAN.findall(steps_introduction(text)) if not re.match(PLACEHOLDER, span)
    ]


def expected_answer(text: str, step: Step) -> str:
    """The step's ``Expected answer:`` passage, its nested lines included, on one line."""
    nested = dict(step_items(text))[step.name]
    start = next(index for index, line in enumerate(nested) if line.startswith(EXPECTED_LABEL))
    end = next(
        (
            index
            for index in range(start + 1, len(nested))
            if nested[index].startswith(NESTED_LABEL)
        ),
        len(nested),
    )
    return " ".join(" ".join(nested[start:end]).split())


def _own_line(step: Step) -> re.Pattern[str]:
    return re.compile(rf"{re.escape(step.name)}(?: \([^()]*\))?: (?P<outcome>.+)")


def own_outcomes(step: Step, spans: list[str]) -> list[str]:
    """The outcomes of the spans that are the step's own line, ``<step>[ (<row>)]: <outcome>``."""
    own = _own_line(step)
    return [found["outcome"] for span in spans if (found := own.fullmatch(span))]


def items(text: str, step: Step) -> list[str]:
    """Each item of the step's passage: an own line's outcome, or a bare span as written."""
    own = _own_line(step)
    return [
        found["outcome"] if (found := own.fullmatch(span)) else span
        for span in SPAN.findall(expected_answer(text, step))
    ]


def accounted(outcome: str, fragments: tuple[str, ...]) -> bool:
    """Whether fragments, placeholders and separators alone make up the whole of ``outcome``."""
    words = "|".join(re.escape(fragment) for fragment in sorted(set(fragments), key=len)[::-1])
    token = rf"{PLACEHOLDER}|(?<!\w)(?:{words})(?!\w)" if words else PLACEHOLDER
    return re.fullmatch(rf"(?:{SEPARATOR}|{token})*", outcome) is not None


def holds(item: str, fragment: str) -> bool:
    """Whether ``fragment`` is in ``item``, each ``<...>`` placeholder standing for any text.

    A fragment running into a placeholder must start or end there only where the placeholder
    starts or ends the item, so ``skipped, <reason>`` holds any skip but ``skipped, <read> not
    read`` holds none, and ``rested (state <word>)`` doesn't hold ``rested, ...`` in its word.
    A placeholder that is the whole item holds anything.
    """
    literals = re.split(PLACEHOLDER, item)
    if any(fragment in literal for literal in literals):
        return True
    return any(
        re.fullmatch(pattern, fragment, re.DOTALL)
        for first in range(len(literals))
        for last in range(first + 1, len(literals))
        if (pattern := _across(literals, first, last))
    )


def _across(literals: list[str], first: int, last: int) -> str | None:
    """A pattern for text from the end of ``literals[first]`` into ``literals[last]``.

    ``None`` when no such text can start and end where :func:`holds` allows.
    """
    head, tail = literals[first], literals[last]
    heads = [head[cut:] for cut in range(len(head))] or ([""] if first == 0 else [])
    tails = [tail[:cut] for cut in range(1, len(tail) + 1)] or (
        [""] if last == len(literals) - 1 else []
    )
    if not heads or not tails:
        return None
    middle = "".join(f".*{re.escape(literal)}" for literal in literals[first + 1 : last])
    starts = "|".join(re.escape(start) for start in heads)
    ends = "|".join(re.escape(end) for end in tails)
    return f"(?:{starts}){middle}.*(?:{ends})"


def outcome_disagreements(text: str, step: Step) -> list[str]:
    """Say where the step's ``Expected answer:`` items and its runner's outcome words disagree.

    Args:
        text: The run sheet.
        step: The step whose passage is checked.

    Returns:
        One line per disagreement: a fragment of :data:`STEP_OUTCOMES` no item of the passage
        (or of a passage it defers to, or the Steps introduction for a general outcome) holds;
        an own item whose outcome isn't wholly made of the step's fragments,
        :data:`HELPER_WORDS`, placeholders and separators, unless
        :data:`INLINE_OUTCOMES` exempts it; and an exemption whose item is gone or no longer
        needs it.
    """
    spans = SPAN.findall(expected_answer(text, step))
    searched = [
        item for passage in (step, *DEFERS_TO.get(step, ())) for item in items(text, passage)
    ]
    introduced = general_spans(text)
    found = [
        f"{step.name}: no item holds {fragment!r}"
        for fragment in STEP_OUTCOMES[step]
        if not any(holds(item, fragment) for item in searched)
        and not (fragment in GENERAL_OUTCOMES and any(holds(i, fragment) for i in introduced))
    ]
    own = own_outcomes(step, spans)
    fragments = (*STEP_OUTCOMES[step], *HELPER_WORDS)
    for outcome in own:
        exempt = (step, outcome) in INLINE_OUTCOMES
        if accounted(outcome, fragments) and exempt:
            found.append(f"{step.name}: stale exemption, fragments account for {outcome!r}")
        elif not accounted(outcome, fragments) and not exempt:
            found.append(f"{step.name}: no outcome of the step accounts for {outcome!r}")
    found.extend(
        f"{step.name}: stale exemption, no item reads {outcome!r}"
        for exempt_step, outcome in INLINE_OUTCOMES
        if exempt_step == step and outcome not in own
    )
    return found


def warning_differences(text: str) -> list[str]:
    """What keeps the repeated warnings' marked copies from being one wording each.

    A copy is the text between ``<!-- copy <id> -->`` and ``<!-- end copy -->``, compared with
    the first copy of its id after collapsing whitespace, so a copy may wrap and indent as its
    list does. Reported: a copy that differs from its id's first, a count other than
    :data:`REPEATED_WARNINGS` gives, an id the table lacks, and a marker never closed, opened
    inside another copy, or closing none.
    """
    differences: list[str] = []
    copies: dict[str, list[str]] = {}
    open_warning: str | None = None
    start = 0
    for marker in COPY_MARKER.finditer(text):
        if marker["end"] is None:
            if open_warning is not None:
                differences.append(f"{open_warning}: a copy opened inside it is never closed")
            open_warning, start = marker["warning"], marker.end()
        elif open_warning is None:
            differences.append("an end copy marker closes no copy")
        else:
            copies.setdefault(open_warning, []).append(
                " ".join(text[start : marker.start()].split())
            )
            open_warning = None
    if open_warning is not None:
        differences.append(f"{open_warning}: a copy is never closed")
    for warning in sorted(REPEATED_WARNINGS.keys() | copies.keys()):
        found = copies.get(warning, [])
        if warning not in REPEATED_WARNINGS:
            differences.append(f"{warning}: not in REPEATED_WARNINGS")
            continue
        if len(found) != REPEATED_WARNINGS[warning]:
            differences.append(
                f"{warning}: expected {REPEATED_WARNINGS[warning]} copies, found {len(found)}"
            )
        differences.extend(
            f"{warning}: copy {number} differs from copy 1"
            for number, copy in enumerate(found[1:], start=2)
            if copy != found[0]
        )
    return differences


def resolves(path: str) -> bool:
    """Whether ``module.name[.name]`` names an attribute of a ``final_gate`` module."""
    module, *names = path.split(".")
    found: object = importlib.import_module(f"tests.integration.final_gate.{module}")
    for name in names:
        if not hasattr(found, name):
            return False
        found = getattr(found, name)
    return callable(found)


def defined_options(capsys: pytest.CaptureFixture[str]) -> set[str]:
    """Every option ``parse_arguments`` defines, read from its help, ``--help`` apart."""
    with pytest.raises(SystemExit):
        parse_arguments(["--help"])
    return set(re.findall(r"--[a-z][a-z-]*", capsys.readouterr().out)) - {"--help"}


def test_the_steps_section_lists_the_tools_steps_by_name_in_its_order() -> None:
    assert step_names(read_run_sheet()) == [step.name for step in STEPS]


def test_the_transfers_sit_between_the_product_step_and_the_closing_xsp_orders() -> None:
    names = step_names(read_run_sheet())

    deposit = names.index(DEPOSIT.name)
    assert names[deposit - 1] == PRODUCT_ORDER.name
    assert names[deposit + 1] == WITHDRAWAL.name
    assert names[deposit + 2] == INTERNAL_TRANSFER.name
    assert names[deposit + 3] == XSP_BUY.name
    assert names[deposit + 3 :] == [step.name for step in STEPS if step in INDEX_OPTION_STEPS]


def test_a_section_appended_after_the_steps_changes_no_step() -> None:
    # GIVEN the run sheet with a later section whose top-level items aren't steps
    text = read_run_sheet()
    appended = f"{text}\n## A later section\n\n- not a step — appended later\n"

    # THEN the Steps section still gives the tool's steps, and only them
    assert step_names(appended) == step_names(text) == [step.name for step in STEPS]


@pytest.mark.parametrize("step", STEPS, ids=lambda step: step.name)
def test_each_step_has_its_purpose_safeguard_session_and_expected_answer(step: Step) -> None:
    nested = dict(step_items(read_run_sheet()))[step.name]

    for label in NESTED_LABELS:
        nested_line = rf"  - {re.escape(label)}(?: |$)"
        assert any(re.match(nested_line, line) for line in nested), label


def test_the_outcome_table_maps_every_step() -> None:
    assert set(STEP_OUTCOMES) == set(STEPS)


@pytest.mark.parametrize("step", STEPS, ids=lambda step: step.name)
def test_each_steps_expected_answer_agrees_with_its_runners_outcome_words(step: Step) -> None:
    assert outcome_disagreements(read_run_sheet(), step) == []


def test_a_general_outcome_missing_from_the_steps_introduction_is_reported() -> None:
    # GIVEN the introduction without the settled-cash skip, which the limit buy leaves to it
    cash = skipped(CASH_SHORT).words
    text = planted(f"as `{cash}` when", "as a cash skip when")

    assert outcome_disagreements(text, LIMIT_BUY) == [f"limit buy: no item holds {cash!r}"]


def test_the_step_line_format_doesnt_state_a_general_outcome() -> None:
    # GIVEN a general outcome with a colon, which `<step>: <outcome>` would hold
    planted = "skipped, planted: reason"

    assert not any(holds(span, planted) for span in general_spans(read_run_sheet()))


@pytest.mark.parametrize("path", sorted(set(INLINE_OUTCOMES.values())))
def test_each_exemption_names_the_tool_function_that_composes_its_words(path: str) -> None:
    assert resolves(path)


LIMIT_BUY_ITEM = f"`{LIMIT_BUY.name}: {RESTED}`"
XSP_BUY_ITEM = f"`{XSP_BUY.name}: rested (state <word>), cancel confirmed`"


def planted(old: str, new: str) -> str:
    """The run sheet with its one ``old`` replaced by ``new``."""
    text = read_run_sheet()
    assert text.count(old) == 1
    return text.replace(old, new)


def test_a_reworded_item_is_reported_both_ways() -> None:
    # GIVEN the limit buy's item reworded
    text = planted(LIMIT_BUY_ITEM, f"`{LIMIT_BUY.name}: rested, cancellation confirmed`")

    # THEN its fragment is missing, and its item holds words no fragment accounts for
    assert outcome_disagreements(text, LIMIT_BUY) == [
        f"limit buy: no item holds {RESTED!r}",
        "limit buy: no outcome of the step accounts for 'rested, cancellation confirmed'",
    ]


def test_an_item_naming_another_steps_fragment_is_reported() -> None:
    other = skipped(stock_section.NO_POSITION).words
    text = planted(LIMIT_BUY_ITEM, f"{LIMIT_BUY_ITEM}, or `{LIMIT_BUY.name}: {other}`")

    assert outcome_disagreements(text, LIMIT_BUY) == [
        f"limit buy: no outcome of the step accounts for {other!r}"
    ]


def test_an_item_with_fixed_text_beside_its_fragment_is_reported() -> None:
    text = planted(LIMIT_BUY_ITEM, f"`{LIMIT_BUY.name}: {RESTED}, then filled`")

    assert outcome_disagreements(text, LIMIT_BUY) == [
        f"limit buy: no outcome of the step accounts for {f'{RESTED}, then filled'!r}"
    ]


def test_a_fragment_found_through_a_placeholder_agrees() -> None:
    text = planted(LIMIT_BUY_ITEM, f"`{LIMIT_BUY.name}: <outcome>`")

    assert outcome_disagreements(text, LIMIT_BUY) == []


@pytest.mark.parametrize(
    ("span", "fragment", "found"),
    [
        ("skipped, <reason>", skipped(XSP_HELD_BACK).words, True),
        ("<word>, cancel confirmed", RESTED, True),
        ("rested, <how>", RESTED, True),
        ("a <b> c <d> e", "a x c y e", True),
        ("<outcome>", RESTED, True),
        ("a <b> c", "x y", False),
        ("skipped, <read> not read, <exception type>", skipped(CASH_SHORT).words, False),
        ("rested, <how> later", RESTED, False),
        ("earlier <how>, cancel confirmed", RESTED, False),
        ("rested (state <word>), cancel confirmed", RESTED, False),
        ("rested, cancelled", RESTED, False),
    ],
)
def test_a_placeholder_stands_for_any_text_when_a_fragment_is_looked_for(
    span: str, fragment: str, found: bool
) -> None:
    assert holds(span, fragment) is found


def test_an_exemption_whose_item_was_reworded_is_stale() -> None:
    text = planted(XSP_BUY_ITEM, f"`{XSP_BUY.name}: rested (state <word>), cancel sent`")

    assert outcome_disagreements(text, XSP_BUY) == [
        "XSP buy limit: no outcome of the step accounts for 'rested (state <word>), cancel sent'",
        "XSP buy limit: stale exemption, no item reads 'rested (state <word>), cancel confirmed'",
    ]


def test_an_exemption_whose_item_was_removed_is_stale() -> None:
    text = planted(XSP_BUY_ITEM, "an answer")

    assert outcome_disagreements(text, XSP_BUY) == [
        "XSP buy limit: stale exemption, no item reads 'rested (state <word>), cancel confirmed'",
    ]


def test_an_exemption_of_an_item_its_fragments_account_for_is_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN an exemption of the limit buy's item, which its fragment already accounts for
    exempting = {**INLINE_OUTCOMES, (LIMIT_BUY, RESTED): "stock_section.StockSection._limit_buy"}
    monkeypatch.setattr(sys.modules[__name__], "INLINE_OUTCOMES", exempting)

    assert outcome_disagreements(read_run_sheet(), LIMIT_BUY) == [
        f"limit buy: stale exemption, fragments account for {RESTED!r}"
    ]


@pytest.mark.parametrize(
    "threshold",
    [
        f"at least {DAYS_OUT} days out (`DAYS_OUT`)",
        f"at least ${MIN_BID} (`MIN_BID`)",
        f"at most ${COST_CAP} (`COST_CAP`)",
        f"at least {STOP_TICKS} ticks above the ask (`STOP_TICKS`)",
        f"at most ${SCHEDULE_COST_CAP.normalize():f} (`SCHEDULE_COST_CAP`)",
        f"at most ${OFF_TICK_COST_CAP.normalize():f} (`OFF_TICK_COST_CAP`)",
        f"{OFF_TICK_PRICE} (`OFF_TICK_PRICE`)",
        f"at least ${2 * SCHEDULE_HELD_PRICE}, twice ${SCHEDULE_HELD_PRICE}",
    ],
)
def test_the_run_sheet_gives_each_pick_threshold_as_its_constant_holds_it(threshold: str) -> None:
    assert threshold in " ".join(read_run_sheet().split())


def test_the_run_sheet_gives_the_other_option_orders_cash_as_the_cost_cap() -> None:
    text = " ".join(read_run_sheet().split())

    (figure,) = re.findall(
        r"option orders other than the SPX debit spreads off the tick and at \$3\.05 each cost at "
        r"most \$(\d+)",
        text,
    )

    assert int(figure) == COST_CAP


def test_the_settled_cash_asked_covers_the_controls_hold_and_a_spreads_cap() -> None:
    # The off-tick spread's cash check may still see the on-tick control's hold, up to COST_CAP.
    figures = re.findall(r"about \$(\d+) settled", " ".join(read_run_sheet().split()))
    needed = COST_CAP + max(SCHEDULE_COST_CAP, OFF_TICK_COST_CAP)

    assert figures
    assert all(needed < int(about) <= needed + 10 for about in figures)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("STATE_WAIT_SECONDS", STATE_WAIT_SECONDS),
        ("HOLD_SECONDS", HOLD_SECONDS),
        ("INTERNAL_TRANSFERS_A_DAY", INTERNAL_TRANSFERS_A_DAY),
        ("READ_BACK_SECONDS", READ_BACK_SECONDS),
        ("RELEASE_SECONDS", RELEASE_SECONDS),
    ],
)
def test_the_run_sheet_gives_each_wait_and_limit_it_names_as_its_constant_holds_it(
    name: str, value: int
) -> None:
    named = re.findall(rf"(\d+) [a-z ]+ \(`{name}`\)", " ".join(read_run_sheet().split()))

    assert named
    assert set(named) == {str(value)}


def test_the_spreads_screen_note_gives_the_hold_as_its_constant_holds_it() -> None:
    assert f"held for {HOLD_SECONDS} seconds after it rests" in read_run_sheet()


@pytest.mark.parametrize("line", [WAIT_LINE, NOT_BACK_LINE])
def test_the_run_sheet_gives_each_held_cash_line_as_the_tool_writes_it(line: str) -> None:
    assert f"`{line}`" in " ".join(read_run_sheet().split())


@pytest.mark.parametrize("term", NAMED_TERMS)
def test_the_run_sheet_names_the_fixed_issues_the_step_labels_and_account_id(
    term: str,
) -> None:
    assert names_term(read_run_sheet(), term)


def test_the_run_sheet_names_every_option_the_command_defines(
    capsys: pytest.CaptureFixture[str],
) -> None:
    options = defined_options(capsys)
    text = read_run_sheet()

    assert "--only" in options
    assert [option for option in sorted(options) if not names_term(text, option)] == []


def test_the_crypto_gates_section_orders_the_gates_and_says_when_90_is_still_owed() -> None:
    # Wrapped prose: one space between words, whatever the line breaks and indents.
    gates = " ".join(" ".join(section(read_run_sheet(), CRYPTO_GATES_HEADING)).split())

    positions = [gates.find(gate) for gate in CRYPTO_GATES_IN_ORDER]
    assert -1 not in positions, positions
    assert positions == sorted(positions)
    assert "--only crypto" in gates
    assert "still owed" in gates


def test_each_repeated_warning_keeps_its_copies_in_one_wording() -> None:
    assert warning_differences(read_run_sheet()) == []


def marked(warning: str, nth: int = 1) -> re.Pattern[str]:
    """The ``nth`` copy of ``warning``: its markers and, in group ``text``, what they enclose."""
    before = rf"(?:<!-- copy {warning} -->.*?){{{nth - 1}}}"
    return re.compile(
        rf"(?P<before>{before})(?P<open><!-- copy {warning} -->)(?P<text>.*?)"
        r"(?P<close><!-- end copy -->)",
        re.DOTALL,
    )


def test_a_word_changed_in_one_copy_is_reported_by_its_warning_and_copy() -> None:
    # GIVEN the second re-run transfer copy with its first word changed
    copy = marked("rerun-transfers", nth=2)
    text = copy.sub(
        lambda found: (
            found.expand(r"\g<before>\g<open>")
            + re.sub(r"\S+", "changed", found["text"], count=1)
            + found["close"]
        ),
        read_run_sheet(),
        count=1,
    )

    assert warning_differences(text) == ["rerun-transfers: copy 2 differs from copy 1"]


def test_a_copy_without_its_markers_is_reported_by_its_count() -> None:
    # GIVEN the first XSP open-order copy left in the text with its markers removed
    text = marked("xsp-open-order").sub(r"\g<before>\g<text>", read_run_sheet(), count=1)

    assert warning_differences(text) == ["xsp-open-order: expected 2 copies, found 1"]


def test_an_unclosed_marker_is_reported() -> None:
    # GIVEN the run sheet without its last end marker, the last re-run transfer copy's
    text = read_run_sheet()
    end = text.rindex("<!-- end copy -->")
    text = text[:end] + text[end + len("<!-- end copy -->") :]

    assert warning_differences(text) == [
        "rerun-transfers: a copy is never closed",
        "rerun-transfers: expected 3 copies, found 2",
    ]


def test_a_copy_opened_inside_another_is_reported() -> None:
    # GIVEN the first re-run transfer copy left open where the second one starts
    text = marked("rerun-transfers").sub(r"\g<before>\g<open>\g<text>", read_run_sheet(), count=1)

    assert warning_differences(text) == [
        "rerun-transfers: a copy opened inside it is never closed",
        "rerun-transfers: expected 3 copies, found 2",
    ]


def test_an_end_marker_closing_no_copy_is_reported() -> None:
    text = f"{read_run_sheet()}\n<!-- end copy -->\n"

    assert warning_differences(text) == ["an end copy marker closes no copy"]


def test_a_warning_the_table_lacks_is_reported() -> None:
    text = f"{read_run_sheet()}\nSee <!-- copy another -->this<!-- end copy -->.\n"

    assert warning_differences(text) == ["another: not in REPEATED_WARNINGS"]


def test_a_copy_wrapped_across_lines_and_list_indentation_compares_equal() -> None:
    # GIVEN the first XSP open-order copy broken after every word and indented as a list item
    text = marked("xsp-open-order").sub(
        lambda found: (
            found.expand(r"\g<before>\g<open>")
            + "\n    "
            + found["text"].replace(" ", "\n      ")
            + "\n  "
            + found["close"]
        ),
        read_run_sheet(),
        count=1,
    )

    assert text != read_run_sheet()
    assert warning_differences(text) == []

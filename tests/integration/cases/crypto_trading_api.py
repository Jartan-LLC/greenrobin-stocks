"""Read cases and never-call entries of the official Crypto Trading API area (#86).

``set_crypto_api_keys`` and ``save_crypto_api_keys`` are never called: they set or store
the official API's credentials, the session kind. The official-API placements, the
cancel and cancel-all are never called either: they place or cancel orders, the order kind.
``post_crypto_api_raw`` is never called: it can place an order.

Every case first loads the owner's key file from its default place, beside the stored session;
how that load ends sets the case's mode for the call:

- Owner mode, the file loads: the case calls its read with real inputs. The by-symbols case
  takes every pair's symbol from the all-pairs case, the pairs Robinhood doesn't trade
  included; the best-bid-ask case takes only the tradable pairs' symbols, since Robinhood
  refuses the whole request for a pair it doesn't quote. The estimated-price case takes the
  first tradable pair quoted in USD, its minimum order size and the ``"ask"`` side. No case
  caps the count: past Robinhood's limit of 100 symbols, the best-bid-ask case fails with its
  refusal. The order-info case takes the first order the order-list case read (with no order, the
  run reports it ``skipped: nothing to read`` through its source), and fails with
  ``LookupError`` when that order has no id. The load case returns what the load returns.
  The raw GET case reads v2's best bid and ask for ``BTC-USD``, an endpoint the library
  doesn't wrap. The sign case signs that GET with the owner's keys and sends nothing.
- No-access mode, no key file: the load case returns ``NoKeyFile``. A read case writes the
  fake keys from ``tests/crypto_trading_api/support.py`` to a key file under its temporary
  directory, loads it, and calls its read with fixed public inputs (the order-info case a
  zero UUID, an order no account holds), so its own signed GET reaches Robinhood with keys
  no credential matches. Robinhood's 401 is the expected answer: the case returns
  ``NoAccessRefused``. An answer the read returns raises ``FakeKeysAccepted``, and any other
  exception, a 403 above all, fails the case with its type and status. The sign case signs
  with the made-up keys, sends nothing and returns the headers.

Every request either mode sends is a signed GET. The fake key file is the only file
written, and the owner's key file is never written. Importing this module reads no file
and reaches no network.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from greenrobin_stocks import (
    Client,
    CryptoApiKeysRefusedError,
    CryptoApiOrder,
    CryptoApiTradingPair,
)
from greenrobin_stocks._crypto_trading_api.keyfile import KEY_FILE_FORMAT, KEY_FILE_VERSION
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase

NO_ACCESS_SYMBOL = "BTC-USD"
NO_ACCESS_QUANTITY = "1"
NO_ACCESS_SIDE = "ask"
NO_ACCESS_ORDER_ID = "00000000-0000-0000-0000-000000000000"
RAW_PATH = "/api/v2/crypto/marketdata/best_bid_ask/?symbol=BTC-USD"

PAIRS_CASE = "get_crypto_api_trading_pairs"
ORDERS_CASE = "get_all_crypto_api_orders"
_FAKE_KEY_FILE = "fake.crypto-api-keys.json"
_TRADABLE = "tradable"


@dataclass(frozen=True)
class NoKeyFile:
    """The load case's value when the owner has no key file: the missing-file path ran."""


@dataclass(frozen=True)
class NoAccessRefused:
    """A read case's value in no-access mode: Robinhood refused the made-up keys."""


class FakeKeysAccepted(Exception):  # noqa: N818 -- a failed case
    """A read returned an answer to made-up keys that no credential can match."""


def loads_owner_keys(client: Client) -> bool:
    """Load the key file at its default place; ``False`` when there is none.

    The final-gate tool's official API section loads the owner's keys through it too.
    """
    try:
        client.load_crypto_api_keys()
    except FileNotFoundError:
        return False
    return True


def _load_fake_keys(ctx: CaseContext) -> None:
    path = ctx.tmp_dir / _FAKE_KEY_FILE
    keys = {
        "format": KEY_FILE_FORMAT,
        "version": KEY_FILE_VERSION,
        "api_key": FAKE_API_KEY,
        "private_key": FAKE_PRIVATE_KEY,
    }
    path.write_text(json.dumps(keys), encoding="utf-8")
    ctx.client.load_crypto_api_keys(path=path)


def _no_access(ctx: CaseContext, read: Callable[[Client], object]) -> NoAccessRefused:
    _load_fake_keys(ctx)
    try:
        read(ctx.client)
    except CryptoApiKeysRefusedError:
        return NoAccessRefused()
    raise FakeKeysAccepted


def _case(
    fixed: Callable[[Client], object], owner: Callable[[CaseContext], object] | None = None
) -> Callable[[CaseContext], object]:
    """A case calling ``owner`` with the owner's keys, or ``fixed`` with made-up ones.

    ``fixed`` takes no input from a source, so a read without inputs serves both modes.
    """

    def call(ctx: CaseContext) -> object:
        # Decided outside the handler, so nothing the read raises chains the missing file.
        if not loads_owner_keys(ctx.client):
            return _no_access(ctx, fixed)
        return owner(ctx) if owner is not None else fixed(ctx.client)

    return call


def _load_keys(ctx: CaseContext) -> NoKeyFile | None:
    return None if loads_owner_keys(ctx.client) else NoKeyFile()


def _sign(ctx: CaseContext) -> dict[str, str]:
    if not loads_owner_keys(ctx.client):
        _load_fake_keys(ctx)
    return ctx.client.sign_crypto_api_request("GET", RAW_PATH)


def _source_symbols(ctx: CaseContext, *, tradable_only: bool = False) -> list[str]:
    pairs = cast("list[CryptoApiTradingPair]", ctx.source_value)
    return [
        pair.symbol
        for pair in pairs
        if pair.symbol is not None and (not tradable_only or pair.status == _TRADABLE)
    ]


def _owner_estimate(ctx: CaseContext) -> object:
    pairs = cast("list[CryptoApiTradingPair]", ctx.source_value)
    usd = next(
        (
            pair
            for pair in pairs
            if pair.status == _TRADABLE
            and pair.quote_code == "USD"
            and pair.symbol is not None
            and pair.min_order_size is not None
        ),
        None,
    )
    if usd is None or usd.symbol is None or usd.min_order_size is None:
        msg = "no tradable USD pair with a symbol and a minimum order size"
        raise LookupError(msg)
    return ctx.client.get_crypto_api_estimated_price(usd.symbol, usd.min_order_size, "ask")


def _owner_order_info(ctx: CaseContext) -> object:
    first = cast("list[CryptoApiOrder]", ctx.source_value)[0]
    if first.id is None:
        msg = "the first listed order has no id"
        raise LookupError(msg)
    return ctx.client.get_crypto_api_order_info(first.id)


CASES: tuple[ReadCase, ...] = (
    ReadCase("load_crypto_api_keys", _load_keys),
    ReadCase("get_crypto_api_account", _case(lambda client: client.get_crypto_api_account())),
    ReadCase(PAIRS_CASE, _case(lambda client: client.get_crypto_api_trading_pairs())),
    ReadCase("get_crypto_api_holdings", _case(lambda client: client.get_crypto_api_holdings())),
    ReadCase(
        "get_crypto_api_trading_pairs_by_symbols",
        _case(
            lambda client: client.get_crypto_api_trading_pairs_by_symbols(NO_ACCESS_SYMBOL),
            lambda ctx: ctx.client.get_crypto_api_trading_pairs_by_symbols(_source_symbols(ctx)),
        ),
        source=PAIRS_CASE,
    ),
    ReadCase(
        "get_crypto_api_best_bid_ask",
        _case(
            lambda client: client.get_crypto_api_best_bid_ask(NO_ACCESS_SYMBOL),
            lambda ctx: ctx.client.get_crypto_api_best_bid_ask(
                _source_symbols(ctx, tradable_only=True)
            ),
        ),
        source=PAIRS_CASE,
    ),
    ReadCase(
        "get_crypto_api_estimated_price",
        _case(
            lambda client: client.get_crypto_api_estimated_price(
                NO_ACCESS_SYMBOL, NO_ACCESS_QUANTITY, NO_ACCESS_SIDE
            ),
            _owner_estimate,
        ),
        source=PAIRS_CASE,
    ),
    ReadCase(ORDERS_CASE, _case(lambda client: client.get_all_crypto_api_orders())),
    ReadCase(
        "get_all_open_crypto_api_orders",
        _case(lambda client: client.get_all_open_crypto_api_orders()),
    ),
    ReadCase(
        "get_crypto_api_order_info",
        _case(
            lambda client: client.get_crypto_api_order_info(NO_ACCESS_ORDER_ID),
            _owner_order_info,
        ),
        source=ORDERS_CASE,
    ),
    ReadCase("get_crypto_api_raw", _case(lambda client: client.get_crypto_api_raw(RAW_PATH))),
    ReadCase("sign_crypto_api_request", _sign),
)
NEVER_CALL: tuple[NeverCall, ...] = (
    NeverCall("set_crypto_api_keys", Kind.SESSION),
    NeverCall("save_crypto_api_keys", Kind.SESSION),
    NeverCall("order_crypto_api_market", Kind.ORDER),
    NeverCall("order_crypto_api_limit", Kind.ORDER),
    NeverCall("order_crypto_api_stop_loss", Kind.ORDER),
    NeverCall("order_crypto_api_stop_limit", Kind.ORDER),
    NeverCall("cancel_crypto_api_order", Kind.ORDER),
    NeverCall("cancel_all_crypto_api_orders", Kind.ORDER),
    NeverCall("post_crypto_api_raw", Kind.ORDER),
)

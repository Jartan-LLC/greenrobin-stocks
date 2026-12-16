"""Crypto orders read through the official Crypto Trading API: the list, the open ones, one by id.

Every call is signed through ``signed``, and none falls back to the app's private crypto
endpoints or the session's request path. The list and the by-id read use v2
(``ORDERS_PATH``), since v1's reads don't see the orders v1 places. v2's list and by-id read
take the account's number, so each call that uses them first reads the account the keys belong
to, every time, and takes only its ``account_number`` (``read_account_number``, in ``reads``).

The order list reads every page, with the filters given as one ``OrderFilters``, which checks
them and writes the list's query; the open orders are the unfiltered list's orders in every state
not in ``ENDED_STATES``, read with a first page of ``OPEN_ORDERS_PAGE_SIZE`` through v2's
``limit`` and the pages its ``next`` links lead to, or at v2's default page size when Robinhood
refuses the first page's ``limit``.
"""

import contextlib
import datetime
from dataclasses import dataclass

from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore
from greenrobin_stocks._crypto_trading_api.order_models import CryptoApiOrder
from greenrobin_stocks._crypto_trading_api.order_vocabulary import (
    ENDED_STATES,
    ORDER_STATES,
    ORDER_TYPES,
    ORDERS_PATH,
    SIDES,
    CryptoApiOrderState,
    CryptoApiOrderType,
    CryptoApiSide,
)
from greenrobin_stocks._crypto_trading_api.reads import read_account_number
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST, checked_path
from greenrobin_stocks._crypto_trading_api.signed import (
    signed_exchange,
    signed_pages,
    signed_request,
)
from greenrobin_stocks._inputs.time_input import check_instant
from greenrobin_stocks._market_data import normalize_symbol
from greenrobin_stocks._models.base import build
from greenrobin_stocks._orders.choices import check_choice
from greenrobin_stocks._orders.ids import check_order_id
from greenrobin_stocks._orders.reads import order_of_read
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._request.entries import Answer
from greenrobin_stocks._request.errors import RequestRefusedError, UnexpectedResponseError

# The open orders' first page size through v2's ``limit``: a chosen value, tied to no other
# limit, revisable. Unmeasured live, and v2's published reference lists ``limit`` for v1's order
# list only, so v2 may refuse it (the read falls back) or ignore it.
OPEN_ORDERS_PAGE_SIZE = 100
# The statuses of a refused ``limit``: the first page is then sent once more without it.
_LIMIT_REFUSED = frozenset({400, 422})


def _text(value: object, name: str) -> str | None:
    if value is None or isinstance(value, str):
        return value
    msg = f"{name} must be a str or None, not {type(value).__name__}"
    raise TypeError(msg)


def _instant(value: object, name: str) -> str | None:
    return None if value is None else check_instant(value, name)


def _symbol(value: object) -> str | None:
    text = _text(value, "symbol")
    return None if text is None else normalize_symbol(text)


def _chosen(value: object, name: str, values: tuple[str, ...]) -> str | None:
    text = _text(value, name)
    return None if text is None else check_choice(text, name, values)


@dataclass(frozen=True, slots=True, kw_only=True)
class OrderFilters:
    """The order list's filters, as the caller gave them, each ``None`` when not given.

    The fields are ``get_all_crypto_api_orders``' keyword parameters, in its signature's order.
    """

    created_at_start: object = None
    created_at_end: object = None
    updated_at_start: object = None
    updated_at_end: object = None
    symbol: object = None
    side: object = None
    order_type: object = None
    state: object = None

    def query(self) -> dict[str, str]:
        """Return the list's query for the filters given, each checked, in field order.

        Raises:
            TypeError: A time bound is a naive ``datetime`` or isn't a ``datetime``, a
                ``datetime.date`` or a ``str``, or another filter isn't ``None`` and isn't a
                ``str``.
            ValueError: A time bound is an empty or blank string, or a ``datetime`` outside the
                years 1 to 9999 once in UTC; ``symbol`` is empty after trimming or holds a
                comma; or a ``side``, ``order_type`` or ``state`` isn't one of the official
                API's values.
        """
        # A tuple's items are evaluated in order, so the first filter refused is the first in
        # the signature, and the query's keys keep that order.
        written = (
            ("created_at_start", _instant(self.created_at_start, "created_at_start")),
            ("created_at_end", _instant(self.created_at_end, "created_at_end")),
            ("updated_at_start", _instant(self.updated_at_start, "updated_at_start")),
            ("updated_at_end", _instant(self.updated_at_end, "updated_at_end")),
            ("symbol", _symbol(self.symbol)),
            ("side", _chosen(self.side, "side", SIDES)),
            ("type", _chosen(self.order_type, "order_type", ORDER_TYPES)),
            ("state", _chosen(self.state, "state", ORDER_STATES)),
        )
        return {key: value for key, value in written if value is not None}


def _filtered_orders(state: ClientState, filters: OrderFilters) -> Routine[list[CryptoApiOrder]]:
    query = filters.query()
    number = yield from read_account_number(state)
    items = yield from signed_pages(state, ORDERS_PATH, params={"account_number": number, **query})
    return [build(CryptoApiOrder, item) for item in items]


def _is_open(item: JSONValue) -> bool:
    """Say whether a raw order counts as open: anything but an object whose ``state`` is ended.

    An absent, unlisted or non-text state counts as open, so no resting order is left unseen;
    an item that isn't an object, or whose state isn't text, is then built and raises.
    """
    if not isinstance(item, dict):
        return True
    order_state = item.get("state")
    return not isinstance(order_state, str) or order_state not in ENDED_STATES


def open_items(state: ClientState, *, page_size: int | None = None) -> Routine[list[JSONValue]]:
    # The whole list rather than v2's state filter, which refuses a state its own spec lists
    # (pending), so it can't be trusted to cover an order in every state. Only the open items
    # are returned for building, so an ended order the model can't read doesn't stop the read.
    # The list is the account's whole crypto order history, the app's orders included, and each
    # page costs one GET against Robinhood's rate limit (100 requests a minute). With a
    # ``page_size``, the first page asks for that size through v2's ``limit`` and later pages
    # follow its ``next`` link as given; without one, cancel-all's call, Robinhood's default
    # page size.
    number = yield from read_account_number(state)
    on_account = {"account_number": number}
    if page_size is None:
        items = yield from signed_pages(state, ORDERS_PATH, params=on_account)
    else:
        items = yield from _sized_pages(state, on_account, page_size)
    return [item for item in items if _is_open(item)]


def _sized_pages(
    state: ClientState, on_account: dict[str, str], page_size: int
) -> Routine[list[JSONValue]]:
    # The first page goes alone: signed_pages can't tell its refusal from a later page's, and
    # only the first page's refused ``limit`` is sent again.
    sized = {**on_account, "limit": str(page_size)}
    try:
        first = yield from signed_request(state, "GET", ORDERS_PATH, params=sized)
    except RequestRefusedError as refused:
        if refused.status not in _LIMIT_REFUSED:
            raise
    else:
        return (yield from _first_and_following(state, first))
    # Sent once the handler has exited, so a refusal of the resend chains nothing.
    return (yield from signed_pages(state, ORDERS_PATH, params=on_account))


def _first_and_following(state: ClientState, first: JSONValue) -> Routine[list[JSONValue]]:
    """Return the first page's results, then those of every page its ``next`` link leads to."""
    if not isinstance(first, dict) or not isinstance(results := first.get("results"), list):
        raise _unusable(first, "page has no results list")
    link = first.get("next")
    if link is None or link == "":
        return results
    following = yield from signed_pages(state, _next_path(link, first))
    return [*results, *following]


def _next_path(link: JSONValue, first: JSONValue) -> str:
    """Return the path of the first page's ``next`` link, refusing one off the official paths.

    The character after the host must be ``/``, so no userinfo, port or other host follows
    it; the path must pass ``checked_path``, so the keys sign nothing outside ``/api/``.
    """
    if isinstance(link, str) and link.startswith(OFFICIAL_HOST + "/"):
        with contextlib.suppress(ValueError):
            return checked_path(link.removeprefix(OFFICIAL_HOST))
    raise _unusable(first, "next link refused")


def _unusable(first: JSONValue, detail: str) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="GET", url=OFFICIAL_HOST + ORDERS_PATH, body=first, detail=detail
    )


def _open_orders(state: ClientState) -> Routine[list[CryptoApiOrder]]:
    items = yield from open_items(state, page_size=OPEN_ORDERS_PAGE_SIZE)
    return [build(CryptoApiOrder, item) for item in items]


def _order_path(checked: str) -> str:
    return f"{ORDERS_PATH}{checked}/"


def read_order_answer(state: ClientState, checked: str) -> Routine[Answer]:
    """Read the order ``checked``, an id already checked, on the keys' account; unbuilt."""
    number = yield from read_account_number(state)
    return (
        yield from signed_exchange(
            state, "GET", _order_path(checked), params={"account_number": number}
        )
    )


def _order_info(state: ClientState, order_id: object) -> Routine[CryptoApiOrder]:
    checked = check_order_id(order_id)
    answer = yield from read_order_answer(state, checked)
    return order_of_read(
        answer, lambda value: build(CryptoApiOrder, value), url=OFFICIAL_HOST + _order_path(checked)
    )


class SyncMethods(SyncCore):
    """The official Crypto Trading API order reads on ``Client``."""

    def get_all_crypto_api_orders(  # noqa: PLR0913 -- one keyword per filter the API takes
        self,
        *,
        created_at_start: str | datetime.date | None = None,
        created_at_end: str | datetime.date | None = None,
        updated_at_start: str | datetime.date | None = None,
        updated_at_end: str | datetime.date | None = None,
        symbol: str | None = None,
        side: CryptoApiSide | None = None,
        order_type: CryptoApiOrderType | None = None,
        state: CryptoApiOrderState | None = None,
    ) -> list[CryptoApiOrder]:
        """Read every crypto order on the API's account, or those matching the filters you give.

        The account's number is read first, from the account the API keys belong to; the orders
        are read on that account. Every page is read, and the orders come back as Robinhood
        lists them. Each filter is sent only when given.

        It includes the orders placed in the Robinhood app or through the library's other
        crypto order methods, such as ``order_buy_crypto_limit``: Robinhood keeps them in the
        same order history.

        Each time bound takes a ``datetime`` with a time zone, sent in UTC; a
        ``datetime.date``, meaning midnight UTC that day; or an ISO 8601 string, sent as
        given with surrounding whitespace removed.

        Args:
            created_at_start: Only orders placed at or after this time.
            created_at_end: Only orders placed at or before this time.
            updated_at_start: Only orders last changed at or after this time.
            updated_at_end: Only orders last changed at or before this time.
            symbol: Only orders for this pair, such as ``"BTC-USD"``; trimmed and
                upper-cased.
            side: Only ``"buy"`` or only ``"sell"`` orders.
            order_type: Only orders of this kind: ``"limit"``, ``"market"``,
                ``"stop_limit"`` or ``"stop_loss"``; sent as the API's ``type`` filter.
            state: Only orders in this state: ``"open"``, ``"canceled"``,
                ``"partially_filled"``, ``"filled"`` or ``"failed"``.

        Returns:
            The orders; ``[]`` when there are none.

        Raises:
            TypeError: A time bound is a ``datetime`` without a time zone or isn't a
                ``datetime``, a ``datetime.date`` or a ``str``, or another filter isn't
                ``None`` and isn't a ``str``.
            ValueError: A time bound is an empty or blank string, or a ``datetime`` outside
                the years 1 to 9999 once in UTC; ``symbol`` is empty after trimming or holds a
                comma; or ``side``, ``order_type`` or ``state`` isn't one of its values.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or a page with another
                status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the account
                answer isn't JSON or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: An order holds a value its model can't read.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        filters = OrderFilters(
            created_at_start=created_at_start,
            created_at_end=created_at_end,
            updated_at_start=updated_at_start,
            updated_at_end=updated_at_end,
            symbol=symbol,
            side=side,
            order_type=order_type,
            state=state,
        )
        return self._run(_filtered_orders(self._state, filters))

    def get_all_open_crypto_api_orders(self) -> list[CryptoApiOrder]:
        """Read every open crypto order on the API's account.

        The account's number is read first, from the account the API keys belong to; the orders
        are read on that account. Every page of the order list is read, unfiltered, and the
        orders kept are those in every state but ``canceled``, ``filled`` and ``failed``:
        ``open``, ``partially_filled``, and a state the API doesn't list or no state at all
        count as open.

        The first page asks for 100 orders through v2's ``limit``, a size unmeasured live and a
        parameter v2's published reference doesn't list for its order list; later pages follow
        Robinhood's ``next`` links as given. When Robinhood refuses the first page's ``limit``
        with 400 or 422, the first page is sent again once without it, and the pages come at
        Robinhood's default size. Each page is one GET against Robinhood's rate limit of 100
        requests a minute: past it, Robinhood answers 429, which the client waits out within
        its ``max_retries`` as for any GET, and raises ``RetryLaterError`` once it can't.

        It includes the open orders placed in the Robinhood app or through the library's
        other crypto order methods, such as ``order_buy_crypto_limit``: Robinhood keeps them
        in the same order history.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when none is open.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read, the first page with a
                status other than 400 or 422, the first page sent again without ``limit``, or
                a later page.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the first page's
                ``next`` link leaves the official API's paths, or the account answer isn't JSON
                or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: An open order holds a value its model can't read; an
                ended one is left out unread.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        return self._run(_open_orders(self._state))

    def get_crypto_api_order_info(self, order_id: str) -> CryptoApiOrder:
        """Read one crypto order on the API's account by its id.

        The account's number is read first, from the account the API keys belong to; the order
        is read on that account.

        Args:
            order_id: The order's id, as Robinhood gave it.

        Returns:
            The order.

        Raises:
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or the order read with
                another status, such as a 404 for an order id it doesn't know, with its
                status and body.
            UnexpectedResponseError: The account or order answer isn't JSON, the account
                answer isn't an object, or Robinhood answered with an object that has no
                order id.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: The answer isn't an object, or the order holds a value its
                model can't read.
            RequestTimeoutError: The account read or the order read got no answer in time.
            ConnectionFailedError: The account read or the order read couldn't reach
                Robinhood.
        """
        return self._run(_order_info(self._state, order_id))


class AsyncMethods(AsyncCore):
    """The official Crypto Trading API order reads on ``AsyncClient``, as coroutines."""

    async def get_all_crypto_api_orders(  # noqa: PLR0913 -- one keyword per filter the API takes
        self,
        *,
        created_at_start: str | datetime.date | None = None,
        created_at_end: str | datetime.date | None = None,
        updated_at_start: str | datetime.date | None = None,
        updated_at_end: str | datetime.date | None = None,
        symbol: str | None = None,
        side: CryptoApiSide | None = None,
        order_type: CryptoApiOrderType | None = None,
        state: CryptoApiOrderState | None = None,
    ) -> list[CryptoApiOrder]:
        """Read every crypto order on the API's account, or those matching the filters you give.

        The account's number is read first, from the account the API keys belong to; the orders
        are read on that account. Every page is read, and the orders come back as Robinhood
        lists them. Each filter is sent only when given.

        It includes the orders placed in the Robinhood app or through the library's other
        crypto order methods, such as ``order_buy_crypto_limit``: Robinhood keeps them in the
        same order history.

        Each time bound takes a ``datetime`` with a time zone, sent in UTC; a
        ``datetime.date``, meaning midnight UTC that day; or an ISO 8601 string, sent as
        given with surrounding whitespace removed.

        Args:
            created_at_start: Only orders placed at or after this time.
            created_at_end: Only orders placed at or before this time.
            updated_at_start: Only orders last changed at or after this time.
            updated_at_end: Only orders last changed at or before this time.
            symbol: Only orders for this pair, such as ``"BTC-USD"``; trimmed and
                upper-cased.
            side: Only ``"buy"`` or only ``"sell"`` orders.
            order_type: Only orders of this kind: ``"limit"``, ``"market"``,
                ``"stop_limit"`` or ``"stop_loss"``; sent as the API's ``type`` filter.
            state: Only orders in this state: ``"open"``, ``"canceled"``,
                ``"partially_filled"``, ``"filled"`` or ``"failed"``.

        Returns:
            The orders; ``[]`` when there are none.

        Raises:
            TypeError: A time bound is a ``datetime`` without a time zone or isn't a
                ``datetime``, a ``datetime.date`` or a ``str``, or another filter isn't
                ``None`` and isn't a ``str``.
            ValueError: A time bound is an empty or blank string, or a ``datetime`` outside
                the years 1 to 9999 once in UTC; ``symbol`` is empty after trimming or holds a
                comma; or ``side``, ``order_type`` or ``state`` isn't one of its values.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or a page with another
                status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the account
                answer isn't JSON or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: An order holds a value its model can't read.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        filters = OrderFilters(
            created_at_start=created_at_start,
            created_at_end=created_at_end,
            updated_at_start=updated_at_start,
            updated_at_end=updated_at_end,
            symbol=symbol,
            side=side,
            order_type=order_type,
            state=state,
        )
        return await self._run(_filtered_orders(self._state, filters))

    async def get_all_open_crypto_api_orders(self) -> list[CryptoApiOrder]:
        """Read every open crypto order on the API's account.

        The account's number is read first, from the account the API keys belong to; the orders
        are read on that account. Every page of the order list is read, unfiltered, and the
        orders kept are those in every state but ``canceled``, ``filled`` and ``failed``:
        ``open``, ``partially_filled``, and a state the API doesn't list or no state at all
        count as open.

        The first page asks for 100 orders through v2's ``limit``, a size unmeasured live and a
        parameter v2's published reference doesn't list for its order list; later pages follow
        Robinhood's ``next`` links as given. When Robinhood refuses the first page's ``limit``
        with 400 or 422, the first page is sent again once without it, and the pages come at
        Robinhood's default size. Each page is one GET against Robinhood's rate limit of 100
        requests a minute: past it, Robinhood answers 429, which the client waits out within
        its ``max_retries`` as for any GET, and raises ``RetryLaterError`` once it can't.

        It includes the open orders placed in the Robinhood app or through the library's
        other crypto order methods, such as ``order_buy_crypto_limit``: Robinhood keeps them
        in the same order history.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when none is open.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read, the first page with a
                status other than 400 or 422, the first page sent again without ``limit``, or
                a later page.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the first page's
                ``next`` link leaves the official API's paths, or the account answer isn't JSON
                or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: An open order holds a value its model can't read; an
                ended one is left out unread.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        return await self._run(_open_orders(self._state))

    async def get_crypto_api_order_info(self, order_id: str) -> CryptoApiOrder:
        """Read one crypto order on the API's account by its id.

        The account's number is read first, from the account the API keys belong to; the order
        is read on that account.

        Args:
            order_id: The order's id, as Robinhood gave it.

        Returns:
            The order.

        Raises:
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or the order read with
                another status, such as a 404 for an order id it doesn't know, with its
                status and body.
            UnexpectedResponseError: The account or order answer isn't JSON, the account
                answer isn't an object, or Robinhood answered with an object that has no
                order id.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: The answer isn't an object, or the order holds a value its
                model can't read.
            RequestTimeoutError: The account read or the order read got no answer in time.
            ConnectionFailedError: The account read or the order read couldn't reach
                Robinhood.
        """
        return await self._run(_order_info(self._state, order_id))

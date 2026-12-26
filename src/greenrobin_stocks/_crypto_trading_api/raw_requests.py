"""The raw methods on both clients: any official Crypto Trading API path, signed by the library.

``get_crypto_api_raw`` and ``post_crypto_api_raw`` send through ``signed``'s request path, so they
keep its host guard and path rules, its retry of a GET alone and its redaction, and return the
decoded JSON. ``sign_crypto_api_request`` signs a request the caller sends, at the client's clock.
"""

from collections import UserString
from collections.abc import Mapping, Sequence
from typing import Literal, cast

from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore
from greenrobin_stocks._crypto_trading_api.routes import checked_path
from greenrobin_stocks._crypto_trading_api.signed import (
    sign_caller_request,
    signed_post_noting_outcome,
    signed_request,
)
from greenrobin_stocks._request import JSONValue

_RAW_POST_OUTCOME = (
    "Robinhood may have acted on this request: before sending it again, look for what it did, such "
    "as an order's client_order_id in get_all_crypto_api_orders(), or a cancelled order's state "
    "through get_crypto_api_order_info(); whether those reads see an order placed through v2 is "
    "unchecked live, as the Limitations page says, so look in the Robinhood app too"
)


# Sequences sent as they are, not as arrays: text, and binary data an array of byte values would
# misrepresent; the encoder refuses all but str. A UserString's items are UserStrings, so as an
# array it would never stop nesting.
_NOT_ARRAYS = (str, UserString, bytes, bytearray, memoryview)


def _container_kind(value: object) -> Literal["object", "array"] | None:
    """Return ``"object"`` for a mapping, ``"array"`` for an array, ``None`` for any other value."""
    if isinstance(value, Mapping):
        return "object"
    if isinstance(value, Sequence) and not isinstance(value, _NOT_ARRAYS):
        return "array"
    return None


def _plain_containers(value: object) -> object:
    """Return ``value`` with every mapping rebuilt as a ``dict`` and every array as a ``list``.

    An array is a ``Sequence`` other than a ``str``, ``UserString``, ``bytes``, ``bytearray`` or
    ``memoryview``.
    Nested values are rebuilt too; keys and every other value are kept as they are, for the
    encoder to send or refuse. A container met twice, but not inside itself, is rebuilt twice.

    Raises:
        ValueError: A container holds itself, at any depth; the message is the encoder's own.
    """
    open_ids: set[int] = set()

    def plain(item: object) -> object:
        kind = _container_kind(item)
        if kind is None:
            return item
        item_id = id(item)
        if item_id in open_ids:
            msg = "Circular reference detected"
            raise ValueError(msg)
        open_ids.add(item_id)
        rebuilt: object
        if kind == "object":
            pairs = cast("Mapping[object, object]", item)
            rebuilt = {key: plain(child) for key, child in pairs.items()}
        else:
            rebuilt = [plain(child) for child in cast("Sequence[object]", item)]
        open_ids.remove(item_id)
        return rebuilt

    return plain(value)


def _post(state: ClientState, path: str, json: object) -> Routine[JSONValue | None]:
    # The path first, so its refusals keep their precedence over the body's.
    checked_path(path)
    # The annotation admits any mapping and sequence, as dict and list are invariant; rebuilt as
    # dict and list, they encode, and the encoder raises TypeError for any other value.
    body = cast("JSONValue", _plain_containers(json))
    answer = yield from signed_post_noting_outcome(
        state, path, json=body, outcome=_RAW_POST_OUTCOME, plain_text_ok=True
    )
    return answer.value


class SyncMethods(SyncCore):
    """The official Crypto Trading API raw methods on ``Client``."""

    def get_crypto_api_raw(
        self, path: str
    ) -> Mapping[str, object] | Sequence[object] | str | int | float | bool | None:
        r"""Send a signed GET to any official Crypto Trading API path and return the decoded JSON.

        Use it for an endpoint the library doesn't wrap, such as v2's best bid and ask. The GET goes
        to ``https://trading.robinhood.com``, signed with the client's keys as the ``crypto_api``
        reads are, and needs no login. The path and its query are sent as httpx2 encodes them, and
        signed as sent: a query's ``%20`` goes out as ``+``, and a ``:`` as ``%3A``. A 429 or 503 is
        retried within the client's limits, each send signed again. A paged answer comes back as one
        page with its ``next`` link; to read the next page, split the link with
        ``urllib.parse.urlsplit`` and pass its path and query.

        It is also the way to the fields only v2 answers, which no typed field holds. Each is named
        here with the v2 path that answers it, as Robinhood's published reference gives them; none
        is checked live:

        - On an account of ``/api/v2/crypto/trading/accounts/``: ``account_type``,
          ``is_api_tradable`` and ``fee_tier_status``, an object of ``fee_ratio``,
          ``thirty_day_volume``, ``next_fee_tier_ratio`` and ``next_fee_tier_threshold``.
        - On a pair of ``/api/v2/crypto/trading/trading_pairs/?symbol=BTC-USD``:
          ``min_order_amount`` and ``is_api_tradable``.
        - On a result of ``/api/v2/crypto/marketdata/best_bid_ask/?symbol=BTC-USD``: ``bid`` and
          ``ask``.
        - The fee estimates, on a result of
          ``/api/v2/crypto/trading/estimated_price/?symbol=BTC-USD&side=ask&quantity=0.1``:
          ``bid``, ``ask``, ``fee_ratio``, ``est_fee``, ``est_total_cost`` and
          ``est_total_credit``.
        - On an order of ``/api/v2/crypto/trading/orders/``, with the account's number as its
          ``account_number`` query parameter: ``fee_charged`` and ``estimated_fee_remaining``,
          which the typed order reads, being v2 reads, also carry in ``CryptoApiOrder.raw``; and
          an order's entered amount and book gain or loss, ``entered_amount`` and
          ``book_gain_loss``, which the app's crypto orders carry: whether v2's orders carry
          them is unchecked.

        Args:
            path: The official API's path with its query, such as
                ``"/api/v2/crypto/marketdata/best_bid_ask/?symbol=BTC-USD"``. It must start
                ``/api/``, hold only ASCII letters, digits, ``-``, ``.``, ``_``, ``~`` and ``/``
                before its ``?``, so no percent-encoding there, with no ``.`` or ``..`` segment,
                and only visible ASCII characters with no ``#`` after it.

        Returns:
            The decoded JSON: a ``dict``, ``list``, ``str``, ``int``, ``float``, ``bool`` or
            ``None``, JSON numbers as ``int`` or ``float``.

        Raises:
            TypeError: ``path`` isn't a ``str``; nothing is sent.
            ValueError: ``path`` breaks a rule above; nothing is sent, and the message doesn't hold
                the path.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401); the GET
                isn't sent again.
            RetryLaterError: Robinhood answered 429 or 503 past the client's retries.
            RequestRefusedError: Robinhood answered another status outside 200 to 299, a redirect
                included; ``status`` and ``body`` hold the answer.
            UnexpectedResponseError: The answer is empty or isn't JSON.
            RequestTimeoutError: No answer came in time.
            ConnectionFailedError: The request couldn't reach Robinhood.
        """
        return self._run(signed_request(self._state, "GET", path))

    def post_crypto_api_raw(
        self,
        path: str,
        *,
        json: Mapping[str, object] | Sequence[object] | str | int | float | bool | None = None,
    ) -> Mapping[str, object] | Sequence[object] | str | int | float | bool | None:
        r"""Send one signed POST to any official Crypto Trading API path; return the decoded JSON.

        Use it for an endpoint the library doesn't wrap, such as v2's order placement. The POST may
        place or cancel a real order: there is no sandbox. It is sent once, and never again: not
        after a 401, a 429, a 503, a 5xx, a timeout or a dropped connection. ``path`` follows
        ``get_crypto_api_raw``'s rules and is sent and signed as that method says.

        The library doesn't read or check the body, so you own:

        - every value in it: pass amounts and prices as strings, such as ``"0.0001"``, as the
          official API's order bodies carry them;
        - a ``client_order_id``, a UUID you keep: a failure carries no order id, so this is how
          you find the order after it;
        - the ``account_number`` v2's placement takes in its query, which
          ``get_crypto_api_account().account_number`` gives;
        - v2's routing and cost: a v2 order goes to partner exchanges and pays the fee of the
          account's fee tier when it fills.

        A failure once the POST may have reached Robinhood carries a note in ``__notes__`` saying
        Robinhood may have acted on it: a status that isn't a 2xx or a 4xx (a 5xx, 503 included, or
        a 3xx, whose redirect isn't followed), a 408 or 409, a timeout, a connection dropped after
        sending, or a 2xx answer that can't be read. Any other 4xx answer (401 and 429 included), a
        send that never connected and an input refused before sending carry none; the library takes
        such a 4xx as Robinhood not acting. The failure is a request failure kind, not a
        ``CryptoApiOrderSentError``, so ``except CryptoApiOrderSentError`` doesn't catch it. A call
        interrupted after sending, by ``KeyboardInterrupt`` or a cancelled task, carries no note and
        may have sent the POST. After any failure, a 4xx included, look for what the POST did before
        sending it again, since a failure with no note doesn't prove nothing was done: for an order,
        look for your ``client_order_id`` in ``get_all_crypto_api_orders()``; for a cancel, read the
        order with ``get_crypto_api_order_info()``. Whether those reads see an order placed through
        v2 is unchecked live, as the Limitations page says, so an order they don't show may still
        exist: look in the Robinhood app too.

        Args:
            path: The official API's path with its query, such as
                ``"/api/v2/crypto/trading/orders/?account_number=..."``; the rules are
                ``get_crypto_api_raw``'s.
            json: The body, sent as JSON; ``None``, the default, sends no body, so a JSON ``null``
                body can't be sent. Any mapping is sent as a JSON object and any sequence other
                than a ``str``, ``UserString``, ``bytes``, ``bytearray`` or ``memoryview`` as an
                array, nested values included, so a ``deque`` or a ``MappingProxyType`` goes out
                as a ``list`` or a ``dict`` would. A value JSON can't encode, such as a ``set``,
                ``bytes``, a ``UserString`` or a ``Decimal``, raises ``TypeError`` before anything
                is sent. Pass ``str`` keys: an ``int``, ``float``, ``bool`` or ``None`` key is sent
                as its JSON text, so ``{1: "x"}`` goes out as ``{"1": "x"}``, and a key of another
                kind raises ``TypeError`` before anything is sent.

        Returns:
            The decoded JSON, as ``get_crypto_api_raw`` returns it; a JSON string answer, such as
            v2's cancel gives, comes back as the ``str``. ``None`` for an empty 2xx answer, or for
            a 2xx ``text/plain`` answer that isn't JSON, such as v1's cancel gives. ``None``
            doesn't prove Robinhood acted, since a proxy's ``text/plain`` page comes back the
            same way: look for what it did, as after a failure.

        Raises:
            TypeError: ``path`` isn't a ``str``, or ``json`` holds a value JSON can't encode, such
                as a ``set``, ``bytes`` or a ``Decimal``; nothing is sent.
            ValueError: ``path`` breaks a rule, or ``json`` holds a NaN, an infinity or a
                reference to itself; nothing is sent, and the message doesn't hold the path.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401), with no
                note.
            RetryLaterError: Robinhood answered 429, with no note, or 503, with the note: a POST
                answered 503 may still have been acted on, so look for what it did, as after any
                failure, before sending it again. The note says Robinhood may have acted on this
                request.
            RequestRefusedError: Robinhood answered another status outside 200 to 299; one that
                isn't a 4xx, such as a 3xx or a 5xx, or a 408 or 409, carries the note. ``status``
                and ``body`` hold the answer. The note says Robinhood may have acted on this
                request.
            UnexpectedResponseError: A 2xx answer that isn't JSON and is neither empty nor
                ``text/plain``, with the note. The note says Robinhood may have acted on this
                request.
            RequestTimeoutError: No answer came in time; with the note unless the connection was
                never made. The note says Robinhood may have acted on this request.
            ConnectionFailedError: The request couldn't reach Robinhood; with the note when the
                connection dropped after sending. The note says Robinhood may have acted on this
                request.
        """
        return self._run(_post(self._state, path, json))

    def sign_crypto_api_request(
        self, method: str, path: str, *, body: bytes | str = b""
    ) -> dict[str, str]:
        r"""Return the signature headers for an official Crypto Trading API request you send.

        Signs ``method``, ``path`` exactly as given and ``body`` with the client's keys at the
        client's clock, and returns ``x-api-key``, ``x-timestamp`` and ``x-signature``. Nothing is
        sent. Robinhood takes a signature for 30 seconds after its timestamp, as its API docs
        (https://docs.robinhood.com/crypto/trading/) say: send the request within those 30 seconds.

        Sign what your HTTP client will send, byte for byte. An HTTP client may re-encode a path or
        query, and a signature over the form you passed then fails. So build the request first,
        then sign its method, raw path and body. With httpx2::

            request = http.build_request("POST", url, json=body)
            request.headers.update(
                rh.sign_crypto_api_request(
                    request.method, request.url.raw_path.decode("ascii"), body=request.content
                )
            )

        The headers match the library's own send of the same path at the same moment only when that
        send leaves the path unchanged, as it leaves ``?symbol=BTC-USD``: it passes the query
        through httpx2's ``params``, which writes a ``%20`` as ``+`` and a ``:`` as ``%3A``, while
        ``build_request`` keeps a URL's query as written. The headers hold your API key and a
        signature good for this request: don't log or share them.

        A POST you sign and send can place or cancel a real order, and the library sees none of its
        failure, so no note says Robinhood may have acted: send it once, and after any failure look
        for what it did, as ``post_crypto_api_raw`` says, before sending it again.

        Args:
            method: ``"GET"`` or ``"POST"``, in capitals.
            path: The path with its query, as the request sends it; the rules are
                ``get_crypto_api_raw``'s. They allow no ``%`` before the ``?``, so a built request
                whose route holds a percent-encoded character raises ``ValueError``; no official
                route holds one.
            body: The exact body bytes the request sends; a ``str`` is taken as its UTF-8 bytes, and
                ``b""``, the default, means no body.

        Returns:
            The three headers by name: ``x-api-key``, ``x-timestamp`` and ``x-signature``.

        Raises:
            TypeError: ``path`` or ``method`` isn't a ``str``, or ``body`` is neither ``bytes`` nor
                ``str``.
            ValueError: ``path`` breaks a rule, or ``method`` is neither ``"GET"`` nor ``"POST"``;
                no message holds the path or the method given.
            CryptoApiKeysMissingError: The client holds no keys.
        """
        return sign_caller_request(self._state, method, path, body)


class AsyncMethods(AsyncCore):
    """The official Crypto Trading API raw methods on ``AsyncClient``, as coroutines."""

    async def get_crypto_api_raw(
        self, path: str
    ) -> Mapping[str, object] | Sequence[object] | str | int | float | bool | None:
        r"""Send a signed GET to any official Crypto Trading API path and return the decoded JSON.

        Use it for an endpoint the library doesn't wrap, such as v2's best bid and ask. The GET goes
        to ``https://trading.robinhood.com``, signed with the client's keys as the ``crypto_api``
        reads are, and needs no login. The path and its query are sent as httpx2 encodes them, and
        signed as sent: a query's ``%20`` goes out as ``+``, and a ``:`` as ``%3A``. A 429 or 503 is
        retried within the client's limits, each send signed again. A paged answer comes back as one
        page with its ``next`` link; to read the next page, split the link with
        ``urllib.parse.urlsplit`` and pass its path and query.

        It is also the way to the fields only v2 answers, which no typed field holds. Each is named
        here with the v2 path that answers it, as Robinhood's published reference gives them; none
        is checked live:

        - On an account of ``/api/v2/crypto/trading/accounts/``: ``account_type``,
          ``is_api_tradable`` and ``fee_tier_status``, an object of ``fee_ratio``,
          ``thirty_day_volume``, ``next_fee_tier_ratio`` and ``next_fee_tier_threshold``.
        - On a pair of ``/api/v2/crypto/trading/trading_pairs/?symbol=BTC-USD``:
          ``min_order_amount`` and ``is_api_tradable``.
        - On a result of ``/api/v2/crypto/marketdata/best_bid_ask/?symbol=BTC-USD``: ``bid`` and
          ``ask``.
        - The fee estimates, on a result of
          ``/api/v2/crypto/trading/estimated_price/?symbol=BTC-USD&side=ask&quantity=0.1``:
          ``bid``, ``ask``, ``fee_ratio``, ``est_fee``, ``est_total_cost`` and
          ``est_total_credit``.
        - On an order of ``/api/v2/crypto/trading/orders/``, with the account's number as its
          ``account_number`` query parameter: ``fee_charged`` and ``estimated_fee_remaining``,
          which the typed order reads, being v2 reads, also carry in ``CryptoApiOrder.raw``; and
          an order's entered amount and book gain or loss, ``entered_amount`` and
          ``book_gain_loss``, which the app's crypto orders carry: whether v2's orders carry
          them is unchecked.

        Args:
            path: The official API's path with its query, such as
                ``"/api/v2/crypto/marketdata/best_bid_ask/?symbol=BTC-USD"``. It must start
                ``/api/``, hold only ASCII letters, digits, ``-``, ``.``, ``_``, ``~`` and ``/``
                before its ``?``, so no percent-encoding there, with no ``.`` or ``..`` segment,
                and only visible ASCII characters with no ``#`` after it.

        Returns:
            The decoded JSON: a ``dict``, ``list``, ``str``, ``int``, ``float``, ``bool`` or
            ``None``, JSON numbers as ``int`` or ``float``.

        Raises:
            TypeError: ``path`` isn't a ``str``; nothing is sent.
            ValueError: ``path`` breaks a rule above; nothing is sent, and the message doesn't hold
                the path.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401); the GET
                isn't sent again.
            RetryLaterError: Robinhood answered 429 or 503 past the client's retries.
            RequestRefusedError: Robinhood answered another status outside 200 to 299, a redirect
                included; ``status`` and ``body`` hold the answer.
            UnexpectedResponseError: The answer is empty or isn't JSON.
            RequestTimeoutError: No answer came in time.
            ConnectionFailedError: The request couldn't reach Robinhood.
        """
        return await self._run(signed_request(self._state, "GET", path))

    async def post_crypto_api_raw(
        self,
        path: str,
        *,
        json: Mapping[str, object] | Sequence[object] | str | int | float | bool | None = None,
    ) -> Mapping[str, object] | Sequence[object] | str | int | float | bool | None:
        r"""Send one signed POST to any official Crypto Trading API path; return the decoded JSON.

        Use it for an endpoint the library doesn't wrap, such as v2's order placement. The POST may
        place or cancel a real order: there is no sandbox. It is sent once, and never again: not
        after a 401, a 429, a 503, a 5xx, a timeout or a dropped connection. ``path`` follows
        ``get_crypto_api_raw``'s rules and is sent and signed as that method says.

        The library doesn't read or check the body, so you own:

        - every value in it: pass amounts and prices as strings, such as ``"0.0001"``, as the
          official API's order bodies carry them;
        - a ``client_order_id``, a UUID you keep: a failure carries no order id, so this is how
          you find the order after it;
        - the ``account_number`` v2's placement takes in its query, which
          ``get_crypto_api_account().account_number`` gives;
        - v2's routing and cost: a v2 order goes to partner exchanges and pays the fee of the
          account's fee tier when it fills.

        A failure once the POST may have reached Robinhood carries a note in ``__notes__`` saying
        Robinhood may have acted on it: a status that isn't a 2xx or a 4xx (a 5xx, 503 included, or
        a 3xx, whose redirect isn't followed), a 408 or 409, a timeout, a connection dropped after
        sending, or a 2xx answer that can't be read. Any other 4xx answer (401 and 429 included), a
        send that never connected and an input refused before sending carry none; the library takes
        such a 4xx as Robinhood not acting. The failure is a request failure kind, not a
        ``CryptoApiOrderSentError``, so ``except CryptoApiOrderSentError`` doesn't catch it. A call
        interrupted after sending, by ``KeyboardInterrupt`` or a cancelled task, carries no note and
        may have sent the POST. After any failure, a 4xx included, look for what the POST did before
        sending it again, since a failure with no note doesn't prove nothing was done: for an order,
        look for your ``client_order_id`` in ``get_all_crypto_api_orders()``; for a cancel, read the
        order with ``get_crypto_api_order_info()``. Whether those reads see an order placed through
        v2 is unchecked live, as the Limitations page says, so an order they don't show may still
        exist: look in the Robinhood app too.

        Args:
            path: The official API's path with its query, such as
                ``"/api/v2/crypto/trading/orders/?account_number=..."``; the rules are
                ``get_crypto_api_raw``'s.
            json: The body, sent as JSON; ``None``, the default, sends no body, so a JSON ``null``
                body can't be sent. Any mapping is sent as a JSON object and any sequence other
                than a ``str``, ``UserString``, ``bytes``, ``bytearray`` or ``memoryview`` as an
                array, nested values included, so a ``deque`` or a ``MappingProxyType`` goes out
                as a ``list`` or a ``dict`` would. A value JSON can't encode, such as a ``set``,
                ``bytes``, a ``UserString`` or a ``Decimal``, raises ``TypeError`` before anything
                is sent. Pass ``str`` keys: an ``int``, ``float``, ``bool`` or ``None`` key is sent
                as its JSON text, so ``{1: "x"}`` goes out as ``{"1": "x"}``, and a key of another
                kind raises ``TypeError`` before anything is sent.

        Returns:
            The decoded JSON, as ``get_crypto_api_raw`` returns it; a JSON string answer, such as
            v2's cancel gives, comes back as the ``str``. ``None`` for an empty 2xx answer, or for
            a 2xx ``text/plain`` answer that isn't JSON, such as v1's cancel gives. ``None``
            doesn't prove Robinhood acted, since a proxy's ``text/plain`` page comes back the
            same way: look for what it did, as after a failure.

        Raises:
            TypeError: ``path`` isn't a ``str``, or ``json`` holds a value JSON can't encode, such
                as a ``set``, ``bytes`` or a ``Decimal``; nothing is sent.
            ValueError: ``path`` breaks a rule, or ``json`` holds a NaN, an infinity or a
                reference to itself; nothing is sent, and the message doesn't hold the path.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401), with no
                note.
            RetryLaterError: Robinhood answered 429, with no note, or 503, with the note: a POST
                answered 503 may still have been acted on, so look for what it did, as after any
                failure, before sending it again. The note says Robinhood may have acted on this
                request.
            RequestRefusedError: Robinhood answered another status outside 200 to 299; one that
                isn't a 4xx, such as a 3xx or a 5xx, or a 408 or 409, carries the note. ``status``
                and ``body`` hold the answer. The note says Robinhood may have acted on this
                request.
            UnexpectedResponseError: A 2xx answer that isn't JSON and is neither empty nor
                ``text/plain``, with the note. The note says Robinhood may have acted on this
                request.
            RequestTimeoutError: No answer came in time; with the note unless the connection was
                never made. The note says Robinhood may have acted on this request.
            ConnectionFailedError: The request couldn't reach Robinhood; with the note when the
                connection dropped after sending. The note says Robinhood may have acted on this
                request.
        """
        return await self._run(_post(self._state, path, json))

    async def sign_crypto_api_request(
        self, method: str, path: str, *, body: bytes | str = b""
    ) -> dict[str, str]:
        r"""Return the signature headers for an official Crypto Trading API request you send.

        Signs ``method``, ``path`` exactly as given and ``body`` with the client's keys at the
        client's clock, and returns ``x-api-key``, ``x-timestamp`` and ``x-signature``. Nothing is
        sent. Robinhood takes a signature for 30 seconds after its timestamp, as its API docs
        (https://docs.robinhood.com/crypto/trading/) say: send the request within those 30 seconds.

        Sign what your HTTP client will send, byte for byte. An HTTP client may re-encode a path or
        query, and a signature over the form you passed then fails. So build the request first,
        then sign its method, raw path and body. With httpx2::

            request = http.build_request("POST", url, json=body)
            request.headers.update(
                await rh.sign_crypto_api_request(
                    request.method, request.url.raw_path.decode("ascii"), body=request.content
                )
            )

        The headers match the library's own send of the same path at the same moment only when that
        send leaves the path unchanged, as it leaves ``?symbol=BTC-USD``: it passes the query
        through httpx2's ``params``, which writes a ``%20`` as ``+`` and a ``:`` as ``%3A``, while
        ``build_request`` keeps a URL's query as written. The headers hold your API key and a
        signature good for this request: don't log or share them.

        A POST you sign and send can place or cancel a real order, and the library sees none of its
        failure, so no note says Robinhood may have acted: send it once, and after any failure look
        for what it did, as ``post_crypto_api_raw`` says, before sending it again.

        Args:
            method: ``"GET"`` or ``"POST"``, in capitals.
            path: The path with its query, as the request sends it; the rules are
                ``get_crypto_api_raw``'s. They allow no ``%`` before the ``?``, so a built request
                whose route holds a percent-encoded character raises ``ValueError``; no official
                route holds one.
            body: The exact body bytes the request sends; a ``str`` is taken as its UTF-8 bytes, and
                ``b""``, the default, means no body.

        Returns:
            The three headers by name: ``x-api-key``, ``x-timestamp`` and ``x-signature``.

        Raises:
            TypeError: ``path`` or ``method`` isn't a ``str``, or ``body`` is neither ``bytes`` nor
                ``str``.
            ValueError: ``path`` breaks a rule, or ``method`` is neither ``"GET"`` nor ``"POST"``;
                no message holds the path or the method given.
            CryptoApiKeysMissingError: The client holds no keys.
        """
        return sign_caller_request(self._state, method, path, body)

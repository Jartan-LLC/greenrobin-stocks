"""The event-contract read methods of ``Client`` and ``AsyncClient``: each guarded, over one routine.

The two mixins hold the same methods with the same docstrings, and nothing else.
"""

from collections.abc import Iterable

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._futures._reads.errors import UnknownContract
from greenrobin_stocks._futures._reads.event_contract_models import (
    EventContractAccount,
    EventContractOrder,
    EventContractPosition,
    EventContractQuote,
)
from greenrobin_stocks._futures._reads.event_contract_routines import (
    read_event_contract_quote_by_id,
    read_event_contract_quotes_by_id,
    read_login_event_contract_orders,
    read_login_event_contract_positions,
    resolve_event_contract_account,
)


class SyncMethods(SyncCore):
    """The event-contract read methods on ``Client``."""

    @requires_login
    def get_event_contract_quote_by_id(self, contract_id: str) -> EventContractQuote:
        """Read the quote of the event contract with one id, in one request.

        Every call reads it again; nothing is remembered.

        Args:
            contract_id: The event contract's id.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when the answer holds a quote for an id not
                asked, or two quotes for one id.
            UnknownContractError: Robinhood answers 404, or with no quote for the id.
            TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
            ValueError: ``contract_id`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
        """
        return self._run(read_event_contract_quote_by_id(self._state, contract_id))

    @requires_login
    def get_event_contract_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[EventContractQuote | UnknownContract]:
        """Read the quotes of several event contracts by id, in one request.

        Each distinct id is sent once, lower-cased, and each quote is matched to its id by
        the quote's ``instrument_id``, not by its place in the answer. A contract Robinhood
        leaves out, or answers with ``null``, is reported, not raised for.

        Args:
            contract_ids: One event contract id, or several.

        Returns:
            One entry per distinct id, in the order first asked: its ``EventContractQuote``,
            or an ``UnknownContract`` naming the id; ``[]`` for no ids, with nothing sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when the answer holds a quote for an id not
                asked, or two quotes for one id.
            TypeError: ``contract_ids`` isn't a ``str`` or an iterable of ``str``; nothing
                is sent.
            ValueError: An id is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
        """
        return self._run(read_event_contract_quotes_by_id(self._state, contract_ids))

    @requires_login
    def load_event_contract_profile(self) -> EventContractAccount | None:
        """Read the login's event-contract account.

        It reads Robinhood's list of the login's Ceres accounts, every page, and takes the first
        ``SWAP`` entry; a futures account isn't taken for one. Every call reads it again;
        nothing is remembered.

        Returns:
            The event-contract account, or ``None`` when the login has no event-contract account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when an account entry isn't an object.
        """
        return self._run(resolve_event_contract_account(self._state))

    @requires_login
    def get_all_event_contract_positions(self) -> list[EventContractPosition]:
        """Read the positions of the login's event-contract account.

        It reads the event-contract account, then its positions. No quantity field is
        modelled, and no position is left out: no recorded answer shows which field holds a
        position's size, so no read of open positions alone is offered. Every call reads them
        again.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, and ``[]``, with
            nothing sent after the accounts read, when the login has no event-contract
            account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when the event-contract account has no id;
                nothing further is sent.
        """
        return self._run(read_login_event_contract_positions(self._state))

    @requires_login
    def get_all_event_contract_orders(self) -> list[EventContractOrder]:
        """Read every order of the login's event-contract account.

        It reads the event-contract account, then its orders. Every call reads them again.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, and ``[]``, with
            nothing sent after the accounts read, when the login has no event-contract
            account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when the event-contract account has no id;
                nothing further is sent.
        """
        return self._run(read_login_event_contract_orders(self._state))


class AsyncMethods(AsyncCore):
    """The event-contract read methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_event_contract_quote_by_id(self, contract_id: str) -> EventContractQuote:
        """Read the quote of the event contract with one id, in one request.

        Every call reads it again; nothing is remembered.

        Args:
            contract_id: The event contract's id.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when the answer holds a quote for an id not
                asked, or two quotes for one id.
            UnknownContractError: Robinhood answers 404, or with no quote for the id.
            TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
            ValueError: ``contract_id`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
        """
        return await self._run(read_event_contract_quote_by_id(self._state, contract_id))

    @requires_login
    async def get_event_contract_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[EventContractQuote | UnknownContract]:
        """Read the quotes of several event contracts by id, in one request.

        Each distinct id is sent once, lower-cased, and each quote is matched to its id by
        the quote's ``instrument_id``, not by its place in the answer. A contract Robinhood
        leaves out, or answers with ``null``, is reported, not raised for.

        Args:
            contract_ids: One event contract id, or several.

        Returns:
            One entry per distinct id, in the order first asked: its ``EventContractQuote``,
            or an ``UnknownContract`` naming the id; ``[]`` for no ids, with nothing sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when the answer holds a quote for an id not
                asked, or two quotes for one id.
            TypeError: ``contract_ids`` isn't a ``str`` or an iterable of ``str``; nothing
                is sent.
            ValueError: An id is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
        """
        return await self._run(read_event_contract_quotes_by_id(self._state, contract_ids))

    @requires_login
    async def load_event_contract_profile(self) -> EventContractAccount | None:
        """Read the login's event-contract account.

        It reads Robinhood's list of the login's Ceres accounts, every page, and takes the first
        ``SWAP`` entry; a futures account isn't taken for one. Every call reads it again;
        nothing is remembered.

        Returns:
            The event-contract account, or ``None`` when the login has no event-contract account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when an account entry isn't an object.
        """
        return await self._run(resolve_event_contract_account(self._state))

    @requires_login
    async def get_all_event_contract_positions(self) -> list[EventContractPosition]:
        """Read the positions of the login's event-contract account.

        It reads the event-contract account, then its positions. No quantity field is
        modelled, and no position is left out: no recorded answer shows which field holds a
        position's size, so no read of open positions alone is offered. Every call reads them
        again.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, and ``[]``, with
            nothing sent after the accounts read, when the login has no event-contract
            account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when the event-contract account has no id;
                nothing further is sent.
        """
        return await self._run(read_login_event_contract_positions(self._state))

    @requires_login
    async def get_all_event_contract_orders(self) -> list[EventContractOrder]:
        """Read every order of the login's event-contract account.

        It reads the event-contract account, then its orders. Every call reads them again.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, and ``[]``, with
            nothing sent after the accounts read, when the login has no event-contract
            account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when the event-contract account has no id;
                nothing further is sent.
        """
        return await self._run(read_login_event_contract_orders(self._state))

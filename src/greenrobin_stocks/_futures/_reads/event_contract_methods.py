"""The event-contract read methods of ``Client`` and ``AsyncClient``.

The mixins hold nothing else, so the clients' member check finds no helper to clash with.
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
        """Read the quote of the event contract with one id, with one request.

        Args:
            contract_id: The event contract's id.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer has no ``data`` list, an item holds no
                quote, a quote names no id or an id not asked, or two quotes name one id.
            UnknownContractError: Robinhood answers 404, chained as the ``__cause__``, and the
                message says no event contract has the id; or it answers with no quote for the id,
                with no ``__cause__``, and the message says no quote was found. Robinhood's answer
                doesn't tell an id no contract has from a contract with no quote.
            TypeError: ``contract_id`` isn't a ``str``.
            ValueError: ``contract_id`` is empty once trimmed, or can't go into a URL, such as
                ``"a/b"``, ``"a,b"`` or ``".."``.
        """
        return self._run(read_event_contract_quote_by_id(self._state, contract_id))

    @requires_login
    def get_event_contract_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[EventContractQuote | UnknownContract]:
        """Read the quotes of several event contracts by id, with one request.

        Each distinct id is sent once, lower-cased. A contract Robinhood leaves out, or answers
        with ``null``, is reported, not raised for.

        Args:
            contract_ids: One event contract id, or several.

        Returns:
            One entry per distinct id, in the order first asked: its ``EventContractQuote``,
            or an ``UnknownContract`` naming the id; ``[]`` for no ids, with nothing sent.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer has no ``data`` list, an item holds no
                quote, a quote names no id or an id not asked, or two quotes name one id.
            TypeError: ``contract_ids`` isn't a ``str`` or an iterable of ``str``.
            ValueError: An id is empty once trimmed, or can't go into a URL, such as ``"a/b"``,
                ``"a,b"`` or ``".."``.
        """
        return self._run(read_event_contract_quotes_by_id(self._state, contract_ids))

    @requires_login
    def load_event_contract_profile(self) -> EventContractAccount | None:
        """Read the login's event-contract account, from every page of the accounts list.

        A futures account doesn't count as one.

        Returns:
            The event-contract account, or ``None`` when the login has none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several event-contract accounts for the
                login.
        """
        return self._run(resolve_event_contract_account(self._state))

    @requires_login
    def get_all_event_contract_positions(self) -> list[EventContractPosition]:
        """Read the positions of the login's event-contract account.

        The event-contract account is read first, then its positions. Every position is returned,
        none filtered out. Only ``contract_id`` is modelled; every other key stays in ``.raw``.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, or when the login
            has no event-contract account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The event-contract account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several event-contract accounts for the
                login.
        """
        return self._run(read_login_event_contract_positions(self._state))

    @requires_login
    def get_all_event_contract_orders(self) -> list[EventContractOrder]:
        """Read every order of the login's event-contract account.

        The event-contract account is read first, then its orders.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, or when the login has
            no event-contract account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The event-contract account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several event-contract accounts for the
                login.
        """
        return self._run(read_login_event_contract_orders(self._state))


class AsyncMethods(AsyncCore):
    """The event-contract read methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_event_contract_quote_by_id(self, contract_id: str) -> EventContractQuote:
        """Read the quote of the event contract with one id, with one request.

        Args:
            contract_id: The event contract's id.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer has no ``data`` list, an item holds no
                quote, a quote names no id or an id not asked, or two quotes name one id.
            UnknownContractError: Robinhood answers 404, chained as the ``__cause__``, and the
                message says no event contract has the id; or it answers with no quote for the id,
                with no ``__cause__``, and the message says no quote was found. Robinhood's answer
                doesn't tell an id no contract has from a contract with no quote.
            TypeError: ``contract_id`` isn't a ``str``.
            ValueError: ``contract_id`` is empty once trimmed, or can't go into a URL, such as
                ``"a/b"``, ``"a,b"`` or ``".."``.
        """
        return await self._run(read_event_contract_quote_by_id(self._state, contract_id))

    @requires_login
    async def get_event_contract_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[EventContractQuote | UnknownContract]:
        """Read the quotes of several event contracts by id, with one request.

        Each distinct id is sent once, lower-cased. A contract Robinhood leaves out, or answers
        with ``null``, is reported, not raised for.

        Args:
            contract_ids: One event contract id, or several.

        Returns:
            One entry per distinct id, in the order first asked: its ``EventContractQuote``,
            or an ``UnknownContract`` naming the id; ``[]`` for no ids, with nothing sent.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer has no ``data`` list, an item holds no
                quote, a quote names no id or an id not asked, or two quotes name one id.
            TypeError: ``contract_ids`` isn't a ``str`` or an iterable of ``str``.
            ValueError: An id is empty once trimmed, or can't go into a URL, such as ``"a/b"``,
                ``"a,b"`` or ``".."``.
        """
        return await self._run(read_event_contract_quotes_by_id(self._state, contract_ids))

    @requires_login
    async def load_event_contract_profile(self) -> EventContractAccount | None:
        """Read the login's event-contract account, from every page of the accounts list.

        A futures account doesn't count as one.

        Returns:
            The event-contract account, or ``None`` when the login has none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several event-contract accounts for the
                login.
        """
        return await self._run(resolve_event_contract_account(self._state))

    @requires_login
    async def get_all_event_contract_positions(self) -> list[EventContractPosition]:
        """Read the positions of the login's event-contract account.

        The event-contract account is read first, then its positions. Every position is returned,
        none filtered out. Only ``contract_id`` is modelled; every other key stays in ``.raw``.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, or when the login
            has no event-contract account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The event-contract account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several event-contract accounts for the
                login.
        """
        return await self._run(read_login_event_contract_positions(self._state))

    @requires_login
    async def get_all_event_contract_orders(self) -> list[EventContractOrder]:
        """Read every order of the login's event-contract account.

        The event-contract account is read first, then its orders.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, or when the login has
            no event-contract account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The event-contract account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several event-contract accounts for the
                login.
        """
        return await self._run(read_login_event_contract_orders(self._state))

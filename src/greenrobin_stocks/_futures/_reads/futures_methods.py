"""The futures read methods of ``Client`` and ``AsyncClient``.

The mixins hold nothing else, so the clients' member check finds no helper to clash with.
"""

from collections.abc import Iterable

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._futures._reads.errors import UnknownContract
from greenrobin_stocks._futures._reads.futures_models import (
    FuturesAccount,
    FuturesContract,
    FuturesOrder,
    FuturesPnl,
    FuturesPosition,
    FuturesQuote,
)
from greenrobin_stocks._futures._reads.futures_requests import resolve_futures_account
from greenrobin_stocks._futures._reads.futures_routines import (
    read_futures_contract,
    read_futures_contract_by_id,
    read_futures_contracts,
    read_futures_quote_by_id,
    read_futures_quote_by_symbol,
    read_futures_quotes_by_id,
    read_login_futures_orders,
    read_login_futures_pnl,
    read_login_futures_positions,
)


class SyncMethods(SyncCore):
    """The futures read methods on ``Client``."""

    @requires_login
    def get_futures_contract(self, symbol: str) -> FuturesContract:
        """Read the futures contract with one symbol, with one request.

        Args:
            symbol: The contract's symbol: its root, month code and two-digit year, such as
                ``"ESZ26"``, without the leading ``/`` or the exchange code; trimmed and upper-cased
                before it is sent.

        Returns:
            The contract.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer, or its ``result``, isn't an object.
            UnknownContractError: No futures contract has the symbol: Robinhood answers
                404, chained as the ``__cause__``, or with no contract.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed, or can't go into a URL, such as ``"a/b"``,
                ``"a,b"`` or ``".."``.
        """
        return self._run(read_futures_contract(self._state, symbol))

    @requires_login
    def get_futures_contract_by_id(self, contract_id: str) -> FuturesContract:
        """Read the futures contract with one id, with one request.

        Args:
            contract_id: The contract's id, such as a ``FuturesContract``'s ``id``.

        Returns:
            The contract.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer isn't an object.
            UnknownContractError: No futures contract has the id: Robinhood answers 404,
                chained as the ``__cause__``, or with no contract.
            IncompleteResponseError: The contract found has no id; ``subject`` is the id,
                trimmed and lower-cased.
            TypeError: ``contract_id`` isn't a ``str``.
            ValueError: ``contract_id`` is empty once trimmed, or can't go into a URL, such as
                ``"a/b"``, ``"a,b"`` or ``".."``.
        """
        return self._run(read_futures_contract_by_id(self._state, contract_id))

    @requires_login
    def get_futures_contracts(
        self,
        *,
        contract_ids: str | Iterable[str] | None = None,
        product_ids: str | Iterable[str] | None = None,
    ) -> list[FuturesContract]:
        """List the futures contracts with the contract ids, or the product ids, given.

        Give exactly one of the two: one that isn't ``None`` counts as given, even when it holds no
        id. The ids go in one request per page, and every page is read.

        Args:
            contract_ids: One contract id or several, such as a ``FuturesContract``'s ``id``.
            product_ids: One product id or several, such as a ``FuturesContract``'s ``product_id``.

        Returns:
            The contracts, in Robinhood's order; ``[]`` when none matches, or with nothing sent when
            the ids given are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            TypeError: Neither or both of ``contract_ids`` and ``product_ids`` are given, or the one
                given isn't a ``str`` or an iterable of ``str``.
            ValueError: An id is empty once trimmed, or can't go into a URL, such as ``"a/b"``,
                ``"a,b"`` or ``".."``.
        """
        return self._run(
            read_futures_contracts(self._state, contract_ids=contract_ids, product_ids=product_ids)
        )

    @requires_login
    def get_futures_quote(self, symbol: str) -> FuturesQuote:
        """Read the quote of the futures contract with one symbol, with two requests.

        The contract is looked up by its symbol, then its quote is read by its id.

        Args:
            symbol: The contract's symbol, as ``get_futures_contract`` takes it.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The lookup's answer, or its ``result``, isn't an
                object; or the quotes answer has no ``data`` list, an item holds no quote, a
                quote names no id or an id not asked, or two quotes name one id.
            UnknownContractError: No futures contract has the symbol, and ``contract_id`` is
                ``None``; or the contract found has no quote, and ``contract_id`` is its id.
                ``symbol`` is set either way, and a 404 is chained as the ``__cause__``.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed, or can't go into a URL, such as ``"a/b"``,
                ``"a,b"`` or ``".."``.
        """
        return self._run(read_futures_quote_by_symbol(self._state, symbol))

    @requires_login
    def get_futures_quote_by_id(self, contract_id: str) -> FuturesQuote:
        """Read the quote of the futures contract with one id, with one request.

        Args:
            contract_id: The contract's id, such as a ``FuturesContract``'s ``id``.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer has no ``data`` list, an item holds no
                quote, a quote names no id or an id not asked, or two quotes name one id.
            UnknownContractError: Robinhood answers 404, chained as the ``__cause__``, and the
                message says no futures contract has the id; or it answers with no quote for the id,
                with no ``__cause__``, and the message says no quote was found. Robinhood's answer
                doesn't tell an id no contract has from a contract with no quote.
            TypeError: ``contract_id`` isn't a ``str``.
            ValueError: ``contract_id`` is empty once trimmed, or can't go into a URL, such as
                ``"a/b"``, ``"a,b"`` or ``".."``.
        """
        return self._run(read_futures_quote_by_id(self._state, contract_id))

    @requires_login
    def get_futures_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[FuturesQuote | UnknownContract]:
        """Read the quotes of several futures contracts by id, with one request.

        Each distinct id is sent once, lower-cased. A contract Robinhood leaves out, or answers
        with ``null``, is reported, not raised for.

        Args:
            contract_ids: One contract id, or several.

        Returns:
            One entry per distinct id, in the order first asked: its ``FuturesQuote``, or an
            ``UnknownContract`` naming the id; ``[]`` for no ids, with nothing sent.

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
        return self._run(read_futures_quotes_by_id(self._state, contract_ids))

    @requires_login
    def load_futures_profile(self) -> FuturesAccount | None:
        """Read the login's futures account, from every page of the accounts list.

        Returns:
            The futures account, or ``None`` when the login has none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return self._run(resolve_futures_account(self._state))

    @requires_login
    def get_all_futures_positions(self) -> list[FuturesPosition]:
        """Read the positions of the login's futures account.

        The futures account is read first, then every page of its positions. Every position is
        returned, none filtered out. No position field is modelled, quantity included: read each
        through ``.raw``.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, or when the login
            has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return self._run(read_login_futures_positions(self._state))

    @requires_login
    def get_all_futures_orders(self) -> list[FuturesOrder]:
        """Read every order of the login's futures account.

        The futures account is read first, then every page of its orders. Only ``order_id`` is
        modelled; every other key stays in ``.raw``.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, or when the login has
            no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return self._run(read_login_futures_orders(self._state))

    @requires_login
    def get_futures_pnl(self) -> FuturesPnl | None:
        """Read the profit, loss and cost basis of the login's futures account.

        The futures account is read first, then its P&L. No field is modelled: read the answer
        through ``.raw``.

        Returns:
            The P&L, or ``None`` when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return self._run(read_login_futures_pnl(self._state))


class AsyncMethods(AsyncCore):
    """The futures read methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_futures_contract(self, symbol: str) -> FuturesContract:
        """Read the futures contract with one symbol, with one request.

        Args:
            symbol: The contract's symbol: its root, month code and two-digit year, such as
                ``"ESZ26"``, without the leading ``/`` or the exchange code; trimmed and upper-cased
                before it is sent.

        Returns:
            The contract.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer, or its ``result``, isn't an object.
            UnknownContractError: No futures contract has the symbol: Robinhood answers
                404, chained as the ``__cause__``, or with no contract.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed, or can't go into a URL, such as ``"a/b"``,
                ``"a,b"`` or ``".."``.
        """
        return await self._run(read_futures_contract(self._state, symbol))

    @requires_login
    async def get_futures_contract_by_id(self, contract_id: str) -> FuturesContract:
        """Read the futures contract with one id, with one request.

        Args:
            contract_id: The contract's id, such as a ``FuturesContract``'s ``id``.

        Returns:
            The contract.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer isn't an object.
            UnknownContractError: No futures contract has the id: Robinhood answers 404,
                chained as the ``__cause__``, or with no contract.
            IncompleteResponseError: The contract found has no id; ``subject`` is the id,
                trimmed and lower-cased.
            TypeError: ``contract_id`` isn't a ``str``.
            ValueError: ``contract_id`` is empty once trimmed, or can't go into a URL, such as
                ``"a/b"``, ``"a,b"`` or ``".."``.
        """
        return await self._run(read_futures_contract_by_id(self._state, contract_id))

    @requires_login
    async def get_futures_contracts(
        self,
        *,
        contract_ids: str | Iterable[str] | None = None,
        product_ids: str | Iterable[str] | None = None,
    ) -> list[FuturesContract]:
        """List the futures contracts with the contract ids, or the product ids, given.

        Give exactly one of the two: one that isn't ``None`` counts as given, even when it holds no
        id. The ids go in one request per page, and every page is read.

        Args:
            contract_ids: One contract id or several, such as a ``FuturesContract``'s ``id``.
            product_ids: One product id or several, such as a ``FuturesContract``'s ``product_id``.

        Returns:
            The contracts, in Robinhood's order; ``[]`` when none matches, or with nothing sent when
            the ids given are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            TypeError: Neither or both of ``contract_ids`` and ``product_ids`` are given, or the one
                given isn't a ``str`` or an iterable of ``str``.
            ValueError: An id is empty once trimmed, or can't go into a URL, such as ``"a/b"``,
                ``"a,b"`` or ``".."``.
        """
        return await self._run(
            read_futures_contracts(self._state, contract_ids=contract_ids, product_ids=product_ids)
        )

    @requires_login
    async def get_futures_quote(self, symbol: str) -> FuturesQuote:
        """Read the quote of the futures contract with one symbol, with two requests.

        The contract is looked up by its symbol, then its quote is read by its id.

        Args:
            symbol: The contract's symbol, as ``get_futures_contract`` takes it.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The lookup's answer, or its ``result``, isn't an
                object; or the quotes answer has no ``data`` list, an item holds no quote, a
                quote names no id or an id not asked, or two quotes name one id.
            UnknownContractError: No futures contract has the symbol, and ``contract_id`` is
                ``None``; or the contract found has no quote, and ``contract_id`` is its id.
                ``symbol`` is set either way, and a 404 is chained as the ``__cause__``.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed, or can't go into a URL, such as ``"a/b"``,
                ``"a,b"`` or ``".."``.
        """
        return await self._run(read_futures_quote_by_symbol(self._state, symbol))

    @requires_login
    async def get_futures_quote_by_id(self, contract_id: str) -> FuturesQuote:
        """Read the quote of the futures contract with one id, with one request.

        Args:
            contract_id: The contract's id, such as a ``FuturesContract``'s ``id``.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer has no ``data`` list, an item holds no
                quote, a quote names no id or an id not asked, or two quotes name one id.
            UnknownContractError: Robinhood answers 404, chained as the ``__cause__``, and the
                message says no futures contract has the id; or it answers with no quote for the id,
                with no ``__cause__``, and the message says no quote was found. Robinhood's answer
                doesn't tell an id no contract has from a contract with no quote.
            TypeError: ``contract_id`` isn't a ``str``.
            ValueError: ``contract_id`` is empty once trimmed, or can't go into a URL, such as
                ``"a/b"``, ``"a,b"`` or ``".."``.
        """
        return await self._run(read_futures_quote_by_id(self._state, contract_id))

    @requires_login
    async def get_futures_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[FuturesQuote | UnknownContract]:
        """Read the quotes of several futures contracts by id, with one request.

        Each distinct id is sent once, lower-cased. A contract Robinhood leaves out, or answers
        with ``null``, is reported, not raised for.

        Args:
            contract_ids: One contract id, or several.

        Returns:
            One entry per distinct id, in the order first asked: its ``FuturesQuote``, or an
            ``UnknownContract`` naming the id; ``[]`` for no ids, with nothing sent.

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
        return await self._run(read_futures_quotes_by_id(self._state, contract_ids))

    @requires_login
    async def load_futures_profile(self) -> FuturesAccount | None:
        """Read the login's futures account, from every page of the accounts list.

        Returns:
            The futures account, or ``None`` when the login has none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return await self._run(resolve_futures_account(self._state))

    @requires_login
    async def get_all_futures_positions(self) -> list[FuturesPosition]:
        """Read the positions of the login's futures account.

        The futures account is read first, then every page of its positions. Every position is
        returned, none filtered out. No position field is modelled, quantity included: read each
        through ``.raw``.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, or when the login
            has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return await self._run(read_login_futures_positions(self._state))

    @requires_login
    async def get_all_futures_orders(self) -> list[FuturesOrder]:
        """Read every order of the login's futures account.

        The futures account is read first, then every page of its orders. Only ``order_id`` is
        modelled; every other key stays in ``.raw``.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, or when the login has
            no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return await self._run(read_login_futures_orders(self._state))

    @requires_login
    async def get_futures_pnl(self) -> FuturesPnl | None:
        """Read the profit, loss and cost basis of the login's futures account.

        The futures account is read first, then its P&L. No field is modelled: read the answer
        through ``.raw``.

        Returns:
            The P&L, or ``None`` when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return await self._run(read_login_futures_pnl(self._state))

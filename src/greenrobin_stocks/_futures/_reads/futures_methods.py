"""The futures read methods of ``Client`` and ``AsyncClient``: each guarded, over one routine.

The two mixins hold the same methods with the same docstrings, and nothing else.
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
        """Read the futures contract with one symbol.

        Every call reads it again; nothing is remembered.

        Args:
            symbol: The contract's symbol: its root, month code and two-digit year, such as
                ``"ESZ26"``, in any case, surrounding spaces ignored, without the leading
                ``/`` or the exchange code.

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
            ValueError: ``symbol`` is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return self._run(read_futures_contract(self._state, symbol))

    @requires_login
    def get_futures_contract_by_id(self, contract_id: str) -> FuturesContract:
        """Read the futures contract with one id.

        Every call reads it again; nothing is remembered.

        Args:
            contract_id: The contract's id, as a contract's ``id`` gives it.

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
            ValueError: ``contract_id`` is empty once trimmed, or can't be sent as given, such
                as ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return self._run(read_futures_contract_by_id(self._state, contract_id))

    @requires_login
    def get_futures_contracts(
        self,
        *,
        contract_ids: str | Iterable[str] | None = None,
        product_ids: str | Iterable[str] | None = None,
    ) -> list[FuturesContract]:
        """List the futures contracts by contract ids or by product ids.

        Give one criterion, not both; a criterion counts as given when it isn't ``None``,
        even when it holds no id. A criterion is one id or several, sent in one request per
        page, and every page is read.

        Args:
            contract_ids: Contract ids, as a contract's ``id`` gives them.
            product_ids: Product ids, as a contract's ``product_id`` gives them.

        Returns:
            The contracts Robinhood answers with, in its order, from every page; ``[]`` when
            none matches, or when the criterion given holds no id, in which case nothing is
            sent.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            TypeError: Neither or both criteria are given, or the one given isn't a ``str``
                or an iterable of ``str``.
            ValueError: An id is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return self._run(
            read_futures_contracts(self._state, contract_ids=contract_ids, product_ids=product_ids)
        )

    @requires_login
    def get_futures_quote(self, symbol: str) -> FuturesQuote:
        """Read the quote of the futures contract with one symbol.

        It looks the contract up by its symbol, then reads its quote by its id: two
        requests. Every call sends both again.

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
            UnknownContractError: ``symbol`` is set either way. No futures contract has the
                symbol: ``contract_id`` is ``None``. The contract found has no quote:
                ``contract_id`` is its id, and the message says it has no quote. A 404 is
                chained as the ``__cause__``.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return self._run(read_futures_quote_by_symbol(self._state, symbol))

    @requires_login
    def get_futures_quote_by_id(self, contract_id: str) -> FuturesQuote:
        """Read the quote of the futures contract with one id, in one request.

        Every call reads it again; nothing is remembered.

        Args:
            contract_id: The contract's id, as a contract's ``id`` gives it.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer has no ``data`` list, an item holds no
                quote, a quote names no id or an id not asked, or two quotes name one id.
            UnknownContractError: Robinhood answers 404, saying no futures contract has the id,
                with the 404 chained as the ``__cause__``; or answers with no quote for the
                id, saying no quote was found, with no ``__cause__``. Robinhood's answer
                doesn't tell an id no contract has from a contract with no quote.
            TypeError: ``contract_id`` isn't a ``str``.
            ValueError: ``contract_id`` is empty once trimmed, or can't be sent as given, such
                as ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return self._run(read_futures_quote_by_id(self._state, contract_id))

    @requires_login
    def get_futures_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[FuturesQuote | UnknownContract]:
        """Read the quotes of several futures contracts by id, in one request.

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
            ValueError: An id is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return self._run(read_futures_quotes_by_id(self._state, contract_ids))

    @requires_login
    def load_futures_profile(self) -> FuturesAccount | None:
        """Read the login's futures account.

        Every call reads it again; nothing is remembered.

        Returns:
            The futures account, or ``None`` when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts. Also when an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return self._run(resolve_futures_account(self._state))

    @requires_login
    def get_all_futures_positions(self) -> list[FuturesPosition]:
        """Read the positions of the login's futures account.

        It reads the futures account, then every page of its positions. Every position Robinhood
        sends is returned, none filtered out. No position field is modelled, quantity included:
        read each through ``.raw``. Every call reads them again.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, or when the login
            has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts. Also when an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return self._run(read_login_futures_positions(self._state))

    @requires_login
    def get_all_futures_orders(self) -> list[FuturesOrder]:
        """Read every order of the login's futures account.

        It reads the futures account, then every page of its orders. Every call reads them again.

        Only ``order_id`` is modelled; every other key stays in ``.raw``.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, or when the login has
            no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts. Also when an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return self._run(read_login_futures_orders(self._state))

    @requires_login
    def get_futures_pnl(self) -> FuturesPnl | None:
        """Read the profit, loss and cost basis of the login's futures account.

        It reads the futures account, then its P&L. No field is modelled: read the answer
        through ``.raw``. Every call reads it again.

        Returns:
            The P&L, or ``None`` when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts. Also when an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return self._run(read_login_futures_pnl(self._state))


class AsyncMethods(AsyncCore):
    """The futures read methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_futures_contract(self, symbol: str) -> FuturesContract:
        """Read the futures contract with one symbol.

        Every call reads it again; nothing is remembered.

        Args:
            symbol: The contract's symbol: its root, month code and two-digit year, such as
                ``"ESZ26"``, in any case, surrounding spaces ignored, without the leading
                ``/`` or the exchange code.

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
            ValueError: ``symbol`` is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return await self._run(read_futures_contract(self._state, symbol))

    @requires_login
    async def get_futures_contract_by_id(self, contract_id: str) -> FuturesContract:
        """Read the futures contract with one id.

        Every call reads it again; nothing is remembered.

        Args:
            contract_id: The contract's id, as a contract's ``id`` gives it.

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
            ValueError: ``contract_id`` is empty once trimmed, or can't be sent as given, such
                as ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return await self._run(read_futures_contract_by_id(self._state, contract_id))

    @requires_login
    async def get_futures_contracts(
        self,
        *,
        contract_ids: str | Iterable[str] | None = None,
        product_ids: str | Iterable[str] | None = None,
    ) -> list[FuturesContract]:
        """List the futures contracts by contract ids or by product ids.

        Give one criterion, not both; a criterion counts as given when it isn't ``None``,
        even when it holds no id. A criterion is one id or several, sent in one request per
        page, and every page is read.

        Args:
            contract_ids: Contract ids, as a contract's ``id`` gives them.
            product_ids: Product ids, as a contract's ``product_id`` gives them.

        Returns:
            The contracts Robinhood answers with, in its order, from every page; ``[]`` when
            none matches, or when the criterion given holds no id, in which case nothing is
            sent.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            TypeError: Neither or both criteria are given, or the one given isn't a ``str``
                or an iterable of ``str``.
            ValueError: An id is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return await self._run(
            read_futures_contracts(self._state, contract_ids=contract_ids, product_ids=product_ids)
        )

    @requires_login
    async def get_futures_quote(self, symbol: str) -> FuturesQuote:
        """Read the quote of the futures contract with one symbol.

        It looks the contract up by its symbol, then reads its quote by its id: two
        requests. Every call sends both again.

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
            UnknownContractError: ``symbol`` is set either way. No futures contract has the
                symbol: ``contract_id`` is ``None``. The contract found has no quote:
                ``contract_id`` is its id, and the message says it has no quote. A 404 is
                chained as the ``__cause__``.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return await self._run(read_futures_quote_by_symbol(self._state, symbol))

    @requires_login
    async def get_futures_quote_by_id(self, contract_id: str) -> FuturesQuote:
        """Read the quote of the futures contract with one id, in one request.

        Every call reads it again; nothing is remembered.

        Args:
            contract_id: The contract's id, as a contract's ``id`` gives it.

        Returns:
            The quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: The answer has no ``data`` list, an item holds no
                quote, a quote names no id or an id not asked, or two quotes name one id.
            UnknownContractError: Robinhood answers 404, saying no futures contract has the id,
                with the 404 chained as the ``__cause__``; or answers with no quote for the
                id, saying no quote was found, with no ``__cause__``. Robinhood's answer
                doesn't tell an id no contract has from a contract with no quote.
            TypeError: ``contract_id`` isn't a ``str``.
            ValueError: ``contract_id`` is empty once trimmed, or can't be sent as given, such
                as ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return await self._run(read_futures_quote_by_id(self._state, contract_id))

    @requires_login
    async def get_futures_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[FuturesQuote | UnknownContract]:
        """Read the quotes of several futures contracts by id, in one request.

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
            ValueError: An id is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken.
        """
        return await self._run(read_futures_quotes_by_id(self._state, contract_ids))

    @requires_login
    async def load_futures_profile(self) -> FuturesAccount | None:
        """Read the login's futures account.

        Every call reads it again; nothing is remembered.

        Returns:
            The futures account, or ``None`` when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts. Also when an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return await self._run(resolve_futures_account(self._state))

    @requires_login
    async def get_all_futures_positions(self) -> list[FuturesPosition]:
        """Read the positions of the login's futures account.

        It reads the futures account, then every page of its positions. Every position Robinhood
        sends is returned, none filtered out. No position field is modelled, quantity included:
        read each through ``.raw``. Every call reads them again.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, or when the login
            has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts. Also when an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return await self._run(read_login_futures_positions(self._state))

    @requires_login
    async def get_all_futures_orders(self) -> list[FuturesOrder]:
        """Read every order of the login's futures account.

        It reads the futures account, then every page of its orders. Every call reads them again.

        Only ``order_id`` is modelled; every other key stays in ``.raw``.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, or when the login has
            no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts. Also when an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return await self._run(read_login_futures_orders(self._state))

    @requires_login
    async def get_futures_pnl(self) -> FuturesPnl | None:
        """Read the profit, loss and cost basis of the login's futures account.

        It reads the futures account, then its P&L. No field is modelled: read the answer
        through ``.raw``. Every call reads it again.

        Returns:
            The P&L, or ``None`` when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts. Also when an account entry isn't an object.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the
                login.
        """
        return await self._run(read_login_futures_pnl(self._state))

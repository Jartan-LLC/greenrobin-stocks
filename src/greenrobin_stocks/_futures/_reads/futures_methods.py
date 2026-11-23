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
    resolve_futures_account,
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
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownContractError: No futures contract has the symbol: Robinhood answers
                404, or with no contract.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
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
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownContractError: No futures contract has the id: Robinhood answers 404,
                or with no contract.
            IncompleteResponseError: The contract found has no id; ``subject`` is the id,
                trimmed and lower-cased.
            TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
            ValueError: ``contract_id`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
        """
        return self._run(read_futures_contract_by_id(self._state, contract_id))

    @requires_login
    def get_futures_contracts(
        self,
        *,
        contract_ids: str | Iterable[str] | None = None,
        product_ids: str | Iterable[str] | None = None,
    ) -> list[FuturesContract]:
        """List the futures contracts by contract ids, product ids or both.

        Give either criterion or both; each is one id or several, sent in one request.
        Whether Robinhood answers with the contracts matching either criterion or only
        those matching both is unconfirmed. A criterion given with no id is left out, and
        the other is sent alone. Every page is read.

        Args:
            contract_ids: Contract ids, as a contract's ``id`` gives them.
            product_ids: Product ids, as a contract's ``productId`` gives them.

        Returns:
            The contracts Robinhood answers with, in its order, from every page; ``[]`` when
            none matches, or when each criterion given holds no id, in which case nothing is
            sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            TypeError: Neither criterion is given, or one isn't a ``str`` or an iterable of
                ``str``; nothing is sent.
            ValueError: An id is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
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
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownContractError: No futures contract has the symbol, or Robinhood has no
                quote for the contract found; either way ``symbol`` is set and
                ``contract_id`` is ``None``.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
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
        return self._run(read_futures_quote_by_id(self._state, contract_id))

    @requires_login
    def get_futures_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[FuturesQuote | UnknownContract]:
        """Read the quotes of several futures contracts by id, in one request.

        Each distinct id is sent once, lower-cased, and each quote is matched to its id by
        the quote's ``instrument_id``, not by its place in the answer. A contract Robinhood
        leaves out, or answers with ``null``, is reported, not raised for.

        Args:
            contract_ids: One contract id, or several.

        Returns:
            One entry per distinct id, in the order first asked: its ``FuturesQuote``, or an
            ``UnknownContract`` naming the id; ``[]`` for no ids, with nothing sent.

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
        return self._run(read_futures_quotes_by_id(self._state, contract_ids))

    @requires_login
    def load_futures_profile(self) -> FuturesAccount | None:
        """Read the login's futures account.

        It reads Robinhood's list of the login's Ceres accounts, every page, and takes the first
        ``FUTURES`` entry. Every call reads it again; nothing is remembered.

        Returns:
            The futures account, or ``None`` when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when an account entry isn't an object.
        """
        return self._run(resolve_futures_account(self._state))

    @requires_login
    def get_all_futures_positions(self) -> list[FuturesPosition]:
        """Read the positions of the login's futures account.

        It reads the futures account, then every page of its positions. No position field is
        modelled, quantity included: read each through ``.raw``. No position is left out: no
        recorded answer shows which field holds a position's size, so no read of open
        positions alone is offered. Every call reads them again.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, and ``[]``, with
            nothing sent after the accounts read, when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id; nothing further is sent.
        """
        return self._run(read_login_futures_positions(self._state))

    @requires_login
    def get_all_futures_orders(self) -> list[FuturesOrder]:
        """Read every order of the login's futures account.

        It reads the futures account, then every page of its orders, each page after the
        first by Robinhood's cursor. Every call reads them again.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, and ``[]``, with
            nothing sent after the accounts read, when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id; nothing further is sent.
        """
        return self._run(read_login_futures_orders(self._state))

    @requires_login
    def get_futures_pnl(self) -> FuturesPnl | None:
        """Read the profit, loss and cost basis of the login's futures account.

        It reads the futures account, then its P&L. No field of the answer is shown by public
        evidence, so read it through ``.raw``. Every call reads it again.

        Returns:
            The P&L, or ``None``, with nothing sent after the accounts read, when the login has
            no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id; nothing further is sent.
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
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownContractError: No futures contract has the symbol: Robinhood answers
                404, or with no contract.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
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
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownContractError: No futures contract has the id: Robinhood answers 404,
                or with no contract.
            IncompleteResponseError: The contract found has no id; ``subject`` is the id,
                trimmed and lower-cased.
            TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
            ValueError: ``contract_id`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
        """
        return await self._run(read_futures_contract_by_id(self._state, contract_id))

    @requires_login
    async def get_futures_contracts(
        self,
        *,
        contract_ids: str | Iterable[str] | None = None,
        product_ids: str | Iterable[str] | None = None,
    ) -> list[FuturesContract]:
        """List the futures contracts by contract ids, product ids or both.

        Give either criterion or both; each is one id or several, sent in one request.
        Whether Robinhood answers with the contracts matching either criterion or only
        those matching both is unconfirmed. A criterion given with no id is left out, and
        the other is sent alone. Every page is read.

        Args:
            contract_ids: Contract ids, as a contract's ``id`` gives them.
            product_ids: Product ids, as a contract's ``productId`` gives them.

        Returns:
            The contracts Robinhood answers with, in its order, from every page; ``[]`` when
            none matches, or when each criterion given holds no id, in which case nothing is
            sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            TypeError: Neither criterion is given, or one isn't a ``str`` or an iterable of
                ``str``; nothing is sent.
            ValueError: An id is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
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
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownContractError: No futures contract has the symbol, or Robinhood has no
                quote for the contract found; either way ``symbol`` is set and
                ``contract_id`` is ``None``.
            IncompleteResponseError: The contract found has no id; ``subject`` is the
                symbol, trimmed and upper-cased.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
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
        return await self._run(read_futures_quote_by_id(self._state, contract_id))

    @requires_login
    async def get_futures_quotes_by_id(
        self, contract_ids: str | Iterable[str]
    ) -> list[FuturesQuote | UnknownContract]:
        """Read the quotes of several futures contracts by id, in one request.

        Each distinct id is sent once, lower-cased, and each quote is matched to its id by
        the quote's ``instrument_id``, not by its place in the answer. A contract Robinhood
        leaves out, or answers with ``null``, is reported, not raised for.

        Args:
            contract_ids: One contract id, or several.

        Returns:
            One entry per distinct id, in the order first asked: its ``FuturesQuote``, or an
            ``UnknownContract`` naming the id; ``[]`` for no ids, with nothing sent.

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
        return await self._run(read_futures_quotes_by_id(self._state, contract_ids))

    @requires_login
    async def load_futures_profile(self) -> FuturesAccount | None:
        """Read the login's futures account.

        It reads Robinhood's list of the login's Ceres accounts, every page, and takes the first
        ``FUTURES`` entry. Every call reads it again; nothing is remembered.

        Returns:
            The futures account, or ``None`` when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: Also when an account entry isn't an object.
        """
        return await self._run(resolve_futures_account(self._state))

    @requires_login
    async def get_all_futures_positions(self) -> list[FuturesPosition]:
        """Read the positions of the login's futures account.

        It reads the futures account, then every page of its positions. No position field is
        modelled, quantity included: read each through ``.raw``. No position is left out: no
        recorded answer shows which field holds a position's size, so no read of open
        positions alone is offered. Every call reads them again.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none, and ``[]``, with
            nothing sent after the accounts read, when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id; nothing further is sent.
        """
        return await self._run(read_login_futures_positions(self._state))

    @requires_login
    async def get_all_futures_orders(self) -> list[FuturesOrder]:
        """Read every order of the login's futures account.

        It reads the futures account, then every page of its orders, each page after the
        first by Robinhood's cursor. Every call reads them again.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there is none, and ``[]``, with
            nothing sent after the accounts read, when the login has no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id; nothing further is sent.
        """
        return await self._run(read_login_futures_orders(self._state))

    @requires_login
    async def get_futures_pnl(self) -> FuturesPnl | None:
        """Read the profit, loss and cost basis of the login's futures account.

        It reads the futures account, then its P&L. No field of the answer is shown by public
        evidence, so read it through ``.raw``. Every call reads it again.

        Returns:
            The P&L, or ``None``, with nothing sent after the accounts read, when the login has
            no futures account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. A page that fails fails the whole read.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            IncompleteResponseError: The futures account has no id; nothing further is sent.
        """
        return await self._run(read_login_futures_pnl(self._state))

# API changes from 3.4.16 to 4.0.0

Every public-API change from greenrobin-stocks 3.4.16 to 4.0.0: what became of each name 3.4.16 exported, then the whole 4.0.0 surface, with every `Client` and `AsyncClient` method's signature.

## 3.4.16 names

Each name in 3.4.16's `__all__`. A kept name is a method of both `Client` and `AsyncClient`; calling it at package level raises an error that points to `Client`. In the "Issue or decision" column, `#n` is a GitHub issue, an N- or R- id is a rule of the Public API convention page, and "dead-endpoint removal" marks a name removed without an issue because its endpoint answers 404.

| 3.4.16 name | Fate | 4.0.0 method | Reason | Issue or decision |
| --- | --- | --- | --- | --- |
| `build_holdings` | kept |  |  |  |
| `build_user_profile` | renamed | `build_account_summary` | it returns one account's `AccountSummary`, not a user profile; no alias | #230, convention N-3 |
| `cancel_all_crypto_orders` | kept |  |  |  |
| `cancel_all_option_orders` | kept |  |  |  |
| `cancel_all_stock_orders` | kept |  |  |  |
| `cancel_crypto_order` | kept |  |  |  |
| `cancel_option_order` | kept |  |  |  |
| `cancel_stock_order` | kept |  |  |  |
| `delete_symbols_from_watchlist` | kept |  |  |  |
| `deposit_funds_to_robinhood_account` | kept |  |  |  |
| `download_all_documents` | kept |  |  |  |
| `download_document` | kept |  |  |  |
| `export_completed_crypto_orders` | kept |  |  |  |
| `export_completed_option_orders` | kept |  |  |  |
| `export_completed_stock_orders` | kept |  |  |  |
| `filter_data` | removed |  | it implemented `info=`, which 4.0.0 drops; read a model's attributes instead | #60, convention N-7 and R-4 |
| `find_instrument_data` | kept |  |  |  |
| `find_options_by_expiration` | kept |  |  |  |
| `find_options_by_expiration_and_strike` | kept |  |  |  |
| `find_options_by_specific_profitability` | kept |  |  |  |
| `find_options_by_strike` | kept |  |  |  |
| `find_stock_orders` | kept |  |  |  |
| `find_tradable_options` | kept |  |  |  |
| `get_aggregate_open_positions` | kept |  |  |  |
| `get_aggregate_positions` | kept |  |  |  |
| `get_all_crypto_orders` | kept |  |  |  |
| `get_all_open_crypto_orders` | kept |  |  |  |
| `get_all_open_option_orders` | kept |  |  |  |
| `get_all_open_stock_orders` | kept |  |  |  |
| `get_all_option_orders` | kept |  |  |  |
| `get_all_option_positions` | kept |  |  |  |
| `get_all_positions` | kept |  |  |  |
| `get_all_stock_orders` | kept |  |  |  |
| `get_all_stocks_from_market_tag` | removed |  | its midlands/tags endpoint answers 404, and nothing replaces it | #61 |
| `get_all_watchlists` | kept |  |  |  |
| `get_bank_account_info` | kept |  |  |  |
| `get_bank_transfers` | kept |  |  |  |
| `get_card_transactions` | kept |  |  |  |
| `get_chains` | kept |  |  |  |
| `get_crypto_currency_pairs` | kept |  |  |  |
| `get_crypto_historicals` | kept |  |  |  |
| `get_crypto_info` | kept |  |  |  |
| `get_crypto_order_info` | kept |  |  |  |
| `get_crypto_positions` | kept |  |  |  |
| `get_crypto_quote` | kept |  |  |  |
| `get_crypto_quote_from_id` | renamed | `get_crypto_quote_by_id` | `_from_id` is a style no other name uses: every other read by id ends in `_by_id`; no alias | convention N-3 |
| `get_currency_pairs` | removed |  | the same data is read by `get_crypto_currency_pairs` | #74 |
| `get_day_trades` | kept |  |  |  |
| `get_dividends` | kept |  |  |  |
| `get_dividends_by_instrument` | kept |  |  |  |
| `get_documents` | kept |  |  |  |
| `get_earnings` | kept |  |  |  |
| `get_events` | kept |  |  |  |
| `get_fundamentals` | kept |  |  |  |
| `get_historical_portfolio` | kept |  |  |  |
| `get_instrument_by_url` | kept |  |  |  |
| `get_instruments_by_symbols` | kept |  |  |  |
| `get_interest_payments` | kept |  |  |  |
| `get_latest_notification` | removed |  | its notification_tracker endpoint answers 404, and nothing replaces it | dead-endpoint removal |
| `get_latest_price` | kept |  |  |  |
| `get_linked_bank_accounts` | kept |  |  |  |
| `get_margin_calls` | kept |  |  |  |
| `get_margin_interest` | kept |  |  |  |
| `get_market_hours` | kept |  |  |  |
| `get_market_next_open_hours` | kept |  |  |  |
| `get_market_next_open_hours_after_date` | kept |  |  |  |
| `get_market_options` | removed |  | the same orders are read by `get_all_option_orders`, as `OptionOrder` models | #24 |
| `get_market_today_hours` | kept |  |  |  |
| `get_markets` | kept |  |  |  |
| `get_name_by_symbol` | kept |  |  |  |
| `get_name_by_url` | kept |  |  |  |
| `get_news` | kept |  |  |  |
| `get_notifications` | renamed | `get_notification_devices` | it returns the devices registered for push notifications, not notifications; no alias | #230, convention N-3 |
| `get_open_option_positions` | kept |  |  |  |
| `get_open_stock_positions` | kept |  |  |  |
| `get_option_historicals` | kept |  |  |  |
| `get_option_instrument_data` | kept |  |  |  |
| `get_option_instrument_data_by_id` | kept |  |  |  |
| `get_option_market_data` | kept |  |  |  |
| `get_option_market_data_by_id` | kept |  |  |  |
| `get_option_order_info` | kept |  |  |  |
| `get_pricebook_by_id` | kept |  |  |  |
| `get_pricebook_by_symbol` | kept |  |  |  |
| `get_quotes` | kept |  |  |  |
| `get_ratings` | kept |  |  |  |
| `get_referrals` | kept |  |  |  |
| `get_splits` | kept |  |  |  |
| `get_stock_historicals` | kept |  |  |  |
| `get_stock_loan_payments` | kept |  |  |  |
| `get_stock_order_info` | kept |  |  |  |
| `get_stock_quote_by_id` | kept |  |  |  |
| `get_stock_quote_by_symbol` | kept |  |  |  |
| `get_subscription_fees` | kept |  |  |  |
| `get_symbol_by_url` | kept |  |  |  |
| `get_top_100` | removed |  | its midlands/tags endpoint answers 404, and nothing replaces it | #61 |
| `get_top_movers` | removed |  | its midlands/tags endpoint answers 404, and nothing replaces it | #61 |
| `get_top_movers_sp500` | kept |  |  |  |
| `get_total_dividends` | kept |  |  |  |
| `get_watchlist_by_name` | kept |  |  |  |
| `get_wire_transfers` | removed |  | its wire/transfers endpoint answers 404, and nothing replaces it | dead-endpoint removal |
| `load_account_profile` | kept |  |  |  |
| `load_basic_profile` | kept |  |  |  |
| `load_crypto_profile` | kept |  |  |  |
| `load_investment_profile` | kept |  |  |  |
| `load_phoenix_account` | renamed | `load_unified_account` | it reads the bonfire host's unified account, not the phoenix host, which no longer answers; no alias | #51, #230, convention N-3 |
| `load_portfolio_profile` | kept |  |  |  |
| `load_security_profile` | kept |  |  |  |
| `load_user_profile` | kept |  |  |  |
| `login` | kept |  |  |  |
| `logout` | kept |  |  |  |
| `order` | kept |  |  |  |
| `order_buy_crypto_by_price` | kept |  |  |  |
| `order_buy_crypto_by_quantity` | kept |  |  |  |
| `order_buy_crypto_limit` | kept |  |  |  |
| `order_buy_crypto_limit_by_price` | kept |  |  |  |
| `order_buy_fractional_by_price` | kept |  |  |  |
| `order_buy_fractional_by_quantity` | kept |  |  |  |
| `order_buy_limit` | kept |  |  |  |
| `order_buy_market` | kept |  |  |  |
| `order_buy_option_limit` | kept |  |  |  |
| `order_buy_option_stop_limit` | kept |  |  |  |
| `order_buy_stop_limit` | kept |  |  |  |
| `order_buy_stop_loss` | kept |  |  |  |
| `order_buy_trailing_stop` | kept |  |  |  |
| `order_crypto` | kept |  |  |  |
| `order_option_credit_spread` | kept |  |  |  |
| `order_option_debit_spread` | kept |  |  |  |
| `order_option_spread` | kept |  |  |  |
| `order_sell_crypto_by_price` | kept |  |  |  |
| `order_sell_crypto_by_quantity` | kept |  |  |  |
| `order_sell_crypto_limit` | kept |  |  |  |
| `order_sell_crypto_limit_by_price` | kept |  |  |  |
| `order_sell_fractional_by_price` | kept |  |  |  |
| `order_sell_fractional_by_quantity` | kept |  |  |  |
| `order_sell_limit` | kept |  |  |  |
| `order_sell_market` | kept |  |  |  |
| `order_sell_option_limit` | kept |  |  |  |
| `order_sell_option_stop_limit` | kept |  |  |  |
| `order_sell_stop_limit` | kept |  |  |  |
| `order_sell_stop_loss` | kept |  |  |  |
| `order_sell_trailing_stop` | kept |  |  |  |
| `post_symbols_to_watchlist` | kept |  |  |  |
| `request_delete` | removed |  | a failed request raises with Robinhood's status and body | #60, convention N-7 |
| `request_document` | removed |  | it returned an HTTP library's response type; the document methods download documents | #60, convention N-7 |
| `request_get` | removed |  | a failed request raises with Robinhood's status and body, so the method a caller already calls shows the failure | #60, convention N-7 |
| `request_post` | removed |  | a rejected order or transfer raises with Robinhood's status and body | #60, convention N-7 |
| `unlink_bank_account` | kept |  |  |  |
| `update_session` | removed |  | each client holds its own session, and `http_client=` gives a caller its own headers, proxies and hooks | #60, convention N-7 |
| `withdrawl_funds_to_bank_account` | renamed | `withdraw_funds_to_bank_account` | the 3.4.16 name is misspelled; no alias | #60, convention N-3 |

## 4.0.0 exports

Each name in `greenrobin_stocks.__all__`, with its kind: `client`, `model` (a class whose instances hold one response record), `exception` or `type`.

- `Client`: client
- `AsyncClient`: client
- `GreenrobinStocksError`: exception
- `LoginRequiredError`: exception
- `RemovedNameError`: exception
- `CancelAllError`: exception
- `ConnectionFailedError`: exception
- `RequestFailedError`: exception
- `RequestRefusedError`: exception
- `RequestTimeoutError`: exception
- `RetryLaterError`: exception
- `UnexpectedResponseError`: exception
- `UnreadableFieldError`: exception
- `Money`: model
- `FullLoginRequiredError`: exception
- `LoginKind`: type
- `LoginState`: type
- `SessionUsernameMismatchError`: exception
- `VerificationTimeoutError`: exception
- `StockInstrument`: model
- `StockInstrumentTradability`: model
- `StockQuote`: model
- `Pricebook`: model
- `PricebookLevel`: model
- `PricebookPrice`: model
- `UnknownSymbol`: type
- `NoPrice`: type
- `UnknownSymbolError`: exception
- `IncompleteResponseError`: exception
- `Fundamentals`: model
- `StockHistoricalSeries`: model
- `StockHistoricalBar`: model
- `RatingOverview`: model
- `RatingSummary`: model
- `Rating`: model
- `Earnings`: model
- `EarningsEps`: model
- `EarningsReport`: model
- `EarningsCall`: model
- `NewsArticle`: model
- `Split`: model
- `Market`: model
- `MarketHours`: model
- `IndexOptionsExtendedHours`: model
- `EquityOptionsExtendedHours`: model
- `Mover`: model
- `MoverPriceMovement`: model
- `UnknownMarketError`: exception
- `Account`: model
- `AccountCashBalance`: model
- `AccountMarginBalance`: model
- `Portfolio`: model
- `DefaultAccountError`: exception
- `MultipleProductAccountsError`: exception
- `UserProfile`: model
- `UserProfileOrigin`: model
- `BasicProfile`: model
- `InvestmentProfile`: model
- `SecurityProfile`: model
- `StockPosition`: model
- `Dividend`: model
- `DividendSummary`: model
- `DayTradeHistory`: model
- `DayTrade`: model
- `MarginCall`: model
- `AccountSummary`: model
- `TaxLot`: model
- `SelectedTaxLot`: model
- `ClosedTaxLot`: model
- `UnifiedAccount`: model
- `UnifiedAccountEquities`: model
- `UnifiedAccountCrypto`: model
- `UnifiedAccountMarginHealth`: model
- `StockHolding`: model
- `PortfolioHistoricalSeries`: model
- `PortfolioHistoricalPoint`: model
- `PortfolioHistoricalSpanSet`: model
- `PortfolioHistoricalSpan`: model
- `BankAccount`: model
- `BankTransfer`: model
- `InternalTransfer`: model
- `UnifiedTransfer`: model
- `CardTransaction`: model
- `StockLoanPayment`: model
- `InterestPayment`: model
- `MarginInterestCharge`: model
- `SubscriptionFeeRefund`: model
- `SubscriptionFee`: model
- `ReferralRewardStock`: model
- `ReferralReward`: model
- `Referral`: model
- `NotificationDevice`: model
- `OptionChain`: model
- `OptionChainUnderlying`: model
- `OptionTickSchedule`: model
- `OptionInstrument`: model
- `NoTradableChainError`: exception
- `OptionNotFoundError`: exception
- `AmbiguousOptionError`: exception
- `InactiveOptionError`: exception
- `OptionQuote`: model
- `QuotedOption`: type
- `NoTradableChain`: type
- `ProfitabilityKeywords`: type
- `OptionPosition`: model
- `OptionAggregatePosition`: model
- `OptionAggregatePositionLeg`: model
- `OptionHistoricalBar`: model
- `OptionEvent`: model
- `StockOrder`: model
- `StockOrderExecution`: model
- `StockOrderFilters`: type
- `TaxLotToSell`: type
- `OptionOrder`: model
- `OptionOrderLeg`: model
- `OptionOrderExecution`: model
- `CryptoAccount`: model
- `CryptoCurrency`: model
- `CryptoCurrencyPair`: model
- `CryptoHistoricalBar`: model
- `CryptoOrder`: model
- `CryptoOrderExecution`: model
- `CryptoPosition`: model
- `CryptoQuote`: model
- `NoCryptoAccountError`: exception
- `UnknownCryptoPairError`: exception
- `UnusableCryptoDataError`: exception
- `Document`: model
- `Watchlist`: model
- `WatchlistItem`: model
- `OptionWatchlistItem`: model
- `WatchlistEdit`: model
- `UnknownWatchlistError`: exception
- `AmbiguousWatchlistError`: exception
- `WatchlistKindError`: exception
- `UnknownSymbolsError`: exception
- `SymbolsNotInWatchlistError`: exception
- `UnknownContract`: type
- `UnknownContractError`: exception
- `FuturesContract`: model
- `FuturesQuote`: model
- `FuturesAccount`: model
- `FuturesPosition`: model
- `FuturesOrder`: model
- `FuturesPnl`: model
- `EventContractQuote`: model
- `EventContractAccount`: model
- `EventContractPosition`: model
- `EventContractOrderLeg`: model
- `EventContractOrder`: model
- `NoContractAccountError`: exception
- `QuoteStream`: type
- `AsyncQuoteStream`: type
- `StockQuoteUpdate`: model
- `UnknownQuoteSymbolsError`: exception
- `QuoteStreamError`: exception
- `QuoteStreamEndedError`: exception
- `QuoteStreamTimeoutError`: exception
- `CryptoApiKeysMissingError`: exception
- `CryptoApiKeysRefusedError`: exception
- `CryptoApiAccount`: model
- `CryptoApiBidAsk`: model
- `CryptoApiEstimatedPrice`: model
- `CryptoApiHolding`: model
- `CryptoApiTradingPair`: model
- `CryptoApiOrder`: model
- `CryptoApiOrderConfig`: model
- `CryptoApiOrderExecution`: model
- `CryptoApiOrderSentError`: exception
- `CryptoApiOrderRefusedError`: exception
- `CryptoApiOrderRetryLaterError`: exception
- `CryptoApiOrderKeysRefusedError`: exception
- `CryptoApiOrderTimeoutError`: exception
- `CryptoApiOrderConnectionFailedError`: exception
- `CryptoApiOrderUnexpectedResponseError`: exception

## Client

Each public method of `Client`, its constructor included.

- `Client.__init__(*, http_client: httpx2.Client | None = None, timeout: float = <default>, max_retries: int = 3, session_dir: str | os.PathLike[str] | None = None, session_name: str = '', store_session: bool = True, expires_in: int = 86400, scope: str = 'internal', keep_alive_age: float | None = 86400) -> None`
- `Client.build_account_summary(*, account_number: str | None = None) -> AccountSummary`
- `Client.build_all_holdings(*, with_dividends: bool = False) -> list[StockHolding]`
- `Client.build_holdings(*, account_number: str | None = None, with_dividends: bool = False) -> dict[str, StockHolding]`
- `Client.cancel_all_crypto_api_orders() -> list[CryptoApiOrder]`
- `Client.cancel_all_crypto_orders() -> list[CryptoOrder]`
- `Client.cancel_all_option_orders(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionOrder]`
- `Client.cancel_all_stock_orders(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[StockOrder]`
- `Client.cancel_crypto_api_order(order_id: str) -> CryptoApiOrder | None`
- `Client.cancel_crypto_order(order_id: str) -> CryptoOrder | None`
- `Client.cancel_futures_order(order_id: str) -> FuturesOrder | None`
- `Client.cancel_option_order(order_id: str) -> OptionOrder | None`
- `Client.cancel_stock_order(order_id: str) -> StockOrder | None`
- `Client.close() -> None`
- `Client.create_watchlist(name: str) -> Watchlist`
- `Client.delete_symbols_from_watchlist(input_symbols: str | collections.abc.Iterable[str], *, name: str) -> list[WatchlistEdit | None]`
- `Client.delete_watchlist(name: str) -> Watchlist | None`
- `Client.deposit_funds_to_robinhood_account(ach_relationship: str, amount: decimal.Decimal | str | int, *, account_number: str | None = None, ref_id: str | None = None) -> BankTransfer`
- `Client.download_all_documents(*, doctype: str | None = None, dir_path: str | os.PathLike[str] | None = None, account_number: str | collections.abc.Sequence[str] | None = None) -> list[pathlib.Path]`
- `Client.download_document(url: str, *, file_name: str | None = None, dir_path: str | os.PathLike[str] | None = None) -> pathlib.Path`
- `Client.export_completed_crypto_orders(dir_path: str | os.PathLike[str], *, file_name: str | os.PathLike[str] | None = None) -> pathlib.Path`
- `Client.export_completed_option_orders(dir_path: str | os.PathLike[str], *, file_name: str | os.PathLike[str] | None = None, account_number: str | collections.abc.Sequence[str] | None = None) -> pathlib.Path`
- `Client.export_completed_stock_orders(dir_path: str | os.PathLike[str], *, file_name: str | os.PathLike[str] | None = None, account_number: str | collections.abc.Sequence[str] | None = None) -> pathlib.Path`
- `Client.find_instrument_data(query: str) -> list[StockInstrument]`
- `Client.find_options_by_expiration(input_symbols: str | collections.abc.Iterable[str], expiration_date: str | datetime.date, *, option_type: Literal['call', 'put'] | None = None) -> list[QuotedOption | UnknownSymbol | NoTradableChain]`
- `Client.find_options_by_expiration_and_strike(input_symbols: str | collections.abc.Iterable[str], expiration_date: str | datetime.date, strike_price: decimal.Decimal | str | int, *, option_type: Literal['call', 'put'] | None = None) -> list[QuotedOption | UnknownSymbol | NoTradableChain]`
- `Client.find_options_by_specific_profitability(input_symbols: str | collections.abc.Iterable[str], **options: Unpack[ProfitabilityKeywords]) -> list[QuotedOption | UnknownSymbol | NoTradableChain]`
- `Client.find_options_by_strike(input_symbols: str | collections.abc.Iterable[str], strike_price: decimal.Decimal | str | int, *, option_type: Literal['call', 'put'] | None = None) -> list[QuotedOption | UnknownSymbol | NoTradableChain]`
- `Client.find_stock_orders(*, account_number: str | collections.abc.Sequence[str] | None = None, **filters: Unpack[StockOrderFilters]) -> list[StockOrder]`
- `Client.find_tradable_options(symbol: str, *, expiration_date: str | datetime.date | None = None, strike_price: decimal.Decimal | str | int | None = None, option_type: Literal['call', 'put'] | None = None) -> list[OptionInstrument]`
- `Client.get_aggregate_open_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionAggregatePosition]`
- `Client.get_aggregate_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionAggregatePosition]`
- `Client.get_all_accounts() -> list[Account]`
- `Client.get_all_crypto_api_orders(*, created_at_start: str | datetime.date | None = None, created_at_end: str | datetime.date | None = None, updated_at_start: str | datetime.date | None = None, updated_at_end: str | datetime.date | None = None, symbol: str | None = None, side: Literal['buy', 'sell'] | None = None, order_type: Literal['limit', 'market', 'stop_limit', 'stop_loss'] | None = None, state: Literal['open', 'canceled', 'partially_filled', 'filled', 'failed'] | None = None) -> list[CryptoApiOrder]`
- `Client.get_all_crypto_orders() -> list[CryptoOrder]`
- `Client.get_all_event_contract_orders() -> list[EventContractOrder]`
- `Client.get_all_event_contract_positions() -> list[EventContractPosition]`
- `Client.get_all_futures_orders() -> list[FuturesOrder]`
- `Client.get_all_futures_positions() -> list[FuturesPosition]`
- `Client.get_all_open_crypto_api_orders() -> list[CryptoApiOrder]`
- `Client.get_all_open_crypto_orders() -> list[CryptoOrder]`
- `Client.get_all_open_option_orders(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionOrder]`
- `Client.get_all_open_stock_orders(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[StockOrder]`
- `Client.get_all_option_orders(*, account_number: str | collections.abc.Sequence[str] | None = None, start_date: str | datetime.date | None = None) -> list[OptionOrder]`
- `Client.get_all_option_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionPosition]`
- `Client.get_all_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[StockPosition]`
- `Client.get_all_stock_orders(*, account_number: str | collections.abc.Sequence[str] | None = None, start_date: str | datetime.date | None = None) -> list[StockOrder]`
- `Client.get_all_watchlists() -> list[Watchlist]`
- `Client.get_bank_account_info(bank_id: str) -> BankAccount`
- `Client.get_bank_transfers(*, direction: Literal['received'] | None = None) -> list[BankTransfer]`
- `Client.get_card_transactions() -> list[CardTransaction]`
- `Client.get_chains(symbol: str) -> OptionChain`
- `Client.get_closed_tax_lots(order_id: str, *, account_number: str | None = None) -> list[ClosedTaxLot]`
- `Client.get_crypto_api_account() -> CryptoApiAccount`
- `Client.get_crypto_api_best_bid_ask(input_symbols: str | collections.abc.Iterable[str]) -> list[CryptoApiBidAsk | UnknownSymbol]`
- `Client.get_crypto_api_estimated_price(symbol: str, quantity: decimal.Decimal | str | int, side: Literal['bid', 'ask']) -> CryptoApiEstimatedPrice`
- `Client.get_crypto_api_holdings() -> list[CryptoApiHolding]`
- `Client.get_crypto_api_order_info(order_id: str) -> CryptoApiOrder`
- `Client.get_crypto_api_raw(path: str) -> collections.abc.Mapping[str, object] | collections.abc.Sequence[object] | str | int | float | bool | None`
- `Client.get_crypto_api_trading_pairs() -> list[CryptoApiTradingPair]`
- `Client.get_crypto_api_trading_pairs_by_symbols(input_symbols: str | collections.abc.Iterable[str]) -> list[CryptoApiTradingPair | UnknownSymbol]`
- `Client.get_crypto_currency_pairs() -> list[CryptoCurrencyPair]`
- `Client.get_crypto_historicals(symbol: str, *, interval: Literal['minute', '15second', '5minute', '10minute', 'hour', 'day', 'week'] = 'hour', span: Literal['hour', 'day', 'week', 'month', '3month', 'year', '5year'] = 'week', bounds: Literal['24_7', 'extended', 'regular', 'trading'] = '24_7') -> list[CryptoHistoricalBar]`
- `Client.get_crypto_id(symbol: str) -> str`
- `Client.get_crypto_info(symbol: str) -> CryptoCurrencyPair`
- `Client.get_crypto_info_by_id(crypto_id: str) -> CryptoCurrencyPair`
- `Client.get_crypto_order_info(order_id: str) -> CryptoOrder`
- `Client.get_crypto_positions() -> list[CryptoPosition]`
- `Client.get_crypto_quote(symbol: str) -> CryptoQuote`
- `Client.get_crypto_quote_by_id(crypto_id: str) -> CryptoQuote`
- `Client.get_day_trades(*, account_number: str | None = None) -> DayTradeHistory`
- `Client.get_dividends(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[Dividend]`
- `Client.get_dividends_by_instrument(instrument: str, dividend_data: collections.abc.Iterable[Dividend]) -> DividendSummary | None`
- `Client.get_documents(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[Document]`
- `Client.get_earnings(symbol: str) -> list[Earnings]`
- `Client.get_event_contract_quote_by_id(contract_id: str) -> EventContractQuote`
- `Client.get_event_contract_quotes_by_id(contract_ids: str | collections.abc.Iterable[str]) -> list[EventContractQuote | UnknownContract]`
- `Client.get_events(symbol: str, *, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionEvent]`
- `Client.get_fundamentals(input_symbols: str | collections.abc.Iterable[str]) -> list[Fundamentals | UnknownSymbol]`
- `Client.get_futures_contract(symbol: str) -> FuturesContract`
- `Client.get_futures_contract_by_id(contract_id: str) -> FuturesContract`
- `Client.get_futures_contracts(*, contract_ids: str | collections.abc.Iterable[str] | None = None, product_ids: str | collections.abc.Iterable[str] | None = None) -> list[FuturesContract]`
- `Client.get_futures_pnl() -> FuturesPnl | None`
- `Client.get_futures_quote(symbol: str) -> FuturesQuote`
- `Client.get_futures_quote_by_id(contract_id: str) -> FuturesQuote`
- `Client.get_futures_quotes_by_id(contract_ids: str | collections.abc.Iterable[str]) -> list[FuturesQuote | UnknownContract]`
- `Client.get_historical_portfolio(*, span: Literal['day', 'week', 'month', '3month', 'ytd', 'year', 'all'] = 'week', account_number: str | None = None) -> PortfolioHistoricalSeries`
- `Client.get_instrument_by_url(url: str) -> StockInstrument`
- `Client.get_instruments_by_symbols(input_symbols: str | collections.abc.Iterable[str]) -> list[StockInstrument | UnknownSymbol]`
- `Client.get_interest_payments() -> list[InterestPayment]`
- `Client.get_latest_price(input_symbols: str | collections.abc.Iterable[str], *, price_type: Literal['ask_price', 'bid_price'] | None = None, include_extended_hours: bool = True) -> list[decimal.Decimal | UnknownSymbol | NoPrice]`
- `Client.get_linked_bank_accounts() -> list[BankAccount]`
- `Client.get_login_state() -> LoginState`
- `Client.get_margin_calls(*, symbol: str | None = None) -> list[MarginCall]`
- `Client.get_margin_interest() -> list[MarginInterestCharge]`
- `Client.get_market_hours(market: str, date: str | datetime.date) -> MarketHours`
- `Client.get_market_next_open_hours(market: str) -> MarketHours`
- `Client.get_market_next_open_hours_after_date(market: str, date: str | datetime.date) -> MarketHours`
- `Client.get_market_today_hours(market: str) -> MarketHours`
- `Client.get_markets() -> list[Market]`
- `Client.get_name_by_symbol(symbol: str) -> str`
- `Client.get_name_by_url(url: str) -> str`
- `Client.get_news(symbol: str) -> list[NewsArticle]`
- `Client.get_notification_devices() -> list[NotificationDevice]`
- `Client.get_open_crypto_positions() -> list[CryptoPosition]`
- `Client.get_open_option_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionPosition]`
- `Client.get_open_stock_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[StockPosition]`
- `Client.get_option_historicals(symbol: str, expiration_date: str | datetime.date, strike_price: decimal.Decimal | str | int, option_type: Literal['call', 'put'], *, interval: Literal['5minute', '10minute', 'hour', 'day', 'week'] = 'hour', span: Literal['day', 'week', 'year', '5year'] = 'week', bounds: Literal['extended', 'regular', 'trading'] = 'regular') -> list[OptionHistoricalBar]`
- `Client.get_option_instrument_data(symbol: str, expiration_date: str | datetime.date, strike_price: decimal.Decimal | str | int, option_type: Literal['call', 'put']) -> OptionInstrument`
- `Client.get_option_instrument_data_by_id(option_id: str) -> OptionInstrument`
- `Client.get_option_market_data(input_symbols: str | collections.abc.Iterable[str], expiration_date: str | datetime.date, strike_price: decimal.Decimal | str | int, option_type: Literal['call', 'put']) -> list[OptionQuote | UnknownSymbol]`
- `Client.get_option_market_data_by_id(option_id: str) -> OptionQuote`
- `Client.get_option_order_info(order_id: str) -> OptionOrder`
- `Client.get_option_watchlist_by_name(name: str) -> list[OptionWatchlistItem]`
- `Client.get_pricebook_by_id(stock_id: str) -> Pricebook`
- `Client.get_pricebook_by_symbol(symbol: str) -> Pricebook`
- `Client.get_quotes(input_symbols: str | collections.abc.Iterable[str]) -> list[StockQuote | UnknownSymbol]`
- `Client.get_ratings(symbol: str) -> RatingOverview`
- `Client.get_referrals() -> list[Referral]`
- `Client.get_selected_tax_lots(order_id: str, *, account_number: str | None = None) -> list[SelectedTaxLot]`
- `Client.get_splits(symbol: str) -> list[Split]`
- `Client.get_stock_historicals(input_symbols: str | collections.abc.Iterable[str], *, interval: Literal['5minute', '10minute', 'hour', 'day', 'week'] = 'hour', span: Literal['day', 'week', 'month', '3month', 'year', '5year'] = 'week', bounds: Literal['regular', 'extended', 'trading'] = 'regular') -> list[StockHistoricalSeries | UnknownSymbol]`
- `Client.get_stock_loan_payments() -> list[StockLoanPayment]`
- `Client.get_stock_order_info(order_id: str) -> StockOrder`
- `Client.get_stock_quote_by_id(stock_id: str) -> StockQuote`
- `Client.get_stock_quote_by_symbol(symbol: str) -> StockQuote`
- `Client.get_subscription_fees() -> list[SubscriptionFee]`
- `Client.get_symbol_by_url(url: str) -> str`
- `Client.get_tax_lots(symbol: str, *, account_number: str | collections.abc.Sequence[str] | None = None) -> list[TaxLot]`
- `Client.get_top_movers_sp500(direction: Literal['up', 'down']) -> list[Mover]`
- `Client.get_total_dividends(*, account_number: str | collections.abc.Sequence[str] | None = None) -> decimal.Decimal`
- `Client.get_unified_transfers() -> list[UnifiedTransfer]`
- `Client.get_watchlist_by_name(name: str) -> list[WatchlistItem]`
- `Client.load_account_profile(*, account_number: str | None = None) -> Account`
- `Client.load_basic_profile() -> BasicProfile`
- `Client.load_crypto_api_keys(*, path: str | os.PathLike[str] | None = None) -> None`
- `Client.load_crypto_profile() -> CryptoAccount | None`
- `Client.load_event_contract_profile() -> EventContractAccount | None`
- `Client.load_futures_profile() -> FuturesAccount | None`
- `Client.load_investment_profile() -> InvestmentProfile`
- `Client.load_portfolio_profile(*, account_number: str | None = None) -> Portfolio`
- `Client.load_security_profile() -> SecurityProfile`
- `Client.load_unified_account(*, account_number: str | None = None) -> UnifiedAccount`
- `Client.load_user_profile() -> UserProfile`
- `Client.login(username: str | None = None, password: str | None = None, *, gr_token: str | None = None, force_sms: bool = False) -> None`
- `Client.login_with_tokens(*, access_token: str | None = None, refresh_token: str | None = None, device_token: str | None = None, token_type: str = 'Bearer') -> None`
- `Client.logout() -> None`
- `Client.order(symbol: str, quantity: decimal.Decimal | str | int, side: str, *, limit_price: decimal.Decimal | str | int | None = None, stop_price: decimal.Decimal | str | int | None = None, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_buy_crypto_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `Client.order_buy_crypto_by_quantity(symbol: str, quantity: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `Client.order_buy_crypto_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `Client.order_buy_crypto_limit_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `Client.order_buy_fractional_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_buy_fractional_by_quantity(symbol: str, quantity: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_buy_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_buy_market(symbol: str, quantity: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_buy_option_limit(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, price: decimal.Decimal | str | int, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_buy_option_limit_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_buy_option_market(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_buy_option_market_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_buy_option_stop_limit(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_buy_option_stop_limit_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_buy_stop_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_buy_stop_loss(symbol: str, quantity: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_buy_trailing_stop(symbol: str, quantity: decimal.Decimal | str | int, trail_amount: decimal.Decimal | str | int, *, trail_type: str, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_crypto(symbol: str, quantity_or_price: decimal.Decimal | str | int, side: str, *, amount_in: str = 'quantity', limit_price: decimal.Decimal | str | int | None = None, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `Client.order_crypto_api_limit(symbol: str, quantity_or_price: decimal.Decimal | str | int, side: str, limit_price: decimal.Decimal | str | int, *, amount_in: str = 'quantity', client_order_id: str | None = None) -> CryptoApiOrder`
- `Client.order_crypto_api_market(symbol: str, quantity: decimal.Decimal | str | int, side: str, *, client_order_id: str | None = None) -> CryptoApiOrder`
- `Client.order_crypto_api_stop_limit(symbol: str, quantity_or_price: decimal.Decimal | str | int, side: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, amount_in: str = 'quantity', time_in_force: str = 'gtc', client_order_id: str | None = None) -> CryptoApiOrder`
- `Client.order_crypto_api_stop_loss(symbol: str, quantity_or_price: decimal.Decimal | str | int, side: str, stop_price: decimal.Decimal | str | int, *, amount_in: str = 'quantity', time_in_force: str = 'gtc', client_order_id: str | None = None) -> CryptoApiOrder`
- `Client.order_option_credit_spread(symbol: str, quantity: decimal.Decimal | str | int, price: decimal.Decimal | str | int, *, spread: collections.abc.Iterable[collections.abc.Mapping[str, object]], account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_option_debit_spread(symbol: str, quantity: decimal.Decimal | str | int, price: decimal.Decimal | str | int, *, spread: collections.abc.Iterable[collections.abc.Mapping[str, object]], account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_option_spread(symbol: str, quantity: decimal.Decimal | str | int, direction: str, price: decimal.Decimal | str | int, *, spread: collections.abc.Iterable[collections.abc.Mapping[str, object]], account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_sell_crypto_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `Client.order_sell_crypto_by_quantity(symbol: str, quantity: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `Client.order_sell_crypto_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `Client.order_sell_crypto_limit_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `Client.order_sell_fractional_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_sell_fractional_by_quantity(symbol: str, quantity: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_sell_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_sell_market(symbol: str, quantity: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_sell_option_limit(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, price: decimal.Decimal | str | int, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_sell_option_limit_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_sell_option_market(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_sell_option_market_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_sell_option_stop_limit(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_sell_option_stop_limit_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `Client.order_sell_stop_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_sell_stop_loss(symbol: str, quantity: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_sell_tax_lot(symbol: str, lots: collections.abc.Sequence[TaxLotToSell], *, limit_price: decimal.Decimal | str | int | None = None, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_sell_trailing_stop(symbol: str, quantity: decimal.Decimal | str | int, trail_amount: decimal.Decimal | str | int, *, trail_type: str, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.order_trailing_stop(symbol: str, quantity: decimal.Decimal | str | int, side: str, trail_amount: decimal.Decimal | str | int, *, trail_type: str, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `Client.post_crypto_api_raw(path: str, *, json: collections.abc.Mapping[str, object] | collections.abc.Sequence[object] | str | int | float | bool | None = None) -> collections.abc.Mapping[str, object] | collections.abc.Sequence[object] | str | int | float | bool | None`
- `Client.post_symbols_to_watchlist(input_symbols: str | collections.abc.Iterable[str], *, name: str) -> list[WatchlistEdit | None]`
- `Client.refresh_token() -> None`
- `Client.rename_watchlist(name: str, new_name: str) -> Watchlist | None`
- `Client.save_crypto_api_keys(*, path: str | os.PathLike[str] | None = None) -> None`
- `Client.set_crypto_api_keys(api_key: str, private_key: str) -> None`
- `Client.sign_crypto_api_request(method: str, path: str, *, body: bytes | str = b'') -> dict[str, str]`
- `Client.stream_quotes(input_symbols: str | collections.abc.Iterable[str]) -> QuoteStream`
- `Client.transfer_funds_between_accounts(amount: decimal.Decimal | str | int, *, from_account_number: str, to_account_number: str) -> InternalTransfer`
- `Client.unlink_bank_account(bank_id: str) -> BankAccount | None`
- `Client.withdraw_funds_to_bank_account(ach_relationship: str, amount: decimal.Decimal | str | int, *, account_number: str | None = None, ref_id: str | None = None) -> BankTransfer`

## AsyncClient

Each public method of `AsyncClient`, its constructor included. Each one is a coroutine but `__init__`.

- `AsyncClient.__init__(*, http_client: httpx2.AsyncClient | None = None, timeout: float = <default>, max_retries: int = 3, session_dir: str | os.PathLike[str] | None = None, session_name: str = '', store_session: bool = True, expires_in: int = 86400, scope: str = 'internal', keep_alive_age: float | None = 86400) -> None`
- `async AsyncClient.build_account_summary(*, account_number: str | None = None) -> AccountSummary`
- `async AsyncClient.build_all_holdings(*, with_dividends: bool = False) -> list[StockHolding]`
- `async AsyncClient.build_holdings(*, account_number: str | None = None, with_dividends: bool = False) -> dict[str, StockHolding]`
- `async AsyncClient.cancel_all_crypto_api_orders() -> list[CryptoApiOrder]`
- `async AsyncClient.cancel_all_crypto_orders() -> list[CryptoOrder]`
- `async AsyncClient.cancel_all_option_orders(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionOrder]`
- `async AsyncClient.cancel_all_stock_orders(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[StockOrder]`
- `async AsyncClient.cancel_crypto_api_order(order_id: str) -> CryptoApiOrder | None`
- `async AsyncClient.cancel_crypto_order(order_id: str) -> CryptoOrder | None`
- `async AsyncClient.cancel_futures_order(order_id: str) -> FuturesOrder | None`
- `async AsyncClient.cancel_option_order(order_id: str) -> OptionOrder | None`
- `async AsyncClient.cancel_stock_order(order_id: str) -> StockOrder | None`
- `async AsyncClient.close() -> None`
- `async AsyncClient.create_watchlist(name: str) -> Watchlist`
- `async AsyncClient.delete_symbols_from_watchlist(input_symbols: str | collections.abc.Iterable[str], *, name: str) -> list[WatchlistEdit | None]`
- `async AsyncClient.delete_watchlist(name: str) -> Watchlist | None`
- `async AsyncClient.deposit_funds_to_robinhood_account(ach_relationship: str, amount: decimal.Decimal | str | int, *, account_number: str | None = None, ref_id: str | None = None) -> BankTransfer`
- `async AsyncClient.download_all_documents(*, doctype: str | None = None, dir_path: str | os.PathLike[str] | None = None, account_number: str | collections.abc.Sequence[str] | None = None) -> list[pathlib.Path]`
- `async AsyncClient.download_document(url: str, *, file_name: str | None = None, dir_path: str | os.PathLike[str] | None = None) -> pathlib.Path`
- `async AsyncClient.export_completed_crypto_orders(dir_path: str | os.PathLike[str], *, file_name: str | os.PathLike[str] | None = None) -> pathlib.Path`
- `async AsyncClient.export_completed_option_orders(dir_path: str | os.PathLike[str], *, file_name: str | os.PathLike[str] | None = None, account_number: str | collections.abc.Sequence[str] | None = None) -> pathlib.Path`
- `async AsyncClient.export_completed_stock_orders(dir_path: str | os.PathLike[str], *, file_name: str | os.PathLike[str] | None = None, account_number: str | collections.abc.Sequence[str] | None = None) -> pathlib.Path`
- `async AsyncClient.find_instrument_data(query: str) -> list[StockInstrument]`
- `async AsyncClient.find_options_by_expiration(input_symbols: str | collections.abc.Iterable[str], expiration_date: str | datetime.date, *, option_type: Literal['call', 'put'] | None = None) -> list[QuotedOption | UnknownSymbol | NoTradableChain]`
- `async AsyncClient.find_options_by_expiration_and_strike(input_symbols: str | collections.abc.Iterable[str], expiration_date: str | datetime.date, strike_price: decimal.Decimal | str | int, *, option_type: Literal['call', 'put'] | None = None) -> list[QuotedOption | UnknownSymbol | NoTradableChain]`
- `async AsyncClient.find_options_by_specific_profitability(input_symbols: str | collections.abc.Iterable[str], **options: Unpack[ProfitabilityKeywords]) -> list[QuotedOption | UnknownSymbol | NoTradableChain]`
- `async AsyncClient.find_options_by_strike(input_symbols: str | collections.abc.Iterable[str], strike_price: decimal.Decimal | str | int, *, option_type: Literal['call', 'put'] | None = None) -> list[QuotedOption | UnknownSymbol | NoTradableChain]`
- `async AsyncClient.find_stock_orders(*, account_number: str | collections.abc.Sequence[str] | None = None, **filters: Unpack[StockOrderFilters]) -> list[StockOrder]`
- `async AsyncClient.find_tradable_options(symbol: str, *, expiration_date: str | datetime.date | None = None, strike_price: decimal.Decimal | str | int | None = None, option_type: Literal['call', 'put'] | None = None) -> list[OptionInstrument]`
- `async AsyncClient.get_aggregate_open_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionAggregatePosition]`
- `async AsyncClient.get_aggregate_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionAggregatePosition]`
- `async AsyncClient.get_all_accounts() -> list[Account]`
- `async AsyncClient.get_all_crypto_api_orders(*, created_at_start: str | datetime.date | None = None, created_at_end: str | datetime.date | None = None, updated_at_start: str | datetime.date | None = None, updated_at_end: str | datetime.date | None = None, symbol: str | None = None, side: Literal['buy', 'sell'] | None = None, order_type: Literal['limit', 'market', 'stop_limit', 'stop_loss'] | None = None, state: Literal['open', 'canceled', 'partially_filled', 'filled', 'failed'] | None = None) -> list[CryptoApiOrder]`
- `async AsyncClient.get_all_crypto_orders() -> list[CryptoOrder]`
- `async AsyncClient.get_all_event_contract_orders() -> list[EventContractOrder]`
- `async AsyncClient.get_all_event_contract_positions() -> list[EventContractPosition]`
- `async AsyncClient.get_all_futures_orders() -> list[FuturesOrder]`
- `async AsyncClient.get_all_futures_positions() -> list[FuturesPosition]`
- `async AsyncClient.get_all_open_crypto_api_orders() -> list[CryptoApiOrder]`
- `async AsyncClient.get_all_open_crypto_orders() -> list[CryptoOrder]`
- `async AsyncClient.get_all_open_option_orders(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionOrder]`
- `async AsyncClient.get_all_open_stock_orders(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[StockOrder]`
- `async AsyncClient.get_all_option_orders(*, account_number: str | collections.abc.Sequence[str] | None = None, start_date: str | datetime.date | None = None) -> list[OptionOrder]`
- `async AsyncClient.get_all_option_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionPosition]`
- `async AsyncClient.get_all_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[StockPosition]`
- `async AsyncClient.get_all_stock_orders(*, account_number: str | collections.abc.Sequence[str] | None = None, start_date: str | datetime.date | None = None) -> list[StockOrder]`
- `async AsyncClient.get_all_watchlists() -> list[Watchlist]`
- `async AsyncClient.get_bank_account_info(bank_id: str) -> BankAccount`
- `async AsyncClient.get_bank_transfers(*, direction: Literal['received'] | None = None) -> list[BankTransfer]`
- `async AsyncClient.get_card_transactions() -> list[CardTransaction]`
- `async AsyncClient.get_chains(symbol: str) -> OptionChain`
- `async AsyncClient.get_closed_tax_lots(order_id: str, *, account_number: str | None = None) -> list[ClosedTaxLot]`
- `async AsyncClient.get_crypto_api_account() -> CryptoApiAccount`
- `async AsyncClient.get_crypto_api_best_bid_ask(input_symbols: str | collections.abc.Iterable[str]) -> list[CryptoApiBidAsk | UnknownSymbol]`
- `async AsyncClient.get_crypto_api_estimated_price(symbol: str, quantity: decimal.Decimal | str | int, side: Literal['bid', 'ask']) -> CryptoApiEstimatedPrice`
- `async AsyncClient.get_crypto_api_holdings() -> list[CryptoApiHolding]`
- `async AsyncClient.get_crypto_api_order_info(order_id: str) -> CryptoApiOrder`
- `async AsyncClient.get_crypto_api_raw(path: str) -> collections.abc.Mapping[str, object] | collections.abc.Sequence[object] | str | int | float | bool | None`
- `async AsyncClient.get_crypto_api_trading_pairs() -> list[CryptoApiTradingPair]`
- `async AsyncClient.get_crypto_api_trading_pairs_by_symbols(input_symbols: str | collections.abc.Iterable[str]) -> list[CryptoApiTradingPair | UnknownSymbol]`
- `async AsyncClient.get_crypto_currency_pairs() -> list[CryptoCurrencyPair]`
- `async AsyncClient.get_crypto_historicals(symbol: str, *, interval: Literal['minute', '15second', '5minute', '10minute', 'hour', 'day', 'week'] = 'hour', span: Literal['hour', 'day', 'week', 'month', '3month', 'year', '5year'] = 'week', bounds: Literal['24_7', 'extended', 'regular', 'trading'] = '24_7') -> list[CryptoHistoricalBar]`
- `async AsyncClient.get_crypto_id(symbol: str) -> str`
- `async AsyncClient.get_crypto_info(symbol: str) -> CryptoCurrencyPair`
- `async AsyncClient.get_crypto_info_by_id(crypto_id: str) -> CryptoCurrencyPair`
- `async AsyncClient.get_crypto_order_info(order_id: str) -> CryptoOrder`
- `async AsyncClient.get_crypto_positions() -> list[CryptoPosition]`
- `async AsyncClient.get_crypto_quote(symbol: str) -> CryptoQuote`
- `async AsyncClient.get_crypto_quote_by_id(crypto_id: str) -> CryptoQuote`
- `async AsyncClient.get_day_trades(*, account_number: str | None = None) -> DayTradeHistory`
- `async AsyncClient.get_dividends(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[Dividend]`
- `async AsyncClient.get_dividends_by_instrument(instrument: str, dividend_data: collections.abc.Iterable[Dividend]) -> DividendSummary | None`
- `async AsyncClient.get_documents(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[Document]`
- `async AsyncClient.get_earnings(symbol: str) -> list[Earnings]`
- `async AsyncClient.get_event_contract_quote_by_id(contract_id: str) -> EventContractQuote`
- `async AsyncClient.get_event_contract_quotes_by_id(contract_ids: str | collections.abc.Iterable[str]) -> list[EventContractQuote | UnknownContract]`
- `async AsyncClient.get_events(symbol: str, *, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionEvent]`
- `async AsyncClient.get_fundamentals(input_symbols: str | collections.abc.Iterable[str]) -> list[Fundamentals | UnknownSymbol]`
- `async AsyncClient.get_futures_contract(symbol: str) -> FuturesContract`
- `async AsyncClient.get_futures_contract_by_id(contract_id: str) -> FuturesContract`
- `async AsyncClient.get_futures_contracts(*, contract_ids: str | collections.abc.Iterable[str] | None = None, product_ids: str | collections.abc.Iterable[str] | None = None) -> list[FuturesContract]`
- `async AsyncClient.get_futures_pnl() -> FuturesPnl | None`
- `async AsyncClient.get_futures_quote(symbol: str) -> FuturesQuote`
- `async AsyncClient.get_futures_quote_by_id(contract_id: str) -> FuturesQuote`
- `async AsyncClient.get_futures_quotes_by_id(contract_ids: str | collections.abc.Iterable[str]) -> list[FuturesQuote | UnknownContract]`
- `async AsyncClient.get_historical_portfolio(*, span: Literal['day', 'week', 'month', '3month', 'ytd', 'year', 'all'] = 'week', account_number: str | None = None) -> PortfolioHistoricalSeries`
- `async AsyncClient.get_instrument_by_url(url: str) -> StockInstrument`
- `async AsyncClient.get_instruments_by_symbols(input_symbols: str | collections.abc.Iterable[str]) -> list[StockInstrument | UnknownSymbol]`
- `async AsyncClient.get_interest_payments() -> list[InterestPayment]`
- `async AsyncClient.get_latest_price(input_symbols: str | collections.abc.Iterable[str], *, price_type: Literal['ask_price', 'bid_price'] | None = None, include_extended_hours: bool = True) -> list[decimal.Decimal | UnknownSymbol | NoPrice]`
- `async AsyncClient.get_linked_bank_accounts() -> list[BankAccount]`
- `async AsyncClient.get_login_state() -> LoginState`
- `async AsyncClient.get_margin_calls(*, symbol: str | None = None) -> list[MarginCall]`
- `async AsyncClient.get_margin_interest() -> list[MarginInterestCharge]`
- `async AsyncClient.get_market_hours(market: str, date: str | datetime.date) -> MarketHours`
- `async AsyncClient.get_market_next_open_hours(market: str) -> MarketHours`
- `async AsyncClient.get_market_next_open_hours_after_date(market: str, date: str | datetime.date) -> MarketHours`
- `async AsyncClient.get_market_today_hours(market: str) -> MarketHours`
- `async AsyncClient.get_markets() -> list[Market]`
- `async AsyncClient.get_name_by_symbol(symbol: str) -> str`
- `async AsyncClient.get_name_by_url(url: str) -> str`
- `async AsyncClient.get_news(symbol: str) -> list[NewsArticle]`
- `async AsyncClient.get_notification_devices() -> list[NotificationDevice]`
- `async AsyncClient.get_open_crypto_positions() -> list[CryptoPosition]`
- `async AsyncClient.get_open_option_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[OptionPosition]`
- `async AsyncClient.get_open_stock_positions(*, account_number: str | collections.abc.Sequence[str] | None = None) -> list[StockPosition]`
- `async AsyncClient.get_option_historicals(symbol: str, expiration_date: str | datetime.date, strike_price: decimal.Decimal | str | int, option_type: Literal['call', 'put'], *, interval: Literal['5minute', '10minute', 'hour', 'day', 'week'] = 'hour', span: Literal['day', 'week', 'year', '5year'] = 'week', bounds: Literal['extended', 'regular', 'trading'] = 'regular') -> list[OptionHistoricalBar]`
- `async AsyncClient.get_option_instrument_data(symbol: str, expiration_date: str | datetime.date, strike_price: decimal.Decimal | str | int, option_type: Literal['call', 'put']) -> OptionInstrument`
- `async AsyncClient.get_option_instrument_data_by_id(option_id: str) -> OptionInstrument`
- `async AsyncClient.get_option_market_data(input_symbols: str | collections.abc.Iterable[str], expiration_date: str | datetime.date, strike_price: decimal.Decimal | str | int, option_type: Literal['call', 'put']) -> list[OptionQuote | UnknownSymbol]`
- `async AsyncClient.get_option_market_data_by_id(option_id: str) -> OptionQuote`
- `async AsyncClient.get_option_order_info(order_id: str) -> OptionOrder`
- `async AsyncClient.get_option_watchlist_by_name(name: str) -> list[OptionWatchlistItem]`
- `async AsyncClient.get_pricebook_by_id(stock_id: str) -> Pricebook`
- `async AsyncClient.get_pricebook_by_symbol(symbol: str) -> Pricebook`
- `async AsyncClient.get_quotes(input_symbols: str | collections.abc.Iterable[str]) -> list[StockQuote | UnknownSymbol]`
- `async AsyncClient.get_ratings(symbol: str) -> RatingOverview`
- `async AsyncClient.get_referrals() -> list[Referral]`
- `async AsyncClient.get_selected_tax_lots(order_id: str, *, account_number: str | None = None) -> list[SelectedTaxLot]`
- `async AsyncClient.get_splits(symbol: str) -> list[Split]`
- `async AsyncClient.get_stock_historicals(input_symbols: str | collections.abc.Iterable[str], *, interval: Literal['5minute', '10minute', 'hour', 'day', 'week'] = 'hour', span: Literal['day', 'week', 'month', '3month', 'year', '5year'] = 'week', bounds: Literal['regular', 'extended', 'trading'] = 'regular') -> list[StockHistoricalSeries | UnknownSymbol]`
- `async AsyncClient.get_stock_loan_payments() -> list[StockLoanPayment]`
- `async AsyncClient.get_stock_order_info(order_id: str) -> StockOrder`
- `async AsyncClient.get_stock_quote_by_id(stock_id: str) -> StockQuote`
- `async AsyncClient.get_stock_quote_by_symbol(symbol: str) -> StockQuote`
- `async AsyncClient.get_subscription_fees() -> list[SubscriptionFee]`
- `async AsyncClient.get_symbol_by_url(url: str) -> str`
- `async AsyncClient.get_tax_lots(symbol: str, *, account_number: str | collections.abc.Sequence[str] | None = None) -> list[TaxLot]`
- `async AsyncClient.get_top_movers_sp500(direction: Literal['up', 'down']) -> list[Mover]`
- `async AsyncClient.get_total_dividends(*, account_number: str | collections.abc.Sequence[str] | None = None) -> decimal.Decimal`
- `async AsyncClient.get_unified_transfers() -> list[UnifiedTransfer]`
- `async AsyncClient.get_watchlist_by_name(name: str) -> list[WatchlistItem]`
- `async AsyncClient.load_account_profile(*, account_number: str | None = None) -> Account`
- `async AsyncClient.load_basic_profile() -> BasicProfile`
- `async AsyncClient.load_crypto_api_keys(*, path: str | os.PathLike[str] | None = None) -> None`
- `async AsyncClient.load_crypto_profile() -> CryptoAccount | None`
- `async AsyncClient.load_event_contract_profile() -> EventContractAccount | None`
- `async AsyncClient.load_futures_profile() -> FuturesAccount | None`
- `async AsyncClient.load_investment_profile() -> InvestmentProfile`
- `async AsyncClient.load_portfolio_profile(*, account_number: str | None = None) -> Portfolio`
- `async AsyncClient.load_security_profile() -> SecurityProfile`
- `async AsyncClient.load_unified_account(*, account_number: str | None = None) -> UnifiedAccount`
- `async AsyncClient.load_user_profile() -> UserProfile`
- `async AsyncClient.login(username: str | None = None, password: str | None = None, *, gr_token: str | None = None, force_sms: bool = False) -> None`
- `async AsyncClient.login_with_tokens(*, access_token: str | None = None, refresh_token: str | None = None, device_token: str | None = None, token_type: str = 'Bearer') -> None`
- `async AsyncClient.logout() -> None`
- `async AsyncClient.order(symbol: str, quantity: decimal.Decimal | str | int, side: str, *, limit_price: decimal.Decimal | str | int | None = None, stop_price: decimal.Decimal | str | int | None = None, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_buy_crypto_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `async AsyncClient.order_buy_crypto_by_quantity(symbol: str, quantity: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `async AsyncClient.order_buy_crypto_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `async AsyncClient.order_buy_crypto_limit_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `async AsyncClient.order_buy_fractional_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_buy_fractional_by_quantity(symbol: str, quantity: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_buy_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_buy_market(symbol: str, quantity: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_buy_option_limit(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, price: decimal.Decimal | str | int, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_buy_option_limit_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_buy_option_market(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_buy_option_market_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_buy_option_stop_limit(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_buy_option_stop_limit_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_buy_stop_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_buy_stop_loss(symbol: str, quantity: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_buy_trailing_stop(symbol: str, quantity: decimal.Decimal | str | int, trail_amount: decimal.Decimal | str | int, *, trail_type: str, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_crypto(symbol: str, quantity_or_price: decimal.Decimal | str | int, side: str, *, amount_in: str = 'quantity', limit_price: decimal.Decimal | str | int | None = None, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `async AsyncClient.order_crypto_api_limit(symbol: str, quantity_or_price: decimal.Decimal | str | int, side: str, limit_price: decimal.Decimal | str | int, *, amount_in: str = 'quantity', client_order_id: str | None = None) -> CryptoApiOrder`
- `async AsyncClient.order_crypto_api_market(symbol: str, quantity: decimal.Decimal | str | int, side: str, *, client_order_id: str | None = None) -> CryptoApiOrder`
- `async AsyncClient.order_crypto_api_stop_limit(symbol: str, quantity_or_price: decimal.Decimal | str | int, side: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, amount_in: str = 'quantity', time_in_force: str = 'gtc', client_order_id: str | None = None) -> CryptoApiOrder`
- `async AsyncClient.order_crypto_api_stop_loss(symbol: str, quantity_or_price: decimal.Decimal | str | int, side: str, stop_price: decimal.Decimal | str | int, *, amount_in: str = 'quantity', time_in_force: str = 'gtc', client_order_id: str | None = None) -> CryptoApiOrder`
- `async AsyncClient.order_option_credit_spread(symbol: str, quantity: decimal.Decimal | str | int, price: decimal.Decimal | str | int, *, spread: collections.abc.Iterable[collections.abc.Mapping[str, object]], account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_option_debit_spread(symbol: str, quantity: decimal.Decimal | str | int, price: decimal.Decimal | str | int, *, spread: collections.abc.Iterable[collections.abc.Mapping[str, object]], account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_option_spread(symbol: str, quantity: decimal.Decimal | str | int, direction: str, price: decimal.Decimal | str | int, *, spread: collections.abc.Iterable[collections.abc.Mapping[str, object]], account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_sell_crypto_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `async AsyncClient.order_sell_crypto_by_quantity(symbol: str, quantity: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `async AsyncClient.order_sell_crypto_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `async AsyncClient.order_sell_crypto_limit_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, time_in_force: str = 'gtc', ref_id: str | None = None) -> CryptoOrder`
- `async AsyncClient.order_sell_fractional_by_price(symbol: str, amount_in_dollars: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_sell_fractional_by_quantity(symbol: str, quantity: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_sell_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_sell_market(symbol: str, quantity: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_sell_option_limit(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, price: decimal.Decimal | str | int, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_sell_option_limit_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_sell_option_market(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_sell_option_market_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_sell_option_stop_limit(symbol: str, quantity: decimal.Decimal | str | int, position_effect: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, expiration_date: str | datetime.date, strike: decimal.Decimal | str | int, option_type: str, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_sell_option_stop_limit_by_id(option_id: str, quantity: decimal.Decimal | str | int, position_effect: str, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', ref_id: str | None = None) -> OptionOrder`
- `async AsyncClient.order_sell_stop_limit(symbol: str, quantity: decimal.Decimal | str | int, limit_price: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_sell_stop_loss(symbol: str, quantity: decimal.Decimal | str | int, stop_price: decimal.Decimal | str | int, *, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_sell_tax_lot(symbol: str, lots: collections.abc.Sequence[TaxLotToSell], *, limit_price: decimal.Decimal | str | int | None = None, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_sell_trailing_stop(symbol: str, quantity: decimal.Decimal | str | int, trail_amount: decimal.Decimal | str | int, *, trail_type: str, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.order_trailing_stop(symbol: str, quantity: decimal.Decimal | str | int, side: str, trail_amount: decimal.Decimal | str | int, *, trail_type: str, account_number: str | None = None, time_in_force: str = 'gfd', market_hours: str = 'regular_hours', ref_id: str | None = None) -> StockOrder`
- `async AsyncClient.post_crypto_api_raw(path: str, *, json: collections.abc.Mapping[str, object] | collections.abc.Sequence[object] | str | int | float | bool | None = None) -> collections.abc.Mapping[str, object] | collections.abc.Sequence[object] | str | int | float | bool | None`
- `async AsyncClient.post_symbols_to_watchlist(input_symbols: str | collections.abc.Iterable[str], *, name: str) -> list[WatchlistEdit | None]`
- `async AsyncClient.refresh_token() -> None`
- `async AsyncClient.rename_watchlist(name: str, new_name: str) -> Watchlist | None`
- `async AsyncClient.save_crypto_api_keys(*, path: str | os.PathLike[str] | None = None) -> None`
- `async AsyncClient.set_crypto_api_keys(api_key: str, private_key: str) -> None`
- `async AsyncClient.sign_crypto_api_request(method: str, path: str, *, body: bytes | str = b'') -> dict[str, str]`
- `async AsyncClient.stream_quotes(input_symbols: str | collections.abc.Iterable[str]) -> AsyncQuoteStream`
- `async AsyncClient.transfer_funds_between_accounts(amount: decimal.Decimal | str | int, *, from_account_number: str, to_account_number: str) -> InternalTransfer`
- `async AsyncClient.unlink_bank_account(bank_id: str) -> BankAccount | None`
- `async AsyncClient.withdraw_funds_to_bank_account(ach_relationship: str, amount: decimal.Decimal | str | int, *, account_number: str | None = None, ref_id: str | None = None) -> BankTransfer`

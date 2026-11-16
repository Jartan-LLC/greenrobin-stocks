# API reference

Each function is documented in the module that defines it. `greenrobin_stocks` re-exports
the public ones, so `greenrobin_stocks.<name>` works for each name in
`greenrobin_stocks.__all__`.

## Login and logout

```{eval-rst}
.. automodule:: greenrobin_stocks.authentication
   :members:
   :exclude-members: login_url, challenge_url
```

## Account and profiles

```{eval-rst}
.. automodule:: greenrobin_stocks.account
   :members:
   :exclude-members: portfolis_historicals_url, phoenix_url, daytrades_url, dividends_url, margin_url

.. automodule:: greenrobin_stocks.profiles
   :members:
   :exclude-members: account_profile_url, basic_profile_url, investment_profile_url, portfolio_profile_url, security_profile_url, user_profile_url

.. automodule:: greenrobin_stocks.banking
   :members:
   :exclude-members: banktransfers_url, cardtransactions_url, unifiedtransfers_url, withdrawl_url, linked_url, margininterest_url, notifications_url, referral_url, stockloan_url, interest_url, subscription_url, wiretransfers_url

.. automodule:: greenrobin_stocks.documents
   :members:
   :exclude-members: documents_url, watchlists_url
```

## Stocks, options, crypto and markets

```{eval-rst}
.. automodule:: greenrobin_stocks.stocks
   :members:
   :exclude-members: earnings_url, events_url, fundamentals_url, historicals_url, instruments_url, news_url, popularity_url, quotes_url, ratings_url, splits_url, marketdata_quotes_url, marketdata_pricebook_url

.. automodule:: greenrobin_stocks.options
   :members:
   :exclude-members: aggregate_url, chains_url, option_historicals_url, option_positions_url, marketdata_options_url

.. automodule:: greenrobin_stocks.crypto
   :members:
   :exclude-members: currency_url, order_crypto_url, crypto_account_url, crypto_currency_pairs_url, crypto_quote_url, crypto_holdings_url, crypto_historical_url, crypto_orders_url, crypto_cancel_url

.. automodule:: greenrobin_stocks.markets
   :members:
   :exclude-members: markets_url, market_hours_url, movers_sp500_url, get_100_most_popular_url, movers_top_url, market_category_url
```

## Orders

```{eval-rst}
.. automodule:: greenrobin_stocks.orders
   :members:
   :exclude-members: cancel_url, orders_url

.. automodule:: greenrobin_stocks.option_orders
   :members:
   :exclude-members: option_cancel_url
```

## Order export

```{eval-rst}
.. automodule:: greenrobin_stocks.export
   :members:
```

## Requests and session state

```{eval-rst}
.. automodule:: greenrobin_stocks.request
   :members:
   :exclude-members: positions_url, option_instruments_url, option_orders_url

.. automodule:: greenrobin_stocks.sessions
   :members:

.. automodule:: greenrobin_stocks.globals
   :members:
```

# greenrobin-stocks

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Jartan-LLC/greenrobin-stocks/badge)](https://scorecard.dev/viewer/?uri=github.com/Jartan-LLC/greenrobin-stocks)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/LICENSE)
[![Open in Dev Containers](https://img.shields.io/static/v1?label=Dev%20Containers&message=Open&color=blue)](https://vscode.dev/redirect?url=vscode://ms-vscode-remote.remote-containers/cloneInVolume?url=https://github.com/Jartan-LLC/greenrobin-stocks)

<!-- start: included in docs/index.md -->

An unofficial Python client for Robinhood's private API. Log in, read account, market and
crypto data, and place stock, option and crypto orders.

## Disclaimer

- greenrobin-stocks is not affiliated with, endorsed by or supported by Robinhood.
  "Robinhood" is a trademark of Robinhood Markets, Inc.
- It uses Robinhood's private API, which can change or break without notice. Automated use
  of that API may breach Robinhood's customer agreement.
- Robinhood may restrict accounts that trade through unofficial clients.
- Orders placed with it are real trades, made at your own risk. Nothing here is financial
  advice.

greenrobin-stocks began as a fork of [robin_stocks](https://github.com/jmfernandes/robin_stocks)
3.4.0 by Joshua M. Fernandes (MIT).

<!-- end: included in docs/index.md -->

## Overview

greenrobin-stocks covers logging in, account and market data, and stock, option and crypto
orders, through two clients with the same methods: `Client`, and `AsyncClient`, whose methods
are coroutines. It continues the code of robin_stocks 3.4.0 for the people who use it.

The project is maintained: the
[support contract](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/docs/support.md)
says which versions get fixes, and the
[security policy](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/.github/SECURITY.md)
says how to report a vulnerability privately.

Coming from robin_stocks, start with the
[migration guide](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/docs/migrating.md),
which says what to change in 3.4.0 code.

## Why switch from robin_stocks

These robin_stocks 3.4.0 behaviours could send an order other than the one meant, or none.
Each is fixed in 4.0.0, and each fix links its issue and the test that proves it:

- robin_stocks 3.4.0 sent impossible input to Robinhood, such as a zero or negative quantity,
  and sent an option order for an option it couldn't find; 4.0.0 refuses invalid prices,
  quantities, contracts and options before anything is sent
  ([issue 44](https://github.com/Jartan-LLC/greenrobin-stocks/issues/44),
  [test](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/tests/stock_orders/placement/test_refusals.py)).
- robin_stocks 3.4.0 sent a crypto order's POST again, up to three times, after a timeout or a
  failed send; 4.0.0 sends an order POST once
  ([issue 45](https://github.com/Jartan-LLC/greenrobin-stocks/issues/45),
  [test](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/tests/crypto/test_crypto_order_failures.py)).
- robin_stocks 3.4.0 sent an `extendedHours=True` stock order with `market_hours` left at
  `regular_hours`, and Robinhood rejected it; 4.0.0 takes one `market_hours` argument and sends
  the extended-hours flag that matches it
  ([issue 46](https://github.com/Jartan-LLC/greenrobin-stocks/issues/46),
  [test](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/tests/stock_orders/placement/test_sent_values.py)).
- robin_stocks 3.4.0 sent stop-loss and stop-limit buys with the market-buy price collar, as
  limit orders; 4.0.0 sends them without it
  ([issue 47](https://github.com/Jartan-LLC/greenrobin-stocks/issues/47),
  [test](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/tests/stock_orders/placement/test_kinds.py)).
- robin_stocks 3.4.0 defaulted `order_sell_market` to `gtc`, which Robinhood rejects; 4.0.0
  defaults it to good for the day
  ([issue 48](https://github.com/Jartan-LLC/greenrobin-stocks/issues/48),
  [test](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/tests/stock_orders/placement/test_kinds.py)).
- robin_stocks 3.4.0 sent crypto orders without checking the pair's price and quantity
  increments, and rounded the prices and quantities it computed; 4.0.0 refuses a limit price or
  quantity off the pair's increments and never rounds the caller's values
  ([issue 70](https://github.com/Jartan-LLC/greenrobin-stocks/issues/70),
  [test](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/tests/crypto/test_crypto_order_increments.py)).
- robin_stocks 3.4.0 rounded a stock price below $1 to four or six decimal places instead of
  checking it; 4.0.0 checks it against the increments Robinhood accepts and refuses a price off
  them, never rounding it
  ([issue 80](https://github.com/Jartan-LLC/greenrobin-stocks/issues/80),
  [test](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/tests/stock_orders/placement/test_checks.py)).

What else backs the library:

- The [support contract](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/docs/support.md)
  states which versions get bug and security fixes and how a public name is deprecated.
- The [security policy](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/.github/SECURITY.md)
  takes reports privately and gives a first response within 7 days.
- The unit suite runs offline against mocked responses, and `make test` fails below its
  coverage floor ([Makefile](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/Makefile)).
- Results are typed models, and every number in them is an exact `Decimal`
  ([migration guide](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/docs/migrating.md#use-decimal-numbers-and-int-counts-as-they-are)).
- Each order fix above links the test that proves it.
- Every other fix is in the
  [changelog](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md), with its
  issue.

## Installation

```console
pip install greenrobin-stocks
```

Requires Python 3.11 or later.
[Getting started](https://jartan-llc.github.io/greenrobin-stocks/getting-started.html)
walks through a first program.

## Quick start

The program below logs in, prints a stock's latest price and places a limit order. The order is
real: it buys one share in your account if it fills.

```python
import logging

import greenrobin_stocks

# Show the library's messages, such as a request to approve the login in the app.
logging.basicConfig(level=logging.INFO)

rh = greenrobin_stocks.Client()
rh.login("username", "password")

print(rh.get_latest_price("AAPL"))

# Places a real order. Optional arguments are keyword-only.
order = rh.order_buy_limit("AAPL", 1, "150.00", time_in_force="gfd")
print(order.id, order.state)
```

The same calls on an `AsyncClient` are coroutines, awaited:

```python
import asyncio
import logging

import greenrobin_stocks


async def main() -> None:
    async with greenrobin_stocks.AsyncClient() as rh:
        await rh.login("username", "password")
        print(await rh.get_latest_price("AAPL"))
        order = await rh.order_buy_limit("AAPL", 1, "150.00", time_in_force="gfd")
        print(order.id, order.state)


logging.basicConfig(level=logging.INFO)
asyncio.run(main())
```

## Documentation

- [Documentation](https://jartan-llc.github.io/greenrobin-stocks/):
  [limitations](https://jartan-llc.github.io/greenrobin-stocks/limitations.html),
  [getting started](https://jartan-llc.github.io/greenrobin-stocks/getting-started.html),
  [examples](https://jartan-llc.github.io/greenrobin-stocks/examples.html),
  [error handling](https://jartan-llc.github.io/greenrobin-stocks/error-handling.html),
  [troubleshooting](https://jartan-llc.github.io/greenrobin-stocks/troubleshooting.html) and the
  [API reference](https://jartan-llc.github.io/greenrobin-stocks/reference.html). `make docs` builds the site into `docs/_build/html`.
- [CONTRIBUTING.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CONTRIBUTING.md): setup and the checks a change must pass.
- [CHANGELOG.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md): what changes in each release, and what to change when
  upgrading.

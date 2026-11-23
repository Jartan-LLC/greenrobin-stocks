# greenrobin-stocks

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Jartan-LLC/greenrobin-stocks/badge)](https://scorecard.dev/viewer/?uri=github.com/Jartan-LLC/greenrobin-stocks)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/LICENSE)
[![Open in Dev Containers](https://img.shields.io/static/v1?label=Dev%20Containers&message=Open&color=blue)](https://vscode.dev/redirect?url=vscode://ms-vscode-remote.remote-containers/cloneInVolume?url=https://github.com/Jartan-LLC/greenrobin-stocks)

<!-- start: included in docs/index.md -->

An unofficial Python client for Robinhood's private API and its official Crypto Trading API. Log
in, read account, market, crypto and futures data, place stock, option and crypto orders, and
stream live quotes.

## Disclaimer

- greenrobin-stocks is not affiliated with, endorsed by or supported by Robinhood.
  "Robinhood" is a trademark of Robinhood Markets, Inc.
- It uses Robinhood's private API for everything except its Crypto Trading API methods. The
  private API can change or break without notice, and automated use of it may breach
  Robinhood's customer agreement.
- Robinhood may restrict accounts that trade through unofficial clients.
- Orders placed with it are real trades, made at your own risk. Nothing here is financial
  advice. It is provided as is, without warranty; see the
  [licence](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/LICENSE).

greenrobin-stocks began as a fork of [robin_stocks](https://github.com/jmfernandes/robin_stocks)
3.4.0 by Joshua M. Fernandes (MIT).

<!-- end: included in docs/index.md -->

## Overview

greenrobin-stocks has two clients with the same methods: `Client`, and `AsyncClient`, whose
methods are coroutines. It also reads futures and event-contract data and cancels futures
orders. Both clients also read and trade crypto through Robinhood's official Crypto Trading
API, with your own API keys and no login; the
[authentication guide](https://jartan-llc.github.io/greenrobin-stocks/authentication.html#keys-for-the-official-crypto-trading-api)
says how to give a client its keys.
Install it with `pip install greenrobin-stocks`; Quick start below has a first program.

The [support contract](https://jartan-llc.github.io/greenrobin-stocks/support.html)
says which versions get bug and security fixes and how a public name is deprecated. The
[security policy](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/.github/SECURITY.md)
takes vulnerability reports privately and gives a first response within 7 days.

Coming from robin_stocks, start with the
[migration guide](https://jartan-llc.github.io/greenrobin-stocks/migrating.html),
which says what to change in 3.4.0 code.

## Why switch from robin_stocks

These robin_stocks 3.4.0 behaviours could send an order other than the one meant, send one
again, or send none. Each is fixed in 4.0.0, and each fix links its issue and the test that
covers it:

- robin_stocks 3.4.0 sent impossible input to Robinhood, such as a zero or negative quantity,
  and sent an option order for an option it couldn't find; 4.0.0 refuses invalid prices,
  quantities, contracts and options before anything is sent
  ([issue 44](https://github.com/Jartan-LLC/greenrobin-stocks/issues/44),
  [test](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/tests/stock_orders/placement/test_refusals.py)).
- robin_stocks 3.4.0 sent a crypto order's POST up to three times, resending it with the same
  `ref_id` after a timeout or a failed send, when the first may already have reached Robinhood;
  4.0.0 sends an order POST once, resending it only after a 401 that renewed the session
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

These tests run against mocked answers. What is not yet proven against Robinhood itself,
crypto orders and prices at or below $0.01 included, is listed under "Not yet proven against
Robinhood" on the
[Limitations](https://jartan-llc.github.io/greenrobin-stocks/limitations.html) page.

What else backs the library:

- The unit suite runs offline against mocked responses, and `make test` fails below its
  coverage floor ([Makefile](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/Makefile)).
- Results are typed models, and every number in them is an exact `Decimal`
  ([migration guide](https://jartan-llc.github.io/greenrobin-stocks/migrating.html), "Use
  Decimal numbers and int counts as they are").
- Every other fix is in the
  [changelog](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md), most
  with its issue.

## Installation

```console
pip install greenrobin-stocks
```

Requires Python 3.11 or later.
[Getting started](https://jartan-llc.github.io/greenrobin-stocks/getting-started.html)
walks through a first program.

## Quick start

The program below logs in, prints a stock's latest price and places a limit order. The order is
real: it buys one share in your account if it fills. Replace `"username"` and `"password"` with
your Robinhood login.

```python
import logging

import greenrobin_stocks

# Show the library's messages, such as a request to approve the login in the app.
logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("greenrobin_stocks").setLevel(logging.INFO)

with greenrobin_stocks.Client() as rh:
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


logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("greenrobin_stocks").setLevel(logging.INFO)
asyncio.run(main())
```

## Documentation

The [documentation site's index](https://jartan-llc.github.io/greenrobin-stocks/) lists every
page. Its main pages are:

- [Limitations](https://jartan-llc.github.io/greenrobin-stocks/limitations.html)
- [Getting started](https://jartan-llc.github.io/greenrobin-stocks/getting-started.html)
- [Examples](https://jartan-llc.github.io/greenrobin-stocks/examples.html)
- [Error handling](https://jartan-llc.github.io/greenrobin-stocks/error-handling.html)
- [Troubleshooting](https://jartan-llc.github.io/greenrobin-stocks/troubleshooting.html)
- [API reference](https://jartan-llc.github.io/greenrobin-stocks/reference.html)

[CONTRIBUTING.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CONTRIBUTING.md)
gives setup and the checks a change must pass, and
[CHANGELOG.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md) what
changes in each release and what to change when upgrading.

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

## Features

- Two clients with the same methods: `Client`, and `AsyncClient`, whose methods are coroutines.
- Account, market, crypto, futures and event-contract data; stock, option and crypto orders;
  cancelling futures orders; live quote streams.
- Crypto data and orders through Robinhood's official Crypto Trading API, with your own API keys
  and no login, and signed raw requests for the endpoints the library doesn't wrap
  ([setting up the keys](https://jartan-llc.github.io/greenrobin-stocks/authentication.html#keys-for-the-official-crypto-trading-api)).
- Results are typed models: prices and other amounts are exact `Decimal` values, and counts, such
  as volumes, are `int`.

## Installation

```console
pip install greenrobin-stocks
```

Requires Python 3.11 or later.

## Quick start

The program below logs in, prints a stock's latest price and places a limit order. The order is
real: it buys one share in your account if it fills. There is no sandbox. Replace `"username"`
and `"password"` with your Robinhood login. If Robinhood asks to verify the login, the program
logs a request to approve it in the Robinhood app; with no approval in 120 seconds, it asks on the
terminal for a code Robinhood sends.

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

[Getting started](https://jartan-llc.github.io/greenrobin-stocks/getting-started.html) walks
through this program and shows it on `AsyncClient`.

## Coming from robin_stocks

The [migration guide](https://jartan-llc.github.io/greenrobin-stocks/migrating.html) says what
to change in robin_stocks 3.4.0 code.

4.0.0 fixes these robin_stocks 3.4.0 behaviours, each of which could send an order other than
the one meant, send one again, or send none:

| robin_stocks 3.4.0 | greenrobin-stocks 4.0.0 | Issue |
|---|---|---|
| Sent impossible input, such as a zero or negative quantity, and sent an option order for an option it couldn't find | Refuses invalid prices, quantities, contracts and options before the order is sent | [44](https://github.com/Jartan-LLC/greenrobin-stocks/issues/44) |
| Sent a crypto order's POST up to three times with the same `ref_id`, after a timeout or a failed send | Sends an order POST once, and again only after a 401, with the session renewed | [45](https://github.com/Jartan-LLC/greenrobin-stocks/issues/45) |
| Sent an `extendedHours=True` stock order with `market_hours` left at `regular_hours`, which Robinhood rejected | Takes one `market_hours` argument and sends the extended-hours flag that matches it | [46](https://github.com/Jartan-LLC/greenrobin-stocks/issues/46) |
| Sent stop-loss and stop-limit buys with the market-buy price collar, as limit orders | Sends them without it | [47](https://github.com/Jartan-LLC/greenrobin-stocks/issues/47) |
| Defaulted `order_sell_market` to `gtc`, which Robinhood rejects | Defaults it to good for the day | [48](https://github.com/Jartan-LLC/greenrobin-stocks/issues/48) |
| Sent crypto orders without checking the pair's price and quantity increments, and rounded the values it computed | Refuses a limit price or quantity off the pair's increments, and never rounds the caller's values | [70](https://github.com/Jartan-LLC/greenrobin-stocks/issues/70) |
| Rounded a stock price below $1 to four or six decimal places | Refuses a price off the increments Robinhood accepts, and never rounds it | [80](https://github.com/Jartan-LLC/greenrobin-stocks/issues/80) |

The [comparison page](https://jartan-llc.github.io/greenrobin-stocks/comparison.html) sets these
behaviours side by side with other libraries that replace robin_stocks, each at a stated version
and date.

These fixes are tested against mocked answers.
[Limitations](https://jartan-llc.github.io/greenrobin-stocks/limitations.html) lists what is not
yet proven against Robinhood itself, crypto orders and prices at or below $0.01 included. The
[changelog](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md) lists every
other fix.

## Documentation

The [documentation site](https://jartan-llc.github.io/greenrobin-stocks/) lists every page. Its
main pages are:

- [Getting started](https://jartan-llc.github.io/greenrobin-stocks/getting-started.html)
- [Authentication](https://jartan-llc.github.io/greenrobin-stocks/authentication.html)
- [Limitations](https://jartan-llc.github.io/greenrobin-stocks/limitations.html)
- [Examples](https://jartan-llc.github.io/greenrobin-stocks/examples.html)
- [Error handling](https://jartan-llc.github.io/greenrobin-stocks/error-handling.html)
- [Troubleshooting](https://jartan-llc.github.io/greenrobin-stocks/troubleshooting.html)
- [API reference](https://jartan-llc.github.io/greenrobin-stocks/reference.html)

[CONTRIBUTING.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CONTRIBUTING.md)
gives setup and the checks a change must pass, and
[CHANGELOG.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md) what
changes in each release and what to change when upgrading.

## Support and security

- The [support contract](https://jartan-llc.github.io/greenrobin-stocks/support.html) says
  which versions get bug and security fixes and how a public name is deprecated.
- The [security policy](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/.github/SECURITY.md)
  takes vulnerability reports privately and gives a first response within 7 days.

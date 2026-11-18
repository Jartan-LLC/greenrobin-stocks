# greenrobin-stocks

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Jartan-LLC/greenrobin-stocks/badge)](https://scorecard.dev/viewer/?uri=github.com/Jartan-LLC/greenrobin-stocks)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/LICENSE)
[![Open in Dev Containers](https://img.shields.io/static/v1?label=Dev%20Containers&message=Open&color=blue)](https://vscode.dev/redirect?url=vscode://ms-vscode-remote.remote-containers/cloneInVolume?url=https://github.com/Jartan-LLC/greenrobin-stocks)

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

## Installation

```console
pip install greenrobin-stocks
```

Requires Python 3.11 or later.
[Getting started](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/docs/getting-started.md)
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

- [Documentation](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/docs/index.md): getting started and the API reference. `make docs`
  builds the site into `docs/_build/html`.
- [CONTRIBUTING.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CONTRIBUTING.md): setup and the checks a change must pass.
- [CHANGELOG.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md): what changes in each release, and what to change when
  upgrading.

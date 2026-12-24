# greenrobin-stocks

[![Docs](https://github.com/Jartan-LLC/greenrobin-stocks/actions/workflows/pages.yml/badge.svg)](https://github.com/Jartan-LLC/greenrobin-stocks/actions/workflows/pages.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Jartan-LLC/greenrobin-stocks/badge)](https://scorecard.dev/viewer/?uri=github.com/Jartan-LLC/greenrobin-stocks)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/LICENSE)
[![Open in Dev Containers](https://img.shields.io/static/v1?label=Dev%20Containers&message=Open&color=blue)](https://vscode.dev/redirect?url=vscode://ms-vscode-remote.remote-containers/cloneInVolume?url=https://github.com/Jartan-LLC/greenrobin-stocks)
[![Sponsor](https://img.shields.io/static/v1?label=GitHub%20Sponsors&message=Sponsor&logo=githubsponsors&color=ea4aaa)](https://github.com/sponsors/Jartan-LLC)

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
  as a quote's bid and ask sizes, are `int`.

## Installation

```console
pip install greenrobin-stocks
```

Requires Python 3.11 or later.

## Quick start

The first program places a real order. There is no sandbox: it buys one share in your account if
the order fills. [Getting started](https://jartan-llc.github.io/greenrobin-stocks/getting-started.html)
walks through it on `Client` and on `AsyncClient`: it logs in, prints a stock's latest price and
places a limit order.

## Coming from robin_stocks

Compared with robin_stocks 3.4.0, greenrobin-stocks:

- has an async client, and supports Robinhood's official Crypto Trading API;
- checks each order before sending it, and doesn't send one twice by accident;
- raises an exception when something fails, instead of returning `None`;
- returns typed results, with prices as exact decimals.

To move your code, follow the
[migration guide](https://jartan-llc.github.io/greenrobin-stocks/migrating.html).

To see how it compares with robin_stocks and similar libraries, read the
[comparison page](https://jartan-llc.github.io/greenrobin-stocks/comparison.html).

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

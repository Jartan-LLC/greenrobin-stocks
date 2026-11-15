# greenrobin-stocks

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Jartan-LLC/greenrobin-stocks/badge)](https://scorecard.dev/viewer/?uri=github.com/Jartan-LLC/greenrobin-stocks)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/LICENSE)
[![Open in Dev Containers](https://img.shields.io/static/v1?label=Dev%20Containers&message=Open&color=blue)](https://vscode.dev/redirect?url=vscode://ms-vscode-remote.remote-containers/cloneInVolume?url=https://github.com/Jartan-LLC/greenrobin-stocks)

Python library for the Robinhood API: login with multi-factor authentication, account,
market and crypto data, and stock, option and crypto orders.

## Installation

Install greenrobin-stocks from the private `greenseed` index, as
[Getting started](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/docs/getting-started.md) describes. Never run a bare
`pip install greenrobin-stocks`: the name is unregistered on public PyPI.

Requires Python 3.13 or later.

## Usage

```python
import logging

import greenrobin_stocks as rh

# Show the library's messages, such as a request to approve the login in the app.
logging.basicConfig(level=logging.INFO)

# Saves the session to ~/.tokens/robinhood.session.json and reuses it on the next login.
rh.login("username", "password")

print(rh.get_latest_price("AAPL"))

# Places a real order. Optional arguments are keyword-only.
order = rh.order_buy_limit("AAPL", 1, 150.00, time_in_force="gfd")
print(order["id"], order["state"])
```

## Documentation

- [Documentation](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/docs/index.md): getting started and the API reference. `make docs`
  builds the site into `docs/_build/html`.
- [CONTRIBUTING.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CONTRIBUTING.md): setup and the checks a change must pass.
- [CHANGELOG.md](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md): what changes in each release, and what to change when
  upgrading.

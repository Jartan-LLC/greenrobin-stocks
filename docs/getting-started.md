# Getting started

## Install

greenrobin-stocks is published to the private `greenseed` package index, not to PyPI. Pin
it to that index in your project's `pyproject.toml`:

```toml
[[tool.uv.index]]
name = "greenseed"
url = "https://pypi.greenseed.life/simple/"
explicit = true

[tool.uv.sources]
greenrobin-stocks = { index = "greenseed" }
```

Set `UV_INDEX_GREENSEED_USERNAME` and `UV_INDEX_GREENSEED_PASSWORD` to your index login,
then:

```bash
uv add greenrobin-stocks
```

Never run a bare `pip install greenrobin-stocks`: the name is unregistered on public PyPI.

## Show the library's messages

The library reports progress and errors, such as a request to approve the login in the
Robinhood app, on the `greenrobin_stocks` logger. Configure logging before logging in to
see them:

```python
import logging

logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("greenrobin_stocks").setLevel(logging.INFO)
```

## Log in

```python
import greenrobin_stocks as rh

rh.login("username", "password")
```

`login` asks for the username and password on standard input when you leave them out. If
Robinhood asks for verification, approve the login in the Robinhood app, or enter the
code it sends by SMS or email when asked for it.

The session is saved to `~/.tokens/robinhood.session.json` with mode 0600, so only your
user can read it, and the next `login` reuses it while it is valid. Pass `session_name` to
keep several sessions apart, `session_path` to keep them in another directory, or
`store_session=False` to keep none. Call `rh.logout()` to end the session in this process.

## Read account and market data

```python
print(rh.get_latest_price("AAPL"))

for symbol, holding in rh.build_holdings().items():
    print(symbol, holding["quantity"], holding["equity"])
```

## Place an order

The order functions place real orders in your account. Their optional arguments are
keyword-only:

```python
order = rh.order_buy_limit(
    "AAPL",
    1,
    150.00,
    time_in_force="gfd",
    extended_hours=False,
)
print(order["id"], order["state"])
```

`account_number` places the order in that account instead of the first one listed.
`rh.cancel_stock_order(order["id"])` cancels it.

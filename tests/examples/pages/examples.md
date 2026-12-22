<!-- markdownlint-disable-next-line MD041 -->
Each example is a whole program for one common task, first on `Client`, then on
`AsyncClient`, whose methods have the same names and arguments and are awaited inside a
coroutine run by `asyncio.run`. Replace `"username"` with your Robinhood username: `login` then
asks for your password without echoing what you type.
[Logging in](project:authentication.md#logging-in) says what happens when Robinhood asks you to
approve the login.

The examples that place or cancel an order act on your account: there is no sandbox
([Limitations](project:limitations.md#no-sandbox)).

Responses are models: read a field by its attribute, and read a field the model doesn't name
through its `.raw`, the payload Robinhood sent, unchanged.

## Read the holdings of an account

`build_holdings` returns the holdings of the default account: the one Robinhood marks, or the only
listed account. They are keyed by symbol; pass `account_number=` for another account. The library
computes a holding from the position, its instrument, its quote and its account's portfolio, so its
`.raw` holds only the holding's own fields
([`StockHolding`](project:#greenrobin_stocks.StockHolding) lists them).

```python holdings-client
from greenrobin_stocks import Client

with Client() as rh:
    rh.login("username")
    for symbol, holding in rh.build_holdings().items():
        print(symbol, holding.quantity, holding.equity)
```

```python holdings-async
import asyncio

from greenrobin_stocks import AsyncClient


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        for symbol, holding in (await rh.build_holdings()).items():
            print(symbol, holding.quantity, holding.equity)


asyncio.run(main())
```

## Read quotes for several symbols

`get_quotes` reads the quotes of several symbols with one request and returns one entry per
symbol, in the order asked. A symbol Robinhood doesn't know gets an
[`UnknownSymbol`](project:#greenrobin_stocks.UnknownSymbol) in place of its quote. Here
`last_trade_price_source` is a field [`StockQuote`](project:#greenrobin_stocks.StockQuote)
doesn't name, read through [`.raw`](project:#greenrobin_stocks.StockQuote.raw).

```python quotes-client
from greenrobin_stocks import Client, StockQuote

with Client() as rh:
    rh.login("username")
    for quote in rh.get_quotes(["AAPL", "MSFT"]):
        if isinstance(quote, StockQuote):
            print(quote.symbol, quote.last_trade_price, quote.raw["last_trade_price_source"])
        else:
            print(quote.symbol, "is unknown")
```

```python quotes-async
import asyncio

from greenrobin_stocks import AsyncClient, StockQuote


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        for quote in await rh.get_quotes(["AAPL", "MSFT"]):
            if isinstance(quote, StockQuote):
                print(quote.symbol, quote.last_trade_price, quote.raw["last_trade_price_source"])
            else:
                print(quote.symbol, "is unknown")


asyncio.run(main())
```

## Stream quotes

`stream_quotes` looks the symbols up, subscribes them on Robinhood's quote stream and returns the
stream; iterating it gives one
[`StockQuoteUpdate`](project:#greenrobin_stocks.StockQuoteUpdate) per update, as it arrives. An
update holds only the fields its message carries, so a field it doesn't carry reads `None`. The
loop below stops after three updates; leaving the `with` block closes the stream, as closing the
client would.

```python stream-quotes-client
from greenrobin_stocks import Client

with Client() as rh:
    rh.login("username")
    with rh.stream_quotes(["AAPL", "MSFT"]) as quotes:
        for count, update in enumerate(quotes, start=1):
            print(update.symbol, update.bid_price, update.ask_price)
            if count == 3:
                break
```

```python stream-quotes-async
import asyncio

from greenrobin_stocks import AsyncClient


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        async with await rh.stream_quotes(["AAPL", "MSFT"]) as quotes:
            count = 0
            async for update in quotes:
                print(update.symbol, update.bid_price, update.ask_price)
                count += 1
                if count == 3:
                    break


asyncio.run(main())
```

## Place a limit buy

The order is real: it is placed in your account and buys the share if it fills. Pass the price
as a string or a `Decimal`, never a `float`; a price off the increments Robinhood accepts is
refused before anything is sent
([`order_buy_limit`](project:#greenrobin_stocks.Client.order_buy_limit)). The order comes back
as a [`StockOrder`](project:#greenrobin_stocks.StockOrder); keep its `id` to look it up or cancel
it later.

```python limit-buy-client
from greenrobin_stocks import Client

with Client() as rh:
    rh.login("username")
    order = rh.order_buy_limit("AAPL", 1, "150.00")
    print(order.id, order.state, order.order_form_version)
```

```python limit-buy-async
import asyncio

from greenrobin_stocks import AsyncClient


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        order = await rh.order_buy_limit("AAPL", 1, "150.00")
        print(order.id, order.state, order.order_form_version)


asyncio.run(main())
```

## Look up an order and read its state

`get_stock_order_info` reads one order by its id: replace the placeholder id with your order's
`id`, such as the one placed above. Its `state` says where the order is, such as
`"unconfirmed"`, `"filled"` or `"cancelled"`, and `cumulative_quantity` how many shares have
filled so far ([`get_stock_order_info`](project:#greenrobin_stocks.Client.get_stock_order_info)).

```python order-lookup-client
from greenrobin_stocks import Client

with Client() as rh:
    rh.login("username")
    order = rh.get_stock_order_info("00000000-0000-4000-8000-000000000001")
    print(order.state, order.cumulative_quantity, order.is_editable)
```

```python order-lookup-async
import asyncio

from greenrobin_stocks import AsyncClient


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        order = await rh.get_stock_order_info("00000000-0000-4000-8000-000000000001")
        print(order.state, order.cumulative_quantity, order.is_editable)


asyncio.run(main())
```

## Cancel an open order

The cancel is real: it cancels the order in your account. Replace the placeholder id with the
`id` of the open order. `cancel_stock_order` sends one cancel and returns `None`, or the order
Robinhood sends back, when Robinhood accepts it; look the order up afterwards to read its state
([`cancel_stock_order`](project:#greenrobin_stocks.Client.cancel_stock_order)).

```python cancel-client
from greenrobin_stocks import Client

with Client() as rh:
    rh.login("username")
    print(rh.cancel_stock_order("00000000-0000-4000-8000-000000000001"))
```

```python cancel-async
import asyncio

from greenrobin_stocks import AsyncClient


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        print(await rh.cancel_stock_order("00000000-0000-4000-8000-000000000001"))


asyncio.run(main())
```

## Catch a refused order

The order is real: it is placed in your account if Robinhood accepts it. When Robinhood refuses
an order, for example for lack of buying power, the call raises
[`RequestRefusedError`](project:error-handling.md#requestrefusederror): its `status` is the HTTP
status Robinhood answered with and its `body` Robinhood's answer, which gives the reason.

An order refused with a 4xx status other than 408 or 409 was not placed. After a 5xx answer, such as
500, 502 or 504, or a 408 or 409, the order may still have been placed, and the library never sends
it again: look it up before placing it again, as
[When an order may have been placed](project:error-handling.md#when-an-order-may-have-been-placed)
says.

```python refusal-client
from greenrobin_stocks import Client, RequestRefusedError

with Client() as rh:
    rh.login("username")
    try:
        rh.order_buy_limit("AAPL", 1, "150.00")
    except RequestRefusedError as error:
        print("Refused or may have been placed:", error.status, error.body)
```

```python refusal-async
import asyncio

from greenrobin_stocks import AsyncClient, RequestRefusedError


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        try:
            await rh.order_buy_limit("AAPL", 1, "150.00")
        except RequestRefusedError as error:
            print("Refused or may have been placed:", error.status, error.body)


asyncio.run(main())
```

## Place an option limit order

The order is real: it is placed in your account and buys the contract if it fills. An option
order takes the underlying's symbol first, then the number of contracts, `position_effect` and the
price. `position_effect` has no default: `"open"` opens a position and `"close"` closes one. The
contract, `expiration_date`, `strike` and `option_type`, comes after them, by keyword only. The
program first looks the contract up with
[`find_tradable_options`](project:#greenrobin_stocks.Client.find_tradable_options), which lists
the active options that fit the filters given, to see that Robinhood lists the contract and to
read its `min_ticks`. The price must be a multiple of the option's tick: its `below_tick` under
its `cutoff_price`, its `above_tick` at or above it. A price off the tick is refused, and no
order is sent
([`order_buy_option_limit`](project:#greenrobin_stocks.Client.order_buy_option_limit)).

```python option-limit-client
from greenrobin_stocks import Client

EXPIRATION, STRIKE = "2027-01-15", "250"

with Client() as rh:
    rh.login("username")
    options = rh.find_tradable_options(
        "AAPL", expiration_date=EXPIRATION, strike_price=STRIKE, option_type="call"
    )
    for option in options:
        print(option.id, option.min_ticks)
    order = rh.order_buy_option_limit(
        "AAPL", 1, "open", "2.50", expiration_date=EXPIRATION, strike=STRIKE, option_type="call"
    )
    print(order.id, order.state)
```

```python option-limit-async
import asyncio

from greenrobin_stocks import AsyncClient

EXPIRATION, STRIKE = "2027-01-15", "250"


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        options = await rh.find_tradable_options(
            "AAPL", expiration_date=EXPIRATION, strike_price=STRIKE, option_type="call"
        )
        for option in options:
            print(option.id, option.min_ticks)
        order = await rh.order_buy_option_limit(
            "AAPL", 1, "open", "2.50", expiration_date=EXPIRATION, strike=STRIKE, option_type="call"
        )
        print(order.id, order.state)


asyncio.run(main())
```

## Place an option spread

The order is real: it is placed in your account if Robinhood accepts it. A spread is several
legs at one net price, here a call butterfly: buy one 240 call, sell two 250 calls, buy one 260
call, for a net debit of 3.50. Each leg is a mapping that names its option either by its contract,
`expiration_date`, `strike` and `option_type`, or by its `option_id`, such as the `id` a lookup
returned. Every leg also gives `effect` (`"open"` or `"close"`), `action` (`"buy"` or `"sell"`)
and `ratio_quantity`, the number of contracts per spread, which is required. Any other key,
such as a misspelled or renamed one, is refused before anything is sent. A net price off the tick Robinhood holds the spread to is refused before any order is sent
([`order_option_spread`](project:#greenrobin_stocks.Client.order_option_spread)).

```python option-spread-client
from greenrobin_stocks import Client

EXPIRATION = "2027-01-15"

with Client() as rh:
    rh.login("username")
    (body,) = rh.find_tradable_options(
        "AAPL", expiration_date=EXPIRATION, strike_price="250", option_type="call"
    )
    order = rh.order_option_spread(
        "AAPL",
        1,
        "debit",
        "3.50",
        spread=[
            {
                "expiration_date": EXPIRATION,
                "strike": "240",
                "option_type": "call",
                "effect": "open",
                "action": "buy",
                "ratio_quantity": 1,
            },
            {"option_id": body.id, "effect": "open", "action": "sell", "ratio_quantity": 2},
            {
                "expiration_date": EXPIRATION,
                "strike": "260",
                "option_type": "call",
                "effect": "open",
                "action": "buy",
                "ratio_quantity": 1,
            },
        ],
    )
    print(order.id, order.state)
```

```python option-spread-async
import asyncio

from greenrobin_stocks import AsyncClient

EXPIRATION = "2027-01-15"


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        (body,) = await rh.find_tradable_options(
            "AAPL", expiration_date=EXPIRATION, strike_price="250", option_type="call"
        )
        order = await rh.order_option_spread(
            "AAPL",
            1,
            "debit",
            "3.50",
            spread=[
                {
                    "expiration_date": EXPIRATION,
                    "strike": "240",
                    "option_type": "call",
                    "effect": "open",
                    "action": "buy",
                    "ratio_quantity": 1,
                },
                {"option_id": body.id, "effect": "open", "action": "sell", "ratio_quantity": 2},
                {
                    "expiration_date": EXPIRATION,
                    "strike": "260",
                    "option_type": "call",
                    "effect": "open",
                    "action": "buy",
                    "ratio_quantity": 1,
                },
            ],
        )
        print(order.id, order.state)


asyncio.run(main())
```

## Place a crypto limit buy

The order is real: it is placed in your account and buys the coin if it fills. The order goes
through the API `login` opens, not the official Crypto Trading API, and names the coin by its
code, such as `"DOGE"`, or by its pair quoted in US dollars, `"DOGE-USD"`. The quantity and the limit price are sent as written, and one off the pair's
increment is refused, never rounded. The order comes back as a
[`CryptoOrder`](project:#greenrobin_stocks.CryptoOrder); keep its `id` to look it up or cancel it
later ([`order_buy_crypto_limit`](project:#greenrobin_stocks.Client.order_buy_crypto_limit)).

```python crypto-order-client
from greenrobin_stocks import Client

with Client() as rh:
    rh.login("username")
    order = rh.order_buy_crypto_limit("DOGE", "100", "0.15")
    print(order.id, order.state, order.ref_id)
```

```python crypto-order-async
import asyncio

from greenrobin_stocks import AsyncClient


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.login("username")
        order = await rh.order_buy_crypto_limit("DOGE", "100", "0.15")
        print(order.id, order.state, order.ref_id)


asyncio.run(main())
```

(raw-crypto-api-requests)=

## Read an official Crypto Trading API endpoint the library doesn't wrap

`get_crypto_api_raw` sends a signed GET to any path of Robinhood's official Crypto Trading API and
returns the decoded JSON. It needs no login, only your API keys
([Keys for the official Crypto Trading API](project:authentication.md#keys-for-the-official-crypto-trading-api)).
A paged answer comes back one page at a time: pass the path and query of its `next` link to read
the next page. The method's return type covers any JSON, so the code below casts each page to the
object this endpoint answers.

```python crypto-api-raw-client
from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import urlsplit

from greenrobin_stocks import Client

with Client() as rh:
    rh.load_crypto_api_keys()
    path = "/api/v2/crypto/trading/trading_pairs/"
    while path:
        page = cast("Mapping[str, Any]", rh.get_crypto_api_raw(path))
        for pair in page["results"]:
            print(pair["symbol"], pair["status"])
        next_url: str | None = page["next"]
        link = urlsplit(next_url) if next_url else None
        path = f"{link.path}?{link.query}" if link else ""
```

```python crypto-api-raw-async
import asyncio
from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import urlsplit

from greenrobin_stocks import AsyncClient


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.load_crypto_api_keys()
        path = "/api/v2/crypto/trading/trading_pairs/"
        while path:
            page = cast("Mapping[str, Any]", await rh.get_crypto_api_raw(path))
            for pair in page["results"]:
                print(pair["symbol"], pair["status"])
            next_url: str | None = page["next"]
            link = urlsplit(next_url) if next_url else None
            path = f"{link.path}?{link.query}" if link else ""


asyncio.run(main())
```

## Sign a request you send yourself

`sign_crypto_api_request` returns the `x-api-key`, `x-timestamp` and `x-signature` headers for a
request your own HTTP client sends. Build the request first, then sign the method, raw path and body
it will send: an HTTP client may re-encode a path, and the signature covers it byte for byte. Send
it within 30 seconds, and don't log the headers, which hold your API key. A POST you sign and send
can place or cancel a real order, and the library sees none of its failure: send it once, and after
any failure look for what it did before sending it again, as
[`post_crypto_api_raw`](project:#greenrobin_stocks.Client.post_crypto_api_raw) says.

```python signed-request-client
import httpx2

from greenrobin_stocks import Client

URL = "https://trading.robinhood.com/api/v2/crypto/marketdata/best_bid_ask/?symbol=BTC-USD"

with Client() as rh, httpx2.Client() as http:
    rh.load_crypto_api_keys()
    request = http.build_request("GET", URL)
    request.headers.update(
        rh.sign_crypto_api_request(
            request.method, request.url.raw_path.decode("ascii"), body=request.content
        )
    )
    print(http.send(request).json())
```

```python signed-request-async
import asyncio

import httpx2

from greenrobin_stocks import AsyncClient

URL = "https://trading.robinhood.com/api/v2/crypto/marketdata/best_bid_ask/?symbol=BTC-USD"


async def main() -> None:
    async with AsyncClient() as rh, httpx2.AsyncClient() as http:
        await rh.load_crypto_api_keys()
        request = http.build_request("GET", URL)
        request.headers.update(
            await rh.sign_crypto_api_request(
                request.method, request.url.raw_path.decode("ascii"), body=request.content
            )
        )
        print((await http.send(request)).json())


asyncio.run(main())
```

## Place an official Crypto Trading API order and find it again

The order is real: it is placed on your account if Robinhood accepts it. The official API's
order methods need no login, only your API keys. Each order carries a `client_order_id`, and the
library POSTs it once and never again. When the call raises
[`CryptoApiOrderSentError`](project:error-handling.md#cryptoapiordersenterror), the order may
have been placed: before placing it again, look for its `client_order_id` among the orders
`get_all_crypto_api_orders(symbol=...)` returns for its pair. That read takes no id, so the
program keeps the orders whose `client_order_id` is the one it sent. Give your own id, drawn
with `str(uuid.uuid4())`, and keep it: the id is then known even when the call is interrupted
and raises no such exception
([`order_crypto_api_limit`](project:#greenrobin_stocks.Client.order_crypto_api_limit)).

```python crypto-api-order-client
import uuid

from greenrobin_stocks import Client, CryptoApiOrderSentError

with Client() as rh:
    rh.load_crypto_api_keys()
    client_order_id = str(uuid.uuid4())
    try:
        order = rh.order_crypto_api_limit(
            "DOGE-USD", "100", "buy", "0.15", client_order_id=client_order_id
        )
        print(order.id, order.state)
    except CryptoApiOrderSentError:
        orders = rh.get_all_crypto_api_orders(symbol="DOGE-USD")
        print([order.id for order in orders if order.client_order_id == client_order_id])
```

```python crypto-api-order-async
import asyncio
import uuid

from greenrobin_stocks import AsyncClient, CryptoApiOrderSentError


async def main() -> None:
    async with AsyncClient() as rh:
        await rh.load_crypto_api_keys()
        client_order_id = str(uuid.uuid4())
        try:
            order = await rh.order_crypto_api_limit(
                "DOGE-USD", "100", "buy", "0.15", client_order_id=client_order_id
            )
            print(order.id, order.state)
        except CryptoApiOrderSentError:
            orders = await rh.get_all_crypto_api_orders(symbol="DOGE-USD")
            print([order.id for order in orders if order.client_order_id == client_order_id])


asyncio.run(main())
```

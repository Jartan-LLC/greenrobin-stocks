<!-- markdownlint-disable-next-line MD041 -->
This page installs greenrobin-stocks and runs a first program, on `Client` and then on
`AsyncClient`.

## Install

greenrobin-stocks is on PyPI and requires Python 3.11 or later:

```console
pip install greenrobin-stocks
```

## A first program on Client

The program below places a real order: there is no sandbox, so the order is placed in your
account and buys the share if it fills ([Limitations](project:limitations.md#no-sandbox)). It
takes four steps:

1. It configures logging, so you see the library's messages: progress, errors, and a request to
   approve the login in the Robinhood app. [Logging](project:logging.md) lists the records.
2. It builds a `Client` in a `with` block, which closes the client's connections when the block
   ends, and logs in with your Robinhood username: `login` then asks for your password without
   echoing what you type. Never put a real password in a program you commit or share. If
   Robinhood asks to verify the login, approve it in the app, or enter the code it sends by SMS
   or email ([Logging in](project:authentication.md#logging-in)). The client keeps the session
   in a file and reuses it on the next login
   ([The session file](project:authentication.md#the-session-file)).
3. It reads the latest price of one stock.
4. It places a limit order to buy one share and prints the order's id and state. Optional
   arguments, such as `time_in_force`, are keyword-only.

```python first-program-client
import logging

import greenrobin_stocks

logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("greenrobin_stocks").setLevel(logging.INFO)

with greenrobin_stocks.Client() as rh:
    rh.login("username")

    print(rh.get_latest_price("AAPL"))

    order = rh.order_buy_limit("AAPL", 1, "150.00", time_in_force="gfd")
    print(order.id, order.state)
```

## The same program on AsyncClient

`AsyncClient` has the same methods, with the same names and arguments, as coroutines: await each
call inside a coroutine and run it with `asyncio.run`. Used with `async with`, the client closes
its connections when the block ends. This program also places a real order.

```python first-program-async
import asyncio
import logging

import greenrobin_stocks


async def main() -> None:
    async with greenrobin_stocks.AsyncClient() as rh:
        await rh.login("username")
        print(await rh.get_latest_price("AAPL"))
        order = await rh.order_buy_limit("AAPL", 1, "150.00", time_in_force="gfd")
        print(order.id, order.state)


logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("greenrobin_stocks").setLevel(logging.INFO)
asyncio.run(main())
```

## Next steps

- [Limitations](project:limitations.md): there is no sandbox, and what is not yet proven against
  Robinhood.
- [Authentication](project:authentication.md): logging in without approval, stored sessions and
  keeping a session alive.
- [Migrating from robin_stocks 3.4.0](project:migrating.md): for robin_stocks users, the changes
  to make to an existing program.
- [Examples](project:examples.md): programs for common tasks on both clients.
- [Error handling](project:error-handling.md): what each exception means and what to do.
- [Troubleshooting](project:troubleshooting.md): login approval, session renewal, rate limits,
  timeouts and logging.
- [Reference](project:reference.md): every method of `Client` and `AsyncClient`.

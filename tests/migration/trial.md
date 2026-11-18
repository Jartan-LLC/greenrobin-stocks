# Migration trial record

A fresh agent, given only the migration guide (`docs/migrating.md`) and a robin_stocks 3.4.0
script (`sample_340.py.txt` in this directory), migrated the script to greenrobin-stocks 4.0.0;
`test_trial.py` runs the migrated script against the unit suite's mocks. This record and the run
archives under `runs/` are how the trial can be checked and rerun.

The agent started with no context from the task that wrote the guide: it received the guide and
the sample as text in one prompt, and nothing else. It could not reach the repository, an
installed package or the web. Means A enforces this: the agent runs as `claude -p` with no
built-in tool (`--tools ""`), no MCP server (`--strict-mcp-config` with none given), no
customization (`--safe-mode`: no CLAUDE.md, skill, plugin or hook), no stored session, in a new
empty directory outside any repository, and receives the prompt on standard input. The
transcript's `init` event, kept unedited in the run's archive, shows `tools: []`,
`mcp_servers: []`, the working directory and the model. Means B rests on a chat client's
settings instead, and its run section says so.

## Run-sheet

The coding task commits its work, writes run N's prompt to
`/tmp/trial-<coding-task-id>/run-<N>/prompt.txt` (assembled as "Prompt template" says), records
its SHA-256, and waits in `BLOCKED` for the operator.

Means A, run by the operator with a logged-in `claude` CLI, in a new empty directory outside any
repository (`cd "$(mktemp -d)"`):

```sh
claude -p --safe-mode --tools "" --strict-mcp-config --no-session-persistence --model sonnet --output-format stream-json --verbose < /tmp/trial-<coding-task-id>/run-<N>/prompt.txt > /tmp/trial-<coding-task-id>/run-<N>/transcript.jsonl
```

The operator returns the transcript's SHA-256 in the note that releases the task. The coding task
checks both hashes, builds `runs/run-<N>.zip`, and runs the test.

Means B, when no logged-in CLI is available: a person opens a new conversation in a chat client
with tools, web search, file access and memory turned off, sends the content of `prompt.txt` as
the only message, and saves the reply's text exactly as given to
`/tmp/trial-<coding-task-id>/run-<N>/reply.txt`. The run section then names the client, the model,
who ran it and the settings turned off.

## Prompt template

`prompt.txt` is this text with the line `[the bytes of docs/migrating.md, as committed]` replaced
by the guide's bytes and the line `[the bytes of tests/migration/sample_340.py.txt]` by the
sample's bytes. Both end with a newline, so the `</guide>` and `</script>` delimiter lines follow
them directly.

```text
Migrate a Python script from robin_stocks 3.4.0 to greenrobin-stocks 4.0.0.

Between the <guide> and </guide> lines below is greenrobin-stocks's migration guide. Between the
<script> and </script> lines is the robin_stocks 3.4.0 script to migrate.

Apply the guide's rules to the script, using only what the guide says about greenrobin-stocks
4.0.0. Keep what the script does: the same calls in the same order, with the same values, except
where a rule changes them. Where the guide leaves a decision to the caller, leave it to the
caller: write the decision as a comment in the script. If you cannot apply a rule, say which and
why, outside the script.

<guide>
[the bytes of docs/migrating.md, as committed]
</guide>

<script>
[the bytes of tests/migration/sample_340.py.txt]
</script>

Answer with the complete migrated script in one fenced code block tagged python.
```

## Extraction rule

The reply is the `result` field of the transcript's `"type": "result"` event (means A), or the
text of `reply.txt` (means B). The migrated script, the archive's `__main__.py`, is the content of
the reply's last fenced block whose opening fence line is three or more backticks followed by
`python` or `py` and nothing else but whitespace, up to the next line of at least as many
backticks and nothing else but whitespace: the lines between the two fence lines, each with its
line ending, nothing added or changed. A reply with no such block is a failed run.

The archive's members, in this order and each stored with the timestamp 1980-01-01 00:00:00:
`prompt.txt` (the bytes sent), `transcript.jsonl` (means A) or `reply.txt` (means B) (the
agent's output as produced), and `__main__.py`. The test runs the highest-numbered archive and
checks that its `__main__.py` is the extraction of its reply, and that every archive's prompt
holds the sample's bytes.

## Reading an archive

```sh
unzip -l tests/migration/runs/run-<N>.zip
unzip -p tests/migration/runs/run-<N>.zip __main__.py
unzip -p tests/migration/runs/run-<N>.zip prompt.txt
unzip -p tests/migration/runs/run-<N>.zip transcript.jsonl
```

## Rule map

One row per `rh.<function>(...)` call in the sample, by its line. Rule names every guide rule
heading or entry kind the call exercises. Caller decision `yes` marks a call whose rule leaves the
decision to the caller: the test passes it when no request for it is sent, at any price; every
other call must send the requests `fixtures/expected.json` gives for its line.

| Rule | Sample line | Call | Caller decision |
| --- | --- | --- | --- |
| Pass login and session settings to the Client; Log in without mfa_code; Read the login state instead of the result of login; removed argument | 10 | `rh.login("user-Qd7Rm3", "pwd-Ws4Tj8", expiresIn=3600, store_session=False, mfa_code="482916")` | no |
| Configure logging instead of set_output; removed function | 13 | `rh.set_output(open(os.devnull, "w"))` | no |
| Create a Client and call its methods; Read results as attributes, not dictionary keys; Use Decimal numbers and int counts as they are | 15 | `rh.get_stock_quote_by_symbol("AAPL")` | no |
| Read results as attributes, not dictionary keys; removed argument | 17 | `rh.get_stock_quote_by_symbol("MSFT", info="bid_price")` | no |
| Use Decimal numbers and int counts as they are | 18 | `rh.get_fundamentals("KO")` | no |
| Expect an exception when a lookup finds nothing | 19 | `rh.get_stock_quote_by_symbol("ZZZZ")` | no |
| Pass options by keyword; Read stock historicals as one series per symbol | 22 | `rh.get_stock_historicals("NFLX", "day", "year")` | no |
| Read holdings and account profiles as models of one account | 26 | `rh.build_holdings()` | no |
| Read holdings and account profiles as models of one account; Pass options by keyword; removed argument | 28 | `rh.load_account_profile("5RX00007", info="buying_power")` | no |
| Expect arguments to be checked before anything is sent | 31 | `rh.find_stock_orders(symbol="PEP", quantity="1.00000000")` | no |
| Expect open orders and cancel-all to cover the last 365 days | 32 | `rh.cancel_all_stock_orders()` | no |
| Catch exceptions instead of checking for None; Look before placing an order again after a timeout; Name the account where the default account isn't the one you mean; removed argument | 36 | `rh.order_buy_market("V", 1, jsonify=True)` | no |
| Pass numbers as str, Decimal or int; Use market_hours for stock orders outside regular hours; renamed argument; removed argument | 39 | `rh.order_buy_limit("F", 2, 11.5, timeInForce="gfd", extendedHours=True)` | no |
| Use market_hours for stock orders outside regular hours; renamed argument | 40 | `rh.order_sell_market("GE", 1, timeInForce="gtc")` | no |
| Decide what to do with a price or quantity off its increment; Pass numbers as str, Decimal or int | 41 | `rh.order_buy_limit("OCGN", 100, 0.38005)` | yes |
| Put the symbol first in single-leg option orders; Pass numbers as str, Decimal or int | 43 | `rh.order_buy_option_limit("open", "debit", 1.25, "AMD", 1, "2026-12-18", 150, "call")` | no |
| Put the symbol first in option spreads; Pass numbers as str, Decimal or int | 60 | `rh.order_option_debit_spread(3.10, "TSLA", 1, legs)` | no |
| Read option market data as a flat list | 61 | `rh.get_option_market_data("NVDA", "2026-12-18", "500", "call")` | no |
| Pass side after the amount to order_crypto; Pass numbers as str, Decimal or int | 64 | `rh.order_crypto("ETH", "buy", 0.05)` | no |
| Read results as attributes, not dictionary keys | 66 | `rh.get_linked_bank_accounts()` | no |
| Pass transfer amounts with two decimal places and the bank account URL; Pass numbers as str, Decimal or int | 67 | `rh.deposit_funds_to_robinhood_account(bank["url"], 100.0)` | no |
| Pass transfer amounts with two decimal places and the bank account URL; renamed function | 68 | `rh.withdrawl_funds_to_bank_account(bank["url"], 50)` | no |
| Name the watchlist; removed argument | 70 | `rh.get_watchlist_by_name()` | no |
| Use the path a download or export returns | 73 | `rh.export_completed_option_orders("exports", "option_orders.csv")` | no |

The entry kinds count a `now required` argument item, such as `get_watchlist_by_name`'s `name`,
as `removed argument`: its default was removed.

Caller-decision notes in the last run's script, by script line: none recorded yet.

## Total

Total runs: 0

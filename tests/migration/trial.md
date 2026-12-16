# Migration trial record

A fresh agent, given only the migration guide (`docs/migrating.md`) and a robin_stocks 3.4.0
script (`sample_340.py.txt` in this directory), migrated the script to greenrobin-stocks 4.0.0;
`test_trial.py` runs the migrated script against the unit suite's mocks. This record and the run
archives under `runs/` are how the trial can be checked and rerun.

The trial checks that the guide alone is enough to migrate the sample: every call the sample
makes reaches the mocks as the sample meant, and a call whose rule leaves the decision to the
caller sends nothing. A run checks the guide its prompt held: the lines between `<guide>` and
`</guide>` in the run archive's `prompt.txt`. Comparing them with `docs/migrating.md`, as "Reading
an archive" shows, gives what the guide has changed since; those changes are unchecked until the
next run.

The agent started with no context: it received the guide and the sample as text in one prompt, and
nothing else. It could not reach the repository, an installed package or the web. Means A, the
`claude` CLI run in "Running the trial", enforces this: the agent runs as `claude -p` with no
built-in tool (`--tools ""`), no MCP server (`--strict-mcp-config` with none given), no
customization (`--safe-mode`: no user or project CLAUDE.md, skill, plugin or hook), no stored
session, in a new empty directory outside any repository, and receives the prompt on standard
input. The transcript's `init` event, kept unedited in the run's archive, shows `tools: []`,
`mcp_servers: []`, the working directory and the model. It still lists the CLI's own bundled
skills, agents and plugins, which the agent can't use without tools. Means B, a chat client with
its tools turned off, rests on the client's settings instead, and its run section says so.

## Running the trial

Run N is the next number after the last run section below.

1. Write the prompt to a directory outside the repository, assembled as "Prompt template" says,
   and record its SHA-256:

   ```sh
   run=$(mktemp -d)
   # write $run/prompt.txt
   sha256sum "$run/prompt.txt"
   ```

2. Send the prompt by one of two means, and record the output's SHA-256.

   Means A, with a logged-in `claude` CLI, from a new empty directory outside any repository:

   ```sh
   cd "$(mktemp -d)"
   claude -p --safe-mode --tools "" --strict-mcp-config --no-session-persistence --model sonnet --output-format stream-json --verbose < "$run/prompt.txt" > "$run/transcript.jsonl"
   ```

   Means B, when no logged-in CLI is available: open a new conversation in a chat client with
   tools, web search, file access and memory turned off, send the content of `prompt.txt` as the
   only message, and save the reply's text exactly as given to `$run/reply.txt`. The run section
   then names the client, the model, who ran it and the settings turned off.

3. Build `runs/run-<N>.zip` as "Extraction rule" says, add a "Run N" section with the fields
   run 1 gives (the guide blob is `git hash-object docs/migrating.md`), update the caller-decision
   notes, and run the test:

   ```sh
   uv run pytest tests/migration
   ```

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
checks that its `__main__.py` is the extraction of its reply, that every archive's prompt
holds the sample's bytes, and that every archive's prompt SHA-256, guide blob and output SHA-256
are the ones its run section records.

## Reading an archive

```sh
unzip -l tests/migration/runs/run-<N>.zip
unzip -p tests/migration/runs/run-<N>.zip __main__.py
unzip -p tests/migration/runs/run-<N>.zip prompt.txt
unzip -p tests/migration/runs/run-<N>.zip transcript.jsonl
unzip -p tests/migration/runs/run-<N>.zip prompt.txt | sed '1,/^<guide>$/d;/^<\/guide>$/,$d' | diff - docs/migrating.md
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
| Expect open-order reads to cover 365 days and cancel-all to try every open order | 32 | `rh.cancel_all_stock_orders()` | no |
| Catch exceptions instead of checking for None; Look before sending an order or transfer again; Name the account where the default account isn't the one you mean; removed argument | 36 | `rh.order_buy_market("V", 1, jsonify=True)` | no |
| Pass numbers as str, Decimal or int; Use market_hours for stock orders outside regular hours; renamed argument; removed argument | 39 | `rh.order_buy_limit("F", 2, 11.5, timeInForce="gfd", extendedHours=True)` | no |
| Use market_hours for stock orders outside regular hours; renamed argument | 40 | `rh.order_sell_market("GE", 1, timeInForce="gtc")` | no |
| Decide what to do with a price or quantity off its increment; Pass numbers as str, Decimal or int | 41 | `rh.order_buy_limit("OCGN", 100, 0.38005)` | yes |
| Put the symbol first in single-leg option orders; Pass numbers as str, Decimal or int; removed argument | 43 | `rh.order_buy_option_limit("open", "debit", 1.25, "AMD", 1, "2026-12-18", 150, "call")` | no |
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

Caller-decision notes in the last run's script (run 6), by script line:

- Line 81, for sample line 41 (`rh.order_buy_limit("OCGN", 100, 0.38005)`): the script keeps the
  call with the price as `"0.38005"` and the default time in force, catches the `ValueError` the
  package raises before sending anything, and leaves the comment
  `# Decide: place it at a price on the increment you choose, or don't place it.`

## Run 1

- Means: A
- Model: claude-sonnet-5-5
- Client: claude CLI 2.1.326 (the `init` event's `claude_code_version`)
- Date: 2026-11-18
- Guide blob: `7571cf074b0cd7e4a5b082f09a654a59461a4243`
- Prompt SHA-256: `16ee52e12f2d3c55ba72f9468c17a4f19359b008f0d64f60ca9956e4cef7d8de`
- Output SHA-256: `3f4271ccabff95d03d9558f87fd0ad387eab3a9fe0c62fdfa8fb68e20d8ca95e`
- Init tools: `[]`
- Init mcp_servers: `[]`
- Init cwd: `/tmp/tmp.ZqN0OAZ1PU`
- Outcome: passed: the agent answered in one turn with one python block; the trial test ran the
  script to its end, every request answered, each `no` row's requests sent as the sample meant,
  and no order request for the OCGN caller-decision call.

Run 1 used the means A command as written, in a new directory from `mktemp -d`. The CLI's
stored login had expired, so that one process was given an API key through `ANTHROPIC_API_KEY`
(the `init` event's `apiKeySource`); the key appears nowhere in the transcript.

## Run 2

- Means: A
- Model: claude-sonnet-5-5
- Client: claude CLI 2.1.346 (the `init` event's `claude_code_version`)
- Date: 2026-12-12
- Guide blob: `9f36834e8dcf6b5bd601ec1003c829d747e154b0`
- Prompt SHA-256: `2fcb3393d40c77d19be3c98c0fb850dae10c4275df8b5c6e83835b27b1e52057`
- Output SHA-256: `142ac6973c7019f76eefd0423dbe4d7b71cebc15dc8f8c1df2fa49bc61068a61`
- Init tools: `[]`
- Init mcp_servers: `[]`
- Init cwd: `/tmp/tmp.K6eQJn4C9X`
- Outcome: passed: the agent answered in one turn with one python block; the trial test ran the
  script to its end, every request answered, each `no` row's requests sent as the sample meant,
  and no order request for the OCGN caller-decision call.

Run 2 used the means A command as written, from the new directory above, which was still empty
after the run, with the environment cleared but for what the CLI needs to run and authenticate.
The CLI's stored login had expired. The CLI ran with a new, empty configuration directory, deleted
after the run, so it read no stored login; the call was authenticated by the API endpoint the
environment named, so the `init` event's `apiKeySource` is `none`. No credential is recorded here,
and the transcript holds none.

## Run 3

- Means: A
- Model: claude-sonnet-5-5
- Client: claude CLI 2.1.347 (the `init` event's `claude_code_version`)
- Date: 2026-12-15
- Guide blob: `3d6cd43434dfa23b68620b8a13947c208dd857f5`
- Prompt SHA-256: `a183eb142e332cef6395ef99b94a1411b9ece35af0697a94479e9490b134277a`
- Output SHA-256: `6fe52d1954a98ae048e5031daf2315ea068e612e617b1fb84e2986c95bb7497b`
- Init tools: `[]`
- Init mcp_servers: `[]`
- Init cwd: `/tmp/tmp.RGwC1wewCh`
- Outcome: passed: the agent answered in one turn with one python block; the trial test ran the
  script to its end, every request answered, each `no` row's requests sent as the sample meant,
  and no order request for the OCGN caller-decision call.

Run 3 checks the guide once single-leg option orders took no `credit_or_debit`: the script's
`order_buy_option_limit` call drops the sample's `"debit"`. It used the means A command as
written, from a new empty directory outside any repository, with the prompt template's parts
byte for byte as run 2's. The CLI ran with a new, empty configuration directory, so it read no
stored login, and the `init` event's `apiKeySource` is `none`. No credential is recorded here,
and the transcript holds none.

## Run 4

- Means: A
- Model: claude-sonnet-5-5
- Client: claude CLI 2.1.348 (the `init` event's `claude_code_version`)
- Date: 2026-12-16
- Guide blob: `40a5f6f7c726cd64b0b48f15c495ab62689b8b17`
- Prompt SHA-256: `550260f777742edddb617a942c19fa70204a0215e987f7ae30e833eb7ed9fe98`
- Output SHA-256: `16b1fdf5ec2755f13fc37c7937e171efc4a8661888633151e88d5ecb61274b3b`
- Init tools: `[]`
- Init mcp_servers: `[]`
- Init cwd: `/tmp/tmp.79TedTqErA`
- Outcome: passed: the agent answered in one turn with one python block; the trial test ran the
  script to its end, every request answered, each `no` row's requests sent as the sample meant,
  and no order request for the OCGN caller-decision call.

Run 4 checks the guide as it ships in 4.0.0, after stock orders by dollar amount became
Robinhood's dollar-based orders and the guide's notes on cancels, option orders and crypto amounts
were corrected. It used the means A command as written, from a new empty directory outside any
repository, with the prompt template's parts byte for byte as run 3's. The CLI ran with a new,
empty configuration directory, so it read no stored login, and the `init` event's `apiKeySource`
is `none`. No credential is recorded here, and the transcript holds none.

## Run 5

- Means: A
- Model: claude-sonnet-5-5
- Client: claude CLI 2.1.348 (the `init` event's `claude_code_version`)
- Date: 2026-12-16
- Guide blob: `377ec5dd1b001948b6ad6d5a172a4730cf879c67`
- Prompt SHA-256: `23fa46388787e77acdaf861ec63a3339e9dec9f6c893175023f19f14135b12f9`
- Output SHA-256: `962b09e0505396276c4a23edab3b7fad7cfc5bb2425c5af06d3530db12bbdfe0`
- Init tools: `[]`
- Init mcp_servers: `[]`
- Init cwd: `/tmp/tmp.kOAm7mRclA`
- Outcome: passed: the agent answered in one turn with one python block; the trial test ran the
  script to its end, every request answered, each `no` row's requests sent as the sample meant,
  and no order request for the OCGN caller-decision call.

Run 5 checks the guide once it says what a cancel-all returns when every cancel succeeds. The
agents in runs 3 and 4 kept the sample's `cancelled = rh.cancel_all_stock_orders()` but noted,
outside the script, that the guide didn't say what a successful cancel-all returns, so the
sample's `len(cancelled)` was unverified; run 5's notes raise no such question.
It used the means A command as written, from a new empty directory outside any repository, with
the prompt template's parts byte for byte as run 4's. The CLI ran with a new, empty configuration
directory, so it read no stored login, and the `init` event's `apiKeySource` is `none`. No
credential is recorded here, and the transcript holds none.

## Run 6

- Means: A
- Model: claude-sonnet-5-5
- Client: claude CLI 2.1.348 (the `init` event's `claude_code_version`)
- Date: 2026-12-16
- Guide blob: `b0914ca3dd7a28fa05efeb17f1235bca93073ae5`
- Prompt SHA-256: `92c333555f5af0a9371beadb3cc16ef7dbcaa6265849e64be9880f613948623b`
- Output SHA-256: `46b0a88a5ab1caa1cbd8c340e003e275dcb675377c6ede1889dad9b9447cc60e`
- Init tools: `[]`
- Init mcp_servers: `[]`
- Init cwd: `/tmp/tmp.jZ2b62VFL8`
- Outcome: passed: the agent answered in one turn with one python block; the trial test ran the
  script to its end, every request answered, each `no` row's requests sent as the sample meant,
  and no order request for the OCGN caller-decision call.

Run 6 checks the guide once its historicals section says that one symbol given as a `str` still
returns a list: run 5's agent marked that rule as not applied for a one-symbol call, and run 6's
notes name no rule it couldn't apply. It used the means A command as written, from a new empty
directory outside any repository, with the prompt template's parts byte for byte as run 5's. The
CLI ran with a new, empty configuration directory, so it read no stored login, and the `init`
event's `apiKeySource` is `none`. No credential is recorded here, and the transcript holds none.

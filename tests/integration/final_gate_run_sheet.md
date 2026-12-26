# Final-gate run sheet

How to run the final-gate tool: what to set up, what its screens show, what each step should
answer, and what to do after a stop. The last three sections cover two live-test cases that
`make test-integration` runs and the separate `make drift-check`.

The tool places real orders on the owner's Robinhood account and moves real money: run it only
with the owner present. Each order, each watchlist write, the deposit and the withdrawal show
their exact request on an approval screen first (a deposit or withdrawal the library is
expected to refuse shows its call instead, as the no crypto account check does), the $1
internal transfer shows each of its two requests on a screen of its own, and the refresh after
a real 401 shows the call it makes.
Nothing is sent until the owner types `approve`; any other answer declines that step.
`make check`, `make test` and `make test-integration` never run the tool.

## Before you start

1. Store a login session. The live tests, `make drift-check` and this tool log in only from
   the owner's stored session, and stop when it can't be renewed. To store one, copy
   `.env.example` to `.env`, fill in the account's username and password, and run from the
   checkout root:

   ```text
   python -m tests.integration.setup_session
   ```

   Then approve the login in the Robinhood app, or enter the verification code it asks for.
   `.gitignore` keeps `.env` out of commits.
2. For the `crypto-trading-api` section, save a key file beside the stored session:
   [Keys for the official Crypto Trading API](../../docs/authentication.md#keys-for-the-official-crypto-trading-api)
   says how to create the keys and save the file. Without it, the section skips every step,
   and the live tests' official Crypto Trading API cases check only that Robinhood refuses
   made-up keys.
3. Choose the gate account. The deposit and the withdrawal need exactly one linked, verified
   bank account. The library accepts only the login's default account for a bank deposit or
   withdrawal and refuses any other before sending, so a run that reaches these steps moves $1
   into and out of the default account. With another gate account, each step first checks that
   the library refuses the call naming the gate account, with nothing sent, then sends the
   money on the default account on a screen of its own; declining a step's refusal check skips
   that step's screen too, so that step makes no bank transfer. The withdrawal needs $1 of the
   default account's cash both available for withdrawal and settled. The $1 internal transfer
   needs no bank link. Its gate account, named with `--account`, must be of type `individual`
   with $1 of settled cash. It sends to the login's default account, which must be of type
   `individual`, not deactivated and other than the gate account.

   Before a run that includes the transfers, check where bank transfers land. It isn't verified
   whether Robinhood moves a bank transfer's money through the default account or through the
   account the bank link belongs to. The app doesn't show which brokerage account a linked bank
   account (or the debit card) belongs to, and the link's record that the API sends names none
   of the listed accounts, so neither confirms it. With a link that belongs to another account,
   an IRA included, the money may move into or out of that account. In the app's transfer
   history, confirm that the last bank deposit and withdrawal of a dollar appear under the
   default (individual) account. If they don't, or any such transfer shows under another
   account, leave the transfers out with `--only` and report it. If there is no earlier
   such transfer to check, treat where the money lands as unconfirmed: leave the transfers out
   with `--only`, unless the owner decides otherwise. Each bank transfer's screen repeats the
   warning in a fixed line.
4. Check the account can cover the steps:
   - Each buy needs settled cash that covers the most it can cost, read just before it;
     otherwise it is skipped.
   - The resting sells and the tax-lot sell sell a stock the gate account already holds, so
     the gate buys nothing for them. Each takes the first held position with at least one
     whole share available for sells, not halted, whose stock Robinhood lists as tradable and
     quotes with a bid and an ask, and the tax-lot sell the first such position with an open
     lot that fits: selectable, of a whole number of shares, and no larger than the shares
     available for sells. Without one, they are skipped. A delisted stock doesn't count: hold one
     whole share of a listed, tradable stock on the gate account.
   - On a margin account, the recent day-trade count decides the stock round trips: with 2
     the fractional round trip is held, with 3 or more both are. A cash account runs both.
   - The spread steps (the XSP debit spread and the SPX debit spreads) run only on
     a `margin` account at options level `option_level_3`; on any other account they are
     skipped, and a passing run then leaves `final-gate-passed` where it is. The XSP and SPX
     orders need index options enabled on the account. The option orders other than the SPX
     debit spreads off the tick and at $3.05 each cost at most $100 (`COST_CAP`). Those two
     each need $310 settled when they are reached: Robinhood may re-price the spread at $3.05
     to $3.10, and the off-tick spread, which the library refuses before sending, is checked
     for the same.
     Every single-leg XSP order runs before them. Before each later buy, while an earlier order
     of the run may still hold cash, the tool waits up to 60 seconds (`RELEASE_SECONDS`) for the
     gate account's held cash to fall back. Start a full run with about $415 settled: the
     off-tick spread comes right after the on-tick control, which may still hold up to $100,
     and the round trips and the $1 transfers before the spreads spend a few dollars. With
     less, a spread is skipped as `settled cash short`.
   - Accepted risk: the tool never confirms that Robinhood has released a hold before it sends.
     It waits up to 60 seconds for the held cash to fall back, then takes the step's usual
     settled-cash check. With about $415 settled, the off-tick spread's check is covered even
     if the on-tick control's hold outlasts that wait, and the off-tick spread sends nothing,
     so it leaves no hold: the XSP debit spread after it is covered even if the control's hold
     is still there. One step stays exposed: the spread at $3.05. When the XSP spread's cash
     check read the account, the $3.05 spread waits only for a hold the XSP spread leaves,
     measured from the held cash that check read, so a control hold that outlasted the
     off-tick spread's wait isn't waited for again. If a hold outlasts the wait, or Robinhood's
     figures don't show it, the step may be refused, or skipped as `settled cash short`.
     Nothing unintended is sent: run the option orders again (`--only option-orders`).
5. Start in regular hours. The extended session spans the regular one, so every session a run
   needs is then open. A step reached outside its session is skipped, apart from a round-trip
   sell, which stops the run.
6. Check that Robinhood's portfolio performance chart, which `get_historical_portfolio`
   reads, answers:

   ```text
   make test-integration ARGS='tests/integration/test_live.py -k get_historical_portfolio'
   ```

   It answered when the read passes with the line `get_historical_portfolio: fields <names>`,
   followed by `get_historical_portfolio: points <N>; <field> <count>, …`, how many of the
   points hold each point field. A failure prints
   `get_historical_portfolio: <exception type> <status>` instead. The case also fails by
   itself, with `no status`: `NoPointsError` when the history has no points,
   `PointFieldMissingError` when fewer points hold a point field than there are points,
   `SpanNotListedError` when the chart's span list doesn't list `week`, and `PointOrderError`
   when the timestamps don't strictly increase.
7. <!-- copy rerun-transfers -->
   On a re-run after a transfer was sent, decline its screen, or leave the transfers out with
   `--only`. With a gate account other than the default, declining a bank transfer's refusal
   check also skips its `(default account)` row, so that step makes no bank
   transfer.<!-- end copy --> The confirmation screen lists the $1 bank and internal transfers
   made today.
   As of December 2026,
   [Robinhood's help article on transfers between accounts](https://robinhood.com/us/en/support/articles/internal-assets-transfer/)
   allows 10 internal transfers a day (`INTERNAL_TRANSFERS_A_DAY`); with none left and a second account to send to, the run stops
   at the account reads before any order. Which day Robinhood counts by is unconfirmed, so the
   tool counts the New York day generously ([The confirmation screen](#the-confirmation-screen)).

A run places orders only in the sections its changes reach since the last passing run:
[Which sections a run runs](#which-sections-a-run-runs) says how they are chosen.

## Start the run

From the checkout root, in a terminal (the tool stops at its confirmation screen, before any
order, when its input isn't a terminal):

```text
python -m tests.integration.final_gate [--account NUMBER]
```

For the crypto section alone, run
`python -m tests.integration.final_gate --only crypto [--account NUMBER]`
(see [The crypto gates](#the-crypto-gates)). `--help` lists the options, and
[Options](#options) describes them. When the stored session can't be renewed, the tool stops
before any read and names the setup command to run.

The run reads the account, shows the confirmation screen, then runs the steps in the order of
[Steps](#steps), each order with its own approval screen.

### The confirmation screen

After the account reads, before any order, one screen shows what the run will act on:

```text
----- confirmation screen -----
gate account: <type>, <options level>, {id}, named by --account
day trades: <n>
changes since: <base>
section <section>: <why it was chosen>
section reads: always
<role>: <instrument> (<why it is traded>)
left out by --only: <sections>
$1 internal transfer to: A<n> (<why that account>)
$1 bank transfers in: A<n> (the listing's default); which account the money moves through isn't verified
today's $1 transfers: <direction> <state>, internal <state>, A<n> to A<n>, ...
round-trip budget: <n> stock round trips
the planned figures below are read now: each step reads and prices again before its own screen
planned <step>: price <price>, cash need <amount>
planned <step>: price <price>, cash need none
planned <step>: <reason>
type approve to go on; anything else stops the run with nothing sent
----- end of confirmation screen -----
```

The gate account line names the account's options level in effect (`no options level` when
its record gives none), and ends `the listing's default` when `--account` didn't name it. A chosen
section shows the paths that chose it, or `--only`. The `left out by --only` line shows only
when `--only` left out a section the changes chose, and the transfers line only when a $1
transfer was made today.

When the transfers section runs, `$1 internal transfer to:` names the account the $1 internal
transfer sends to by its listing label, `A<n>`: the account's place in the login's account
listing, counting from `A0`. It is always the login's default account, the one the listing
marks `is_default`, when that account isn't the gate account, is of type
`individual` and isn't deactivated; so a run that sends it names its gate account with
`--account`. Otherwise the line reads `none (<reason>)`: `the gate account isn't individual`
(the library refuses such a sender), `no single default account`, `the default account is the
gate account`, `the default account isn't individual` or `the default account is deactivated`.

When the transfers section runs, `$1 bank transfers in:` names the default account, which the
deposit and the withdrawal move money in: `the gate account (the listing's default)` when the
gate account is the default, else the default's listing label. It reads
`none (no single default account)` when Robinhood marks no single default, or
`none (default account has no number)`. Whatever it names, it ends by saying which account the
money moves through isn't verified.

The transfers line lists the day's $1 bank transfers by direction and state, then its $1
internal transfers by state and the two accounts' labels (`unlisted` for an account the listing
doesn't hold). The day is the New York day the run falls in, counted generously: from 04:00 UTC
on that date for 25 hours. When the bank transfers or the transfer history can't be read, the
line reads `not read, <exception type>, status <n>`; with a second account to send the internal
transfer to, a failed history read stops the run at the account reads instead.

The `round-trip budget` line shows when the stock orders run: how many stock round trips the
day-trade count allows without a fourth day trade. Under the note line, each step of the chosen
sections that places an order has a `planned` line, in [Steps](#steps) order; the product order
step has one line per product, named `product order (<product>)`. The price is the one the
order would send, or `none` for an order that carries no price, such as a round trip's market
orders or the trailing-stop sell. The cash need is the most the order can cost, or `none` for a
sell; for the crypto API stop-loss buy, which no price caps once triggered, it is the cost at
the stop. These figures are planned: each step reads and prices again before its own screen, and
that screen shows what is sent. A step whose figures can't be worked out shows why, as its skip
line would: `<what> not read, <error kind>` for a failed read, such as
`stock quote not read, RequestRefusedError, status 404`, and `held` for a round trip past the
budget. Such a line stops nothing. The transfers and the watchlist writes have no `planned` line.

Check before typing `approve`:

- The gate account is the one you meant.
- Each role's pick. The pick thresholds were set without a real chain's prices: answer
  anything but `approve` if a pick looks wrong.
  [How the tool picks instruments](#how-the-tool-picks-instruments) gives the rules. A role no
  contract meets shows `none` with the reason, and the steps that need it are skipped.
- Today's $1 transfers. <!-- copy rerun-transfers -->On a re-run after a transfer was sent,
  decline its screen, or leave the transfers out with `--only`. With a gate account other than
  the default, declining a bank transfer's refusal check also skips its `(default account)`
  row, so that step makes no bank transfer.<!-- end copy -->
- The `$1 internal transfer to: A<n>` line, when the transfers section runs: the $1 goes to the
  login's default account, the one the listing marks `is_default`. Check that it is the account
  you mean the $1 to reach.
- The legs of the SPX debit spread at $3.05, when the option orders run; the spread off the tick
  is called on the same legs, and the library refuses it before sending. The spread at $3.05
  may hold up to $310 (`SCHEDULE_COST_CAP`) if Robinhood re-prices it to $3.10, and the off-tick
  spread's cash check takes the same figure (`OFF_TICK_COST_CAP`): the two steps above $100,
  and a full run needs about $415 settled.
- The `planned` cash needs. A step whose cash need the gate account's settled cash doesn't
  cover is skipped at its turn (a crypto API order checks the official API account's buying
  power instead), so compare the largest with what the account holds.

Any answer but `approve` stops the run with nothing sent.

### Approval screens

Each order, watchlist write and transfer shows its request before it is sent:

```text
----- approval screen -----
step: <step>
account type: <cash or margin>
request: <METHOD> <URL>
body: <body as sent>
to: A<n> (<why that account>)
most it can cost: <amount>
it is cancelled at once after it rests
type approve to send it; anything else declines it
----- end of approval screen -----
```

- `to: A<n> (<why that account>)` shows on the internal transfer's screens only.
- The gate account's number shows as `{id}`, and any other account number of the login as its
  listing label in braces, such as `{A2}`, on the screens and in a reason line. The crypto API
  raw v2 limit buy's screen and reason line show the official API account's number, in its
  request's query, as `{API}`, whether written as is or percent-encoded. No header is shown.
- A crypto API order is signed again the moment `approve` is typed, so a slow answer doesn't
  age the timestamp Robinhood checks; its method, URL and body are those the screen shows.
- `most it can cost` shows on a buy, apart from the crypto API stop-loss buys. On a spread it
  counts the net price raised to the tick Robinhood may re-price it to, and the larger of the
  two legs' multipliers.
- `it is cancelled at once after it rests` shows on a resting order, apart from the crypto API
  limit buy, whose screen reads `it rests until the crypto API cancel step cancels it`, and the
  spreads, whose screens read `it is held for 30 seconds after it rests, then cancelled`.
- A round trip shows two screens: the buy's, then the sell's.
- Anything typed before a screen appears is dropped, so type `approve` after reading it: a
  paste of two approvals answers only the screen shown, and the next screen waits for its own.
  A Windows terminal can't drop it, so there the run stops before its first screen; run the
  tool on Linux or macOS.
- Some steps show a call in place of a request: the refresh after a real 401 names the call it
  makes, and the no crypto account check, and the deposit and the withdrawal with a gate
  account other than the default, show the call and
  `the library is expected to raise before sending: it builds no request`.
- Each step's `Safeguard` below says what its screen should show, such as a limit at most half
  the bid. Decline a screen that doesn't match.

A declined step sends nothing, its step line reads `<step>: declined`, and the run goes on.

## The crypto gates

The gates run in this order:

1. At a gate with the owner present, before the owner opens a crypto account, a
   crypto-section-alone run (`--only crypto`) gives the no crypto account check (#90: a crypto
   order with no crypto account raises before anything is sent) its live proof: the step line
   reads `no crypto account check: raised before sending`.
2. Then the owner opens the crypto account. With none yet, the app may ask for its Crypto
   Customer Agreement at the start of a first crypto buy.
3. Then the full final gate runs, once the crypto account exists. Its crypto section finds the
   account and places the crypto orders.

Only the step line `no crypto account check: raised before sending` proves #90 live.
`no crypto account check: not applicable, crypto account exists` means a crypto account
exists, so the check doesn't apply. After any other outcome, a decline, a skip or a stop
included, and after a run that prints no `no crypto account check` line, that proof is still
owed: don't open the crypto account until a later crypto-section-alone run proves it. The
tool keeps nothing between runs: it runs the check whenever there is no crypto account, and
the check sends no request.

A run goes through the crypto section only when its changes reach it or `--only` names it.
`--only` replaces the changes' choice, so a gate that needs the crypto section beside others
names each, as in `--only crypto --only stock-orders`.

If the owner decides waiting for the account isn't possible, the full gate can run without
it. Its crypto section then runs the no crypto account check and records the crypto orders as
`parked`, and a later crypto-section-alone run places them once the account exists.

## Steps

In run order. A step line reads `<step>: <outcome>`. A step the run's sections leave out
doesn't run.

A step with an approval screen reads `declined` when its screen is declined, and an order
step interrupted before its approval reads `not sent, interrupted before its approval`. An
order step is skipped, with nothing sent, as `skipped, settled cash short` when settled cash
doesn't cover it, `skipped, outside its session` when reached outside its session, and
`skipped, no quote` or `skipped, too near the market` when the far-price rule finds no price;
an option or product order costing over `COST_CAP` as `skipped, costs more than $100`, and an
XSP order or spread as `skipped, round trip unfinished or order open` while an order of the
run is open or a round trip unfinished. Each step's answer below names the ones it adds to.

Before a buy's cash check, while an order the run sent and cancelled may still hold cash, the
tool prints `waiting up to 60 seconds for the gate account's held cash to fall back` when the
gate account still shows more cash held for orders than before that order. It re-reads the
account for up to 60 seconds (`RELEASE_SECONDS`), then the step goes on. If the held cash isn't
back by then, it prints `held cash not back to its level from before the earlier order after 60
seconds; the step's checks go on`, and the step takes its checks as usual: a refusal or a
`settled cash short` that follows may come from that hold, so run that section again. A failed
read while it waits skips the step as `skipped, gate account not read, <exception type>, status
<n>`. Neither line is a step line.

Each resting order is placed at least 50% from the market and cancelled at once, except the
crypto API limit buy, which rests until the `crypto API cancel` step, and the spreads, which
are cancelled after a hold ([Spread lines](#spread-lines)); each cancel is confirmed before the
run goes on. Before the cancel the tool re-reads the order: one that filled
meanwhile stops the run as a round trip unfinished, to sell back. What each cancel answered is
printed before the step's line as `cancel reply of <step>: <shape>`: `none` for no body or
`{}`, or the model and its field names, such as `StockOrder, fields id, state, ...`, never a
value.

A read an order step needs that fails, such as the market hours, a quote, the held positions
or a product's account, skips the step as `skipped, <read> not read, <exception type>, status
<n>`. Wherever a line names an exception type and its status, an `UnexpectedResponseError`
adds the library's fixed reason after them, such as `the body isn't JSON`, and an
`UnreadableFieldError` the model, the field's path and the kind of value expected, such as
`CryptoOrder.price: expected a decimal number`; neither shows a value from the answer. The
read-only option checks place nothing and show no approval screen. <!-- copy xsp-open-order -->Each
XSP order is placed only when no order of the run is still open and every round trip is sold
back.<!-- end copy -->

- account reads — the gate account's type, options level and recent day-trade count, read
  before any order.
  - Purpose: the library reads the gate account's type, options level and recent day-trade
    count, which decide the steps after it: the type and the day-trade count (equity and option
    day trades together) the round trips, and the type and options level the spread steps.
  - Safeguard: the run stops before any order on an account or day-trade read that fails, a
    type that is neither `cash` nor `margin`, an `--account` the listing doesn't hold, or no
    single default account. In a full run it also stops on an `--xsp-option-id` contract that
    isn't on XSP, and, on a `margin` account at `option_level_3`, on an `--xsp-spread-option-id`
    contract that isn't. When the transfers section runs and the login has a second account
    to send the internal transfer to, it also stops on a transfer history read that fails and
    when no internal transfer is left today (`stopped at account reads: no internal transfer
    left today`).
  - Session: none.
  - Expected answer: `account reads: <type>, <options level>, <count> day trades`, for
    example `account reads: margin, option_level_3, 0 day trades`, with `no options level` when
    the account record gives none.
- refresh after a real 401 — one `load_user_profile` read sent with the access token replaced,
  in memory only, by a made-up one, so Robinhood answers it 401.
  - Purpose: the library renews the session after a real 401: its refresh grant goes out with
    no `Authorization`, and the read is sent again with the renewed token.
  - Safeguard: its own approval screen names the call. While it runs, the gate refuses every
    request but a GET and the session's refresh. A read that fails otherwise, or is answered
    with the made-up token, puts the session back as it was. It runs first, right after the
    confirmation, so a refused refresh stops the run before any order.
  - Session: none.
  - Expected answer: `refresh after a real 401: renewed after the 401, pair rotated, read
    answered`, or `refresh after a real 401: renewed after the 401, refresh token kept, read
    answered` when Robinhood kept the refresh token; the renewed pair is now the stored session.
    - `refresh after a real 401: refresh refused, <exception type>, status <n>, body keys
      <names>` (the body's key names only when Robinhood answered with a JSON object): the run
      stops with the setup instruction. Run `python -m tests.integration.setup_session` with
      the owner present to approve the login, then re-run. `refresh refused, no cause` means
      Robinhood answered the refresh with success but without both tokens.
    - `read answered with the broken token, no renewal`, or `failed, <exception type>, status
      <n>`: the run fails with `failed: refresh after a real 401`. Record it; it is the
      answer.
    - `skipped, no stored session to renew`: the session has no refresh or device token.
- limit buy — one share of `--stock`, a buy limit far below the market.
  - Purpose: Robinhood rests a stock limit buy far below the market and confirms its cancel.
  - Safeguard: the limit is at most half the bid, on the stock's tick; settled cash covers it;
    cancelled at once.
  - Session: none (good for the day, the library's default; outside regular hours the order
    waits for the next open).
  - Expected answer: `limit buy: rested, cancel confirmed`.
- limit buy with trailing zeros — the limit buy once more, its price sent as a `str` with two
  zero places past its band (`0.213400` for `0.2134`, `10.0500` for `10.05`).
  - Purpose: whether Robinhood takes a price written with more places than its band, which the
    library sends as written. No recorded live order has tried it.
  - Safeguard: as the limit buy's, at the same price.
  - Session: none.
  - Expected answer: `limit buy with trailing zeros: rested, cancel confirmed`, Robinhood
    taking the form. A refusal is the answer, not a stop:
    `limit buy with trailing zeros: rejected, RequestRefusedError, status <n>` and its reason
    line, after which the run goes on. Record which; nothing is retried.
- limit sell — one whole share of a held position, a sell limit far above the market.
  - Purpose: Robinhood rests a stock limit sell far above the market and confirms its cancel,
    the gate buying nothing for it.
  - Safeguard: the limit is at least one and a half times the ask read in this step; it sells
    the first held position [Before you start](#before-you-start) item 4 describes; cancelled
    at once.
  - Session: none.
  - Expected answer: `limit sell: rested, cancel confirmed`, or `limit sell: skipped, no held
    position fits (<n> with a whole share available for sells, none kept)`.
- stop-loss sell — one whole share of a held position, a stop far below the market.
  - Purpose: Robinhood rests a stop-loss sell far below the market and confirms its cancel,
    the gate buying nothing for it.
  - Safeguard: the stop is at most half the bid read in this step; it sells the position the
    limit sell's safeguard describes; cancelled at once.
  - Session: none.
  - Expected answer: `stop-loss sell: rested, cancel confirmed`, or `stop-loss sell: skipped,
    no held position fits (<n> with a whole share available for sells, none kept)`.
- stop-limit buy — one share of `--stock`, its stop and limit equal, far above the market.
  - Purpose: Robinhood rests a stop-limit buy whose stop and limit are equal, far above the
    market, and confirms its cancel. This is #47's fix: under 3.4.16 the stop-limit buy was
    rejected ("Invalid limit order.") because the library added the market-buy collar.
  - Safeguard: the stop is at least one and a half times the ask; settled cash covers the
    limit; cancelled at once.
  - Session: none.
  - Expected answer: `stop-limit buy: rested, cancel confirmed`.
- trailing-stop sell — one whole share of a held position, a 50% trailing stop.
  - Purpose: Robinhood rests a 50% trailing-stop sell and confirms its cancel.
  - Safeguard: the trail is 50%; it sells the position the limit sell's safeguard describes;
    cancelled at once.
  - Session: none.
  - Expected answer: `trailing-stop sell: rested, cancel confirmed`, or `trailing-stop sell:
    skipped, no held position fits (<n> with a whole share available for sells, none kept)`.
- extended-hours limit buy — one share of `--stock`, a buy limit far below the market, for
  extended hours.
  - Purpose: Robinhood rests a limit buy sent for extended hours and confirms its cancel. This
    is #46's fix: under 3.4.16 the extended-hours limit buy was rejected ("Extended hours and
    market hours mismatch.").
  - Safeguard: the limit is at most half the bid; settled cash covers it; cancelled at once.
  - Session: extended hours.
  - Expected answer: `extended-hours limit buy: rested, cancel confirmed`; outside the
    extended session, `extended-hours limit buy: skipped, outside its session`.
- tax-lot limit sell — one open lot of a held position, through `order_sell_tax_lot`.
  - Purpose: Robinhood rests a limit sell of a chosen open lot and confirms its cancel: the
    live proof of #73, selling the open lots chosen. It is not a round trip and adds no day
    trade.
  - Safeguard: the limit is at least one and a half times the ask read in this step; it sells
    a lot of the first position the limit sell's safeguard describes that has a selectable open
    lot whose quantity is a whole number of shares, since a limit order takes whole shares, and
    no more than the shares available for sells, so the gate buys nothing for it; cancelled at
    once.
  - Session: none.
  - Expected answer: `tax-lot limit sell: rested, cancel confirmed`, or
    `tax-lot limit sell: skipped, no open lot (the chosen-lot sell of #73 stays proven offline)`.
- option market data batches — every XSP option of the `--xsp-option-id` contract's
  expiration and type, with its market data, through `find_options_by_expiration`.
  - Purpose: Robinhood answers the library's batched option market data reads, at most
    `MARKET_DATA_BATCH` options a request, for more options than one batch holds.
  - Safeguard: read-only, GETs only. The line holds counts only.
  - Session: none.
  - Expected answer: `option market data batches: <n> options in <b> market-data requests`,
    with `n` above the batch size. `b` is computed from `n` (`n` divided by the batch size,
    rounded up), not counted, so the line shows only that the batched read answered. When `n`
    fits in one batch, the line ends `, batch size not crossed` and the batching stays proven
    offline. A read that fails prints `failed, <exception type>, status <n>` and the run goes
    on; when Robinhood doesn't know the symbol, `option market data batches: symbol unknown`,
    and when the symbol has no tradable option chain, `option market data batches: no tradable
    chain`. Without the contract's expiration, strike, or a type of `call` or `put` in its
    record, `skipped, XSP option's contract incomplete`.
- option finder by strike and type — the XSP options of the contract's strike and type,
  through `find_options_by_strike`.
  - Purpose: every option the finder returns has the strike and type asked.
  - Safeguard: read-only, GETs only. The line holds counts only.
  - Session: none.
  - Expected answer: `option finder by strike and type: <n> options, 0 off the strike or type`.
    Any other count off is a finding to report. A read that fails prints
    `failed, <exception type>, status <n>` and the run goes on; when Robinhood doesn't know the
    symbol, `option finder by strike and type: symbol unknown`, and when the symbol has no
    tradable option chain, `option finder by strike and type: no tradable chain`. Without the
    contract's expiration, strike, or a type of `call` or `put` in its record, `skipped, XSP
    option's contract incomplete`.
- index chain — the XSP chain, through `get_chains("XSP")`, which reads the index's
  `indexes/` record and then each chain it lists.
  - Purpose: the library looks up an index's option chain live: `get_chains("XSP")` answers
    with the XSP chain and its expiration dates.
  - Safeguard: read-only, GETs only. The line holds the chain's symbol and a count only.
  - Session: none.
  - Expected answer: `index chain: XSP chain, <n> expiration dates`. A read that fails prints
    `failed, <exception type>, status <n>` and the run goes on. Without the contract's
    expiration, strike, or a type of `call` or `put` in its record,
    `skipped, XSP option's contract incomplete`.
- option orders account filter — `options/orders/` read twice with a raw GET, its
  `account_numbers` blank and then naming the gate account and one other account of the login
  joined by a comma, then the gate account's option order history through
  `get_all_option_orders`.
  - Purpose: how Robinhood reads the `account_numbers` filter the option order POST and the
    order list send: whether it filters by account, returns every account's orders or refuses.
    The history read shows whether every id the order model holds to the UUID form is one: one
    that isn't raises `UnreadableFieldError`.
  - Safeguard: read-only, GETs only; it places nothing. The line holds counts and statuses
    only, never an account number. Each part is read even when another fails.
  - Session: none.
  - Expected answer: `option orders account filter: blank: <n> orders of <k> accounts; two
    named: <n> orders of <k> accounts, <m> of other accounts; history: <n> orders`, a raw
    read's counts from its answer's first page, and the history counts only the gate account's
    orders. A refused read shows `refused, status <n>` in
    its place, a part that failed otherwise `<exception type>, <status>`, and with one
    account the second part reads `skipped, fewer than two accounts`.
- equity option limit buy — one contract of `--option-id`, a buy limit far below the market.
  - Purpose: Robinhood rests an equity option limit buy far below the market and confirms its
    cancel.
  - Safeguard: the limit is at most half the bid, on the contract's tick; the limit times the
    multiplier (100 when Robinhood reports none), from quotes read again just before the order,
    is at most $100 (`COST_CAP`), else `skipped, costs more than $100`, and settled cash covers
    it; cancelled at once. Each XSP order checks its cost the same way.
  - Session: regular hours.
  - Expected answer: `equity option limit buy: rested, cancel confirmed`; without a bid,
    `skipped, no quote`, and with half the bid under the smallest tick,
    `skipped, too near the market`. When no contract met the pick rule,
    `skipped, no usable contract: <reason>`, as each XSP step and read-only option check
    that needs the XSP option is.
- penny round trip — a market buy of one share of `--stock`, then a market sell of what filled.
  - Purpose: Robinhood fills a market buy of one share and the market sell of what filled: the
    first filled round trip.
  - Safeguard: settled cash covers the market-buy collar; the buy must fill within its wait;
    the sell sells exactly the filled quantity; on a margin account with 3 or more recent day
    trades it is held.
  - Session: regular hours. A sell reached outside it stops the run, the round trip unfinished.
  - Expected answer: `penny round trip: filled`, or `penny round trip: held`.
- fractional round trip — a $1 buy of `--fractional-stock` by dollar amount, then a sell of
  the quantity it filled.
  - Purpose: Robinhood fills a $1 buy by dollar amount, sent as Robinhood's dollar-based order,
    which Robinhood sizes, and the sell of the quantity it filled. This is #44's fix: under
    3.4.16 the $1 fractional buy was rejected ("Fractional orders must be at least $1.") because
    the quantity was rounded down, and Robinhood checks that minimum at the bid, so a quantity
    sized from the ask is refused too.
  - Safeguard: the buy's screen shows `dollar_based_amount` `{"amount": "1", "currency_code":
    "USD"}`, `type` `market` and no `quantity` or `price`; settled cash covers $1 plus one
    quantity step at the ask, whichever way Robinhood rounds the quantity; the buy must fill
    within its wait; the sell sells exactly the filled quantity; on a margin account with 2 or
    more recent day trades it is held.
  - Session: regular hours. A sell reached outside it stops the run, the round trip unfinished.
  - Expected answer: `fractional round trip: filled`, or `fractional round trip: held`.
- no crypto account check — the crypto section's first step, run when the login has no crypto
  account.
  - Purpose: a crypto order without a crypto account raises before sending (#90). Under 3.4.16
    such orders were rejected ("account_id ... may not be null").
  - Safeguard: one crypto limit buy of `--crypto-pair` through every safeguard (at most half
    the bid, settled cash), its screen showing the call, since the fixed library builds no
    request. The gate refuses any order request in this step, so an unfixed library's order is
    not sent; anything other than the no-crypto-account error stops the run.
  - Session: none.
  - Expected answer: `no crypto account check: raised before sending` without a crypto account,
    the only live proof that it raises before sending;
    `no crypto account check: not applicable, crypto account exists` with one. Any other outcome,
    or a run with no `no crypto account check` line, leaves that proof owed
    ([The crypto gates](#the-crypto-gates)). When the crypto account read fails, the line reads
    `no crypto account check: skipped, crypto account not read, <exception type>, status <n>`,
    and both crypto orders skip with the same reason.
- crypto limit buy — a crypto limit buy of `--crypto-pair`, far below the market.
  - Purpose: Robinhood rests a crypto limit buy far below the market and confirms its
    cancel.
  - Safeguard: the limit is at most half the bid; settled cash of the gate account covers it;
    cancelled at once. Without a crypto account nothing is sent.
  - Session: none.
  - Expected answer: `crypto limit buy: rested, cancel confirmed` with a crypto account;
    `crypto limit buy: parked` without one; when the crypto account read fails, skipped with the
    no crypto account check's reason.
- crypto round trip — a $1 crypto buy of `--crypto-pair` by price, then a sale of the quantity
  it filled.
  - Purpose: Robinhood fills a $1 crypto buy by price and the sale of the quantity it filled.
  - Safeguard: the buy's body sends a `price` of the ask plus 1% (Robinhood's collar on a
    crypto market buy) and a `quantity` of $1 at the ask, rounded up to the pair's quantity
    step. `most it can cost`, which settled cash must cover, is that quantity at that price
    worked out from the ask the tool reads before the buy: up to about 1% over $1 plus one
    quantity step. The library reads the quote again for the order, so the body's `price`
    times its `quantity` can differ from `most it can cost` by the quote's move between the
    two reads. The buy must fill within its wait; the sale sells exactly the filled quantity.
    Without a crypto account nothing is sent.
  - Session: none.
  - Expected answer: `crypto round trip: filled` with a crypto account;
    `crypto round trip: parked` without one; when the crypto account read fails, skipped with the
    no crypto account check's reason.
- crypto API limit buy — `order_crypto_api_limit`: a v1 limit buy of the pair's
  `min_order_size`, the pair being `--crypto-pair` quoted in USD, sent with no
  `time_in_force`. This step loads the key file from beside the stored session.
  - Purpose: v1 takes a limit order sent with no `time_in_force` and its numbers as decimal
    strings, and the step settles which `time_in_force` its answer reports by default.
  - Safeguard: the limit is at most half the bid (the bid with the sell spread), on the pair's
    `quote_increment`; the crypto account's buying power covers the most it can cost; its
    approval screen shows the POST and its body, and says the order rests until the `crypto
    API cancel` step cancels it. The order counts as still open from the approval until a read
    finds it cancelled, failed or filled. One answered or read back filled stops the run as a
    round trip unfinished, to sell back; partly filled, it is listed both ways; and one read
    back cancelled or failed with a quantity filled, its own cancel's read included, stops the
    run as a round trip unfinished.
  - Session: none.
  - Expected answer: `crypto API limit buy: resting, time in force answered: <word>` (`none`
    when the answer gives none). A refusal prints its reason line and leaves the step's
    question open, and the steps on the resting order read `skipped, no order resting`. For
    the whole section:
    - Without a key file, every step reads `skipped, no key file`, and the run closes with
      `every order step skipped in crypto-trading-api`.
    - A file the library can't load: `skipped, key file not loaded, <exception type>, no
      status`.
    - Buying power that doesn't cover the most an order can cost, or a stop-loss buy at its
      stop: `skipped, crypto buying power short`, with nothing sent.
    - An order that sent nothing, because the library raised before its approval screen or its
      approved send never connected: `skipped, order not sent, <exception type>, no status`
      (`status <n>` for a refused read). The passing tag stays where it is.
    - Any other failure after an order's approval: the step's `rejected` line and Robinhood's
      reason line, when it answered, then `stopped at <step>: may have been placed, <exception
      type>, status <n>`, the order listed still open.
- crypto API duplicate client order id — the same limit buy again, with the resting order's
  `client_order_id`.
  - Purpose: whether v1 refuses a second order with a `client_order_id` already used.
  - Safeguard: its approval screen; skipped without a resting order. Before it is sent, the
    resting order's price is checked against the market read again and the buying power read
    again: it is skipped, with nothing sent, when the price is too near the market or the
    buying power no longer covers it. A second order v1 accepts is cancelled at once and read
    back.
  - Session: none.
  - Expected answer: `crypto API duplicate client order id: rejected, <exception type>, status
    <n>` and its reason line: the refusal is the answer
    ([Limitations](../examples/pages/limitations.md#the-official-crypto-trading-api) records a
    live run's). `accepted as a second order; cancelled, reply <shape>; read back canceled`
    means v1 placed a second order;
    `accepted, answered with the first order` means it answered with the resting one. A 409,
    which may answer a request Robinhood took, isn't taken as the refusal: it stops the run
    with the order listed still open, though a reused client order id could well be answered
    so. Cancel it in the app if one rests, and report the line.
- crypto API state filter reads — the order list read with `state` set to `open`, then to
  `partially_filled`, and once unfiltered.
  - Purpose: whether v2's `state` filter returns the resting order, and how many listed orders
    carry its `client_order_id`.
  - Safeguard: reads only; skipped without a resting order.
  - Session: none.
  - Expected answer: `crypto API state filter reads: open: lists it; partially_filled:
    doesn't list it; orders with its client order id: 1`, each part saying what Robinhood
    answered; a read that failed reads `failed, <exception type>, status <n>`.
- crypto API cancel — `cancel_crypto_api_order` of the resting limit buy, then reads of it
  until it is cancelled.
  - Purpose: `cancel_crypto_api_order` cancels the resting limit buy and a read finds it
    cancelled; the line names the shape of the cancel's reply.
  - Safeguard: the order is read first and cancelled only while `open`; the cancel's reply is
    named by its content type and, for JSON, its keys, never its text.
  - Session: none.
  - Expected answer: `crypto API cancel: cancelled, reply application/json, status 200; read
    back canceled`: the v2 cancel answers a JSON string, which the line names by its content
    type. The reply reads `none, status <n>` with no body, `JSON, keys <names>, status <n>` for
    a JSON object and `text/plain, status <n>` for text. A failed cancel, an order found
    filled, or one still open after a minute stops the run with
    `still open: crypto API limit buy`.
- crypto API stop-loss buy gtc — `order_crypto_api_stop_loss`: a stop-loss buy of the pair's
  `min_order_size` with `time_in_force` `gtc`, cancelled at once.
  - Purpose: whether v1 takes `gtc` on a stop order.
  - Safeguard: the stop is at least one and a half times the ask (the ask with the buy spread),
    on the pair's `quote_increment`; the crypto account's buying power covers the order at its
    stop. Triggered, it would be a market buy, so its approval screen shows no most it can
    cost. Decline its screen to leave this time in force unchecked.
  - Session: none.
  - Expected answer: `crypto API stop-loss buy gtc: rested, cancel confirmed, reply <shape>;
    time in force answered: gtc`. A refusal prints its reason line and is the answer.
- crypto API stop-loss buy gfd — as the `gtc` stop, with `gfd`.
  - Purpose: whether v1 takes `gfd` on a stop order.
  - Safeguard: as the `gtc` stop.
  - Session: none.
  - Expected answer: `crypto API stop-loss buy gfd: rested, cancel confirmed, reply <shape>;
    time in force answered: gfd`, or a refusal and its reason line.
- crypto API stop-loss buy gfw — as the `gtc` stop, with `gfw`.
  - Purpose: whether v1 takes `gfw` on a stop order.
  - Safeguard: as the `gtc` stop.
  - Session: none.
  - Expected answer: `crypto API stop-loss buy gfw: rested, cancel confirmed, reply <shape>;
    time in force answered: gfw`, or a refusal and its reason line.
- crypto API stop-loss buy gfm — as the `gtc` stop, with `gfm`.
  - Purpose: whether v1 takes `gfm` on a stop order.
  - Safeguard: as the `gtc` stop.
  - Session: none.
  - Expected answer: `crypto API stop-loss buy gfm: rested, cancel confirmed, reply <shape>;
    time in force answered: gfm`, or a refusal and its reason line.
- crypto API raw v2 limit buy — `post_crypto_api_raw`: a v2 limit buy of the pair's
  `min_order_size` with `time_in_force` `gtc`, sent to `/api/v2/crypto/trading/orders/` with the
  account's `account_number` in the query, then cancelled at once through `post_crypto_api_raw`
  on v2's cancel path.
  - Purpose: v2 places and cancels an order sent through the library's raw POST, with its
    numbers as decimal strings, and the library's order reads find an order v2 placed.
  - Safeguard: the limit is at most half the bid (the bid with the sell spread), on the pair's
    `quote_increment`; the crypto account's buying power covers the most it can cost. It rests
    alone, after the section's other orders are cancelled, so it needs no buying power beyond the
    crypto API limit buy's. Its approval screen shows the POST and its body, the account number as
    `{API}`, and says it is cancelled at once. The order is read by id before its cancel, and,
    unlike the other crypto API orders, cancelled unless that read finds it cancelled, failed or
    filled: also when v2 answered it in another state, the read failed or it read in another state,
    since neither v2's first state nor the order reads' view of a v2 order has been checked live. It
    counts as still open from the approval until a read finds it cancelled, failed or filled. A
    refusal doesn't take it off: what v2's 4xx means hasn't been checked live either, so a refused
    order may still have been placed. One found filled, or cancelled or failed with a quantity
    filled, stops the run as a round trip unfinished, as the crypto API limit buy's does. A v2
    order is routed to partner exchanges and pays the account's fee-tier fee only if it fills; the
    most it can cost leaves that fee out.
  - Session: none.
  - Expected answer: `crypto API raw v2 limit buy: rested, cancel confirmed, reply <shape>; time in
    force answered: gtc`. An account read that gives no account number skips the step with
    `skipped, crypto API account number not read`, with nothing sent. An order cancelled after
    v2 answered it in another state, or after the read before its cancel failed or found
    another state, reads `<state> when placed`, `<state>
    before its cancel` or `not read before its cancel, <exception type>, status <n>` in place of
    `rested`, those that apply joined by semicolons. Every stop of this step ends `, client order
    id <id>`, the id the gate sent in the order's body, which names the order even when no exchange
    id came back. Each stop leaves `still open: crypto API raw v2 limit buy`, or, once it bought,
    `round trip unfinished: crypto API raw v2 limit buy`, or nothing once Robinhood ended it with
    nothing filled. The step stops the run:
    - after any 4xx, a 5xx, a timeout, a connection dropped after sending, or an answer that isn't
      JSON: the `rejected` line and the reason line, when Robinhood answered, then `stopped at
      crypto API raw v2 limit buy: may have been placed, <exception type>, status <n>; check the
      app`. The order may or may not exist: look for it in the app, and cancel it if it's there.
      The step's question stays open;
    - on an answer with no order id, or with one that isn't a UUID, before any read or cancel:
      `may have been placed, answer holds no usable order id`;
    - on an answer naming another client order id, or none, before any read or cancel: `may have
      been placed, answer doesn't name the client order id sent`;
    - when the read before its cancel finds it cancelled, failed or filled: `<state> before its
      cancel`, after `<state> when placed` and a semicolon when v2 answered another state;
    - on a failed cancel or read-back, an order read back filled, or one still open after a minute:
      as the crypto API cancel's stops do.
- crypto API cookies — the cookies the client's jar gained during the section, whose every
  request went to `trading.robinhood.com`.
  - Purpose: whether `trading.robinhood.com` sets a cookie that the app session's requests to
    `api.robinhood.com` would then carry.
  - Safeguard: names each cookie by its domain and name only, never its value.
  - Session: none.
  - Expected answer: `crypto API cookies: none set`, or `set: <domain> <name>, ...; reaches
    api.robinhood.com: yes` (or `no`): `yes` means a cookie scoped to a domain the app's host
    matches, such as `.robinhood.com`.
- crypto API order states — the owner's whole order list, counted by `state`.
  - Purpose: which state words the owner's orders hold, those placed in the Robinhood app
    included, and whether any falls outside the five the library lists (`open`, `canceled`,
    `partially_filled`, `filled`, `failed`).
  - Safeguard: a read only; prints counts and state words, nothing of any order.
  - Session: none.
  - Expected answer: `crypto API order states: canceled <n>, ...; outside the five known:
    none`, or the words outside the five; a read that failed reads `failed, <exception type>,
    status <n>`.
- watchlist create — `create_watchlist` with a made-up name, such as
  `final gate check 20261123T150000Z` (the run's UTC start time), which no list of the owner's
  has.
  - Purpose: Robinhood creates a watchlist whose owner is the `user/` profile's id, and the
    step settles whether Robinhood's reply to the create can be empty.
  - Safeguard: its approval screen shows the POST and its body, the owner's id included. From
    the approval on, the list counts as made, and the step stays listed still open until the
    delete answers.
  - Session: none.
  - Expected answer: `watchlist create: created, reply Watchlist, fields <names>; owner
    matches profile: yes`, the list's `owner` compared with the `user/` profile's id, read
    once after the create (`no` when it differs or is absent; neither id is printed).
    - `watchlist create: sent, may have been made, UnreadableFieldError, no status, Watchlist:
      expected a JSON object`: the reply was empty and the library raised after the list was
      made. That answers the question; the rename and the delete still run.
    - A refusal prints its reason line and skips the rest with `skipped, no list created`.
    - A write of this step or the three after it that failed with nothing sent, other than a
      refusal, such as a send that never connected: `failed, <exception type>, status <n>`.
- watchlist duplicate create — `create_watchlist` once more with the same name.
  - Purpose: whether Robinhood refuses a second list with a name already used.
  - Safeguard: its approval screen; skipped without a list made.
  - Session: none.
  - Expected answer: `watchlist duplicate create: rejected, RequestRefusedError, status <n>`
    and its reason line: the refusal is the answer. `accepted, two lists share the name`
    means two lists now have it. The library's by-name calls can't tell them apart, so the
    rename and the delete are skipped, naming the list, and the run ends with `still open:
    watchlist create, watchlist duplicate create`: delete both lists in the app.
- watchlist rename — `rename_watchlist` from the made-up name to the same name followed by a
  space and `renamed`.
  - Purpose: Robinhood renames the run's watchlist.
  - Safeguard: its approval screen shows the PATCH of the list's id; skipped without a list,
    or when two lists may share the name.
  - Session: none.
  - Expected answer: `watchlist rename: renamed, reply <shape>` (`none` for an empty reply);
    a refusal prints its reason line, and the delete then deletes the list by its first name.
    After a duplicate accepted, `watchlist rename: skipped, two lists may share the name
    <name>; delete both in the app`.
- watchlist delete — `delete_watchlist` of the list, by each name it may have, the renamed
  one first.
  - Purpose: Robinhood deletes the run's watchlist, which leaves the account as the run found
    it.
  - Safeguard: its approval screen shows the DELETE of the list's id; skipped as the rename
    is.
  - Session: none.
  - Expected answer: `watchlist delete: deleted, reply <shape>`. `no list of the run's names
    found` means the create made no list. A decline or a failure leaves the list: the run
    ends with `still open: watchlist create`, and the owner deletes the list named
    `final gate check <time>` (or `... renamed`) in the app. After a duplicate accepted,
    `watchlist delete: skipped, two lists may share the name <name>; delete both in the app`.
- product order — conditional: one futures or event-contract order per product the account
  has enabled by the final gate.
  - Purpose: for each product enabled by then, and only for those, Robinhood rests a buy
    limit at the smallest size, far from the market, and confirms its cancel. Each product's
    step is a module under `tests/integration/gate_products/`, and `--product-contract
    PRODUCT=ID` names its contract. While the library places no futures or event-contract
    order, that directory holds no module, so this step always skips: enabling a product on the
    account changes nothing at the gate.
  - Safeguard: the limit is at most half the bid, on the product's tick; the most it can cost,
    as the product's module gives it, is at most $100 (`COST_CAP`), else `skipped, costs more
    than $100`, and settled cash covers it; cancelled at once. If it fills, the tool stops and
    lists the step: close the position at once.
  - Session: none.
  - Expected answer: `product order: skipped, no product step` when no product module
    exists; per product, `product order (<product>): rested, cancel confirmed`, or
    `skipped, product not enabled` or `skipped, no contract named`.
- $1 deposit — one $1 deposit into the default account, through
  `deposit_funds_to_robinhood_account` with `account_number`. With a gate account other than the
  default, the step first checks that the library refuses a deposit naming the gate account,
  then makes the $1 deposit on a row of its own, `$1 deposit (default account)`.
  - Purpose: confirms that a deposit naming the default account is recorded against it, and,
    with a gate account other than the default, that the library refuses a deposit naming that
    account before anything is sent.
  - Safeguard:
    - Before the run: the transfer-history check in [Before you start](#before-you-start) item
      3. Without it, leave the transfers out with `--only`.
    - It needs exactly one linked, verified bank account; otherwise the step is skipped, and so
      is the default account's row.
    - The refusal check: the call runs with the gate refusing every request but a read; the
      screen shows the call, with the gate account's number as `{id}`, not a request. Declining
      it skips the default account's row: no deposit is made.
    - The deposit: the screen shows the POST as it will be sent, with the number of the account
      it goes into as `{id}`; on the default account's row that is the default, and the gate
      account shows as its label, such as `{A1}`. It is sent only on the typed approval, and
      once. The tool never resends it, after a 401 either: the gate refuses the resend the
      library would make, and the step then reads
      `unconfirmed, Refused, no status; check the app's history`, as any send that may have
      been taken does. The withdrawal reads the same after a 401, and the internal transfer
      `unconfirmed, Refused; check the app's history`. The library refuses an IRA. The screen
      ends with a fixed line saying which account a bank transfer moves money through isn't
      verified, and to check the app's transfer history first, as
      [Before you start](#before-you-start) says.
  - Session: any.
  - What `sent, account matches` proves: Robinhood's record of the transfer names the default
    account. It doesn't show which account the money moved through: whether Robinhood uses the
    default account or the account the bank link belongs to isn't verified, and with a link that
    belongs to another account, an IRA included, the money may move into or out of that account.
    Check in the app which account it moved in ([After a stop](#after-a-stop)).
  - Expected answer: with the default gate account, `$1 deposit: sent, account matches`; with
    another, `$1 deposit: raised before sending`, then
    `$1 deposit (default account): sent, account matches`. Otherwise, on the deposit's line,
    each `sent` or `unconfirmed` line below ends with `; check the app's history`:
    - `sent, account differs`, or the library's refusal of a reply naming another account,
      `unconfirmed, UnexpectedResponseError, status <n>, the reply can't be read as a
      BankTransfer (it names an account other than the one asked for); ...`: Robinhood recorded
      the deposit against another account. The run stops at once with
      `stopped at <step>: deposited into another account`, so no further money step is
      offered. Tell the owner.
    - `sent, account not shown`: that form isn't confirmed.
    - Any `rejected` or `unconfirmed` line: the transfer may have been made. Read the bank
      transfers in the app before any new transfer ([After a stop](#after-a-stop)).
    - `rejected, RequestRefusedError, status <n>` and its reason line: Robinhood's 4xx
      refusal, any but a 408 or 409. A refusal doesn't show which account Robinhood records
      the money against, so a `rejected` deposit doesn't count as run.
    - `unconfirmed, <exception type>, status <n>` (`no status` when Robinhood didn't answer),
      and the reason line when Robinhood sent one: any other failure, such as a 5xx answer, a
      408 or 409 (either may answer a request Robinhood took), a timeout, a broken connection
      or an answer the tool can't read. An `unconfirmed` deposit doesn't count as run either.
    - The run goes on after a `rejected` or `unconfirmed` deposit, except the refusal of a
      reply naming another account above, but a pass leaves the passing tag in place.
    - `skipped, not sent, <exception type>, no status`: the call failed before its approval,
      such as the library's refusal of a default account that is an IRA or whose type
      Robinhood didn't send (`ValueError`), or the library's error shows the send never reached
      Robinhood, so nothing was sent.
    - No line, and the setup command: the session couldn't be renewed at the deposit's own
      request. Robinhood refused it with a 401 or never got it, so nothing moved, and the stop
      doesn't list it under `money may have moved`.
    - `skipped, no single linked bank account` or `skipped, linked bank accounts not read`:
      no usable link.

    On the refusal check's line:
    - `rejected, <exception type>, ...` and `stopped at $1 deposit: <exception type>, ...` mean
      the check failed before any transfer could be sent, for example a failed listing read, or
      a gate account that is an IRA. Nothing was sent.
    - `answered instead of raising`, then
      `stopped at $1 deposit: library answered a transfer naming another account`: the library
      returned where it should have raised. Nothing was sent, because the gate refused every
      request but reads. Report it as a library bug.
    - `$1 deposit: skipped, no single default account`: Robinhood marks no single default, so
      the library refuses every bank transfer; the check doesn't exercise the rule, and no
      default-account row follows.
    - `$1 deposit (default account): skipped, default account has no number`, after the check
      raised before sending: the default account's record gives no number to send the deposit
      to, so nothing is sent.
- $1 withdrawal — one $1 withdrawal from the default account to the linked bank account, through
  `withdraw_funds_to_bank_account` with `account_number`, after the deposit. With a gate account
  other than the default, the step first checks that the library refuses a withdrawal naming
  the gate account, then makes the $1 withdrawal on a row of its own,
  `$1 withdrawal (default account)`.
  - Purpose: confirms that a withdrawal naming the default account is recorded against it,
    and, with a gate account other than the default, that the library refuses a withdrawal
    naming that account before anything is sent.
  - Safeguard:
    - Before the run: the transfer-history check in [Before you start](#before-you-start) item
      3, as for the deposit.
    - The deposit's bank-link check: exactly one linked, verified bank account; otherwise the
      step and the default account's row are skipped.
    - The refusal check: as the deposit's, and it reads no cash.
    - The withdrawal: the default account's cash available for withdrawal and its settled cash
      (cash less funds not yet settled) must each cover $1; otherwise it is skipped. The screen
      shows the POST as it will be sent, as the deposit's does, with the same fixed line. It is
      sent only on the typed approval, and once. The tool never resends it, after a 401 either.
      Afterwards the tool reads the bank transfers and finds the withdrawal's record by its id.
  - Session: any.
  - What `sent, account matches` proves: as for the deposit, only that the record names the
    default account, not which account the money moved through.
  - Expected answer: with the default gate account, `$1 withdrawal: sent, account matches`, the
    record naming the default account; with another, `$1 withdrawal: raised before sending`,
    then `$1 withdrawal (default account): sent, account matches`. Otherwise, on the
    withdrawal's line, each `sent` or `unconfirmed` line below ends with `; check the app's
    history`:
    - `sent, account differs`, or the library's refusal of a reply naming another account,
      worded as the deposit's: Robinhood recorded the withdrawal against another account. The
      run stops at once with `stopped at <step>: withdrawn from another account`, without
      reading the bank transfers back.
    - `sent, account not shown`, `sent, not found when read back` or `sent, not read back,
      <exception type>, status <n>`: the step and the run fail, since which account the money
      left isn't shown.
    - `sent, not read back, FullLoginRequiredError, no status; check the app's history`: the
      stored session couldn't be renewed after the withdrawal was sent. The run stops at once
      with the setup command to run and `money may have moved: <step>`; read the bank
      transfers in the app before a re-run.
    - Any `rejected` or `unconfirmed` line, worded as the deposit's are: the transfer may have
      been made ([After a stop](#after-a-stop)). A `rejected` or `unconfirmed` withdrawal
      doesn't count as run either. `skipped, not sent, <exception type>, no status` means
      what it does for the deposit: nothing was sent.
    - Skipped as the deposit is without a usable link, and with
      `skipped, cash available for withdrawal short of $1` or
      `skipped, withdrawable cash not read`.
    - No line, and the setup command, as the deposit's: the session couldn't be renewed at the
      withdrawal's own request, so nothing moved.

    On the refusal check's line, the lines the deposit's check gives, with `$1 withdrawal` in
    place of `$1 deposit`, mean what they do for the deposit.
- $1 internal transfer — one $1 transfer from the gate account to a second account of the
  login through `transfer_funds_between_accounts`, after the withdrawal.
  - Purpose: confirms that Robinhood moves cash between two of the login's accounts, from
    the account sent as `from_account_number` to the one sent as `to_account_number`.
  - Safeguard:
    - The second account is the login's default account, which the confirmation screen names
      as `A<n>`, its place in the account listing; when the default doesn't qualify, `skipped,
      <reason>` with the confirmation line's reason. Settled cash on the gate account must cover
      $1; otherwise `skipped, settled cash short`.
    - The library reads the listing, the accounts offered for transfers and Robinhood's
      validation of the transfer, then sends two POSTs with the same body. Each POST shows on
      a screen of its own, with the line `to: A<n> (<why that account>)`, the gate account as
      `{id}` and the second account as `{A<n>}`, the same label, in the request itself. Each is
      sent only on the typed approval, and once. The tool never resends either, after a 401 either.
    - Afterwards the tool reads the transfer history and finds the transfer's record by its
      id. A `pending` record is read again for up to 60 seconds (`READ_BACK_SECONDS`); a
      record missing from the first read isn't.
  - Session: any.
  - Expected answer: `$1 internal transfer: sent, read back, state completed`, the record
    naming the gate account as the sender and the second account as the receiver. Otherwise:
    - Skipped with nothing sent when the default account doesn't qualify, by the confirmation
      line's reason: `skipped, the gate account isn't individual`, `skipped, no single default
      account`, `skipped, the default account is the gate account`, `skipped, the default
      account isn't individual` or `skipped, the default account is deactivated`; and with
      `skipped, settled cash short` when the gate account's settled cash doesn't cover $1.
    - `sent, read back, state <word>; check the app's history` (`none` when the record has no
      state): the transfer was made but didn't complete while the tool read it, such as one
      sent after the day's cutoff. It counts as `unconfirmed`: read the app's transfer history
      before a re-run.
    - `sent, accounts differ; check the app's history`: the record doesn't name the gate
      account as the sender and the second account as the receiver: it names another account,
      the two the wrong way round, or no account. The run stops at once with `stopped at $1
      internal transfer: the transfer's record doesn't name the gate account as sender and the
      second account as receiver`. Read the app's transfer history to see where the $1 went
      before a re-run.
    - `sent, amount differs; check the app's history`: the record gives another amount than the
      $1 sent, or none. The run stops at once with `stopped at $1 internal transfer: the
      transfer's record doesn't show the $1 sent`. Read the app's transfer history before a
      re-run.
    - `sent, not read back, UnreadableFieldError; check the app's history`: the transfer
      history holds a value the library can't read, which may be this transfer's own. The run
      stops at once with `stopped at $1 internal transfer: the transfer history holds a value
      the library can't read`.
    - `sent, not read back, FullLoginRequiredError; check the app's history`: the stored
      session couldn't be renewed after the transfer was sent. The run stops at once with the
      setup command to run and `money may have moved: $1 internal transfer`; read the app's
      transfer history before a re-run.
    - `sent, no record; check the app's history`, or for any other failed read `sent, not read
      back, <exception type>, status <n>; check the app's history`: the step and the run fail,
      since the transfer was sent and its record isn't shown.
    - `rejected, RequestRefusedError, status <n>` and its reason line: Robinhood's 4xx refusal,
      any but a 408 or 409, which leaves the step's question open. If the reason names a
      verification workflow, don't approve it in the app; read the app's transfer history before
      any re-run.
    - `unconfirmed, <exception type>[, status <n>][, body keys <names>]; check the app's
      history`: any other failure
      after the first approval, such as a 5xx answer, a 408 or 409, a timeout, or an answer to
      create the library can't use, named by its keys only. The transfer may have been made:
      read the app's transfer history before a re-run.
    - `skipped, not sent, <exception type>[, status <n>][, body keys <names>]`: a read before
      the first screen failed, the validation didn't accept the transfer, the library refused
      an account, such as one not offered for transfers, or pre_create never reached Robinhood;
      nothing was sent.
    - `not sent after pre_create, <exception type>[, status <n>][, body keys <names>]`:
      pre_create went out, and the library's error shows the transfer's own request never
      reached Robinhood, or that the library stopped on pre_create's answer, an action
      Robinhood asks for or an answer it can't use, before sending it. pre_create makes no
      record of its own in the transfer history.
    - `declined after pre_create`: you declined the second screen, so the transfer itself
      wasn't sent. The first request had gone out. pre_create makes no record of its own in
      the transfer history; read the app's transfer history before a re-run all the same.
    - No line, and the setup command, as the deposit's: the session couldn't be renewed at
      pre_create's or create's own request, so the transfer wasn't made. A stop between the two
      screens, such as a Ctrl-C at create's, lists it under `money may have moved`, since
      pre_create was approved.
- XSP buy limit — one contract of `--xsp-option-id`, a buy limit by option id through
  `order_buy_option_limit_by_id`, far below the market, the first XSP order.
  - Purpose: Robinhood rests a buy limit on an index option, XSP, sent by option id, and
    confirms its cancel: the live proof of #83, orders on index options. It is not a round trip
    and adds no day trade.
  - Safeguard: the limit is at most half the bid; the screen shows the most it can cost,
    multiplier included, a few dollars at most; settled cash covers it; cancelled at
    once. <!-- copy xsp-open-order -->Each XSP order is placed only when no order of the run is
    still open and every round trip is sold back.<!-- end copy -->
  - Session: regular hours.
  - Expected answer: `XSP buy limit: rested (state <word>), cancel confirmed`. The tool reads the
    order while its state is `unconfirmed` or `queued`, for up to 60 seconds
    (`STATE_WAIT_SECONDS`), then cancels it in whatever open state it reads and names that
    state. Record the word: the spread steps count an order as resting only in the state
    `confirmed`. Otherwise:
    - `XSP buy limit: rejected, <exception type>, status <n>` and its reason line, a 4xx
      rejection other than a 408 or 409, is the result: it ends the order section, so no later
      XSP order is placed, nothing is retried, and the run exits 0. The later XSP orders count
      as not run, so the passing tag stays where it is. Read the `reason:` line to tell an
      account restriction, such as index options not being enabled, from a malformed order,
      which is a library bug to report.
    - Any other failure, a 5xx answer included, stops the run;
      [After a stop](#after-a-stop) says when the order stays listed still open.
    - `XSP buy limit: skipped, round trip unfinished or order open`: an order is open or a
      round trip unfinished.
- XSP buy limit by contract — one contract of the `--xsp-option-id` contract, named by its
  symbol, expiration, strike and type through `order_buy_option_limit`, far below the market.
  - Purpose: the library finds an index option by its contract, through the index's
    `indexes/` record and chains, and Robinhood rests the buy limit and confirms its cancel:
    the by-contract path of #83's index option orders.
  - Safeguard: as the XSP buy limit's, the limit on the contract's tick.
  - Session: regular hours.
  - Expected answer: `XSP buy limit by contract: rested (state <word>), cancel confirmed`, read
    as the XSP buy limit's. A rejection stops the run ([After a stop](#after-a-stop)); without the
    contract's expiration, strike, or a type of `call` or `put` in its record,
    `skipped, XSP option's contract incomplete`.
- XSP buy limit with quantity 1.0 — the buy limit by contract once more, its quantity the
  string `"1.0"`, which the library sends as written.
  - Purpose: whether Robinhood takes a whole quantity written with a decimal point.
  - Safeguard: as the buy limit by contract's, at the same price.
  - Session: regular hours.
  - Expected answer: `XSP buy limit with quantity 1.0: rested (state <word>), cancel
    confirmed`, Robinhood taking the form. A refusal is the answer, not a stop:
    `XSP buy limit with quantity 1.0: rejected, RequestRefusedError, status <n>` and its reason
    line, after which the run goes on. Record which; nothing is retried.
- XSP stop-limit buy — one contract of the `--xsp-option-id` contract through
  `order_buy_option_stop_limit`, its stop and limit equal, far above the market.
  - Purpose: Robinhood rests an option stop-limit buy, both prices on the option's tick, and
    confirms its cancel. The buy side needs no held option.
  - Safeguard: the stop is at least one and a half times the ask and at least 5 ticks above
    it, ceiled to the contract's tick, so it can't trigger; the limit times the multiplier is
    at most $100 (`COST_CAP`), and settled cash covers it; cancelled at once.
  - Session: regular hours.
  - Expected answer: `XSP stop-limit buy: rested (state <word>), cancel confirmed`. A rejection
    stops the run.
- SPX debit spread on the tick — one SPX debit spread on the two SPX legs the tool picks (the
  confirmation screen's `SPX spread bought leg` and `sold leg`), sent under the `SPX`
  symbol, at the spread's far net price in whole cents off and above the legs' and the
  multi-leg tick, floored to the largest of those ticks at that price, so it is on every tick.
  - Purpose: Robinhood takes an SPX spread on these legs, its price on every tick, and keeps
    its price. The off-tick spread and the spread at $3.05 run only once it rested with its
    price kept.
  - Safeguard: as the XSP debit spread's (below); the net price is at least five cents, far
    below the spread's bid. It needs no XSP option.
  - Session: regular hours.
  - Expected answer: `SPX debit spread on the tick: rested (state confirmed), cancel confirmed,
    price kept: yes`. Any other line leaves the off-tick spread and the spread at $3.05 unsent
    ([Spread lines](#spread-lines)). When the legs' quotes leave no off-tick price to start
    from, `skipped, no whole-cent price off and above the legs' and the multi-leg tick`; when
    that price floored to every tick isn't above zero or still off a tick, `skipped, no price on
    every tick below the off-tick one`.
- SPX debit spread off the tick — one SPX debit spread on the two legs of the spread at $3.05,
  its two legs on the confirmation screen, called through `order_option_debit_spread` under the
  `SPX` symbol at a net price of 3.03 (`OFF_TICK_PRICE`): at 3.00 and above, off SPX's legs'
  tick of 0.10 and its multi-leg tick of 0.05.
  - Purpose: the library refuses a spread's net price off the multi-leg tick of a chain its
    legs sit on, at any price, with `ValueError`, before the account read and any order request.
    Robinhood refused such a spread at the order in a live check on 2026-12-17 (#151); the step
    shows the library now refuses it first, so no order is sent.
  - Safeguard: as the control's, and called only after the control's line reads `rested (state
    confirmed)` with `price kept: yes`; otherwise `skipped, the on-tick control didn't rest with
    its price kept`. From quotes read again just before the call, $3.10, the price Robinhood
    would re-price it to, must be at most half the spread's bid, so the spread bids at least
    $6.20, and 3.03 must still be off the legs' and the multi-leg tick. The screen names the
    call and says the library is expected to raise before sending; it shows `most it can cost:
    310.000000`, $3.10 times the multiplier, at most $310 (`OFF_TICK_COST_CAP`), and settled
    cash covers it. The call runs with the gate refusing every order request, so nothing can
    leave even if the library tried to send it.
  - Session: regular hours.
  - Expected answer: `SPX debit spread off the tick: raised before sending, ValueError, no order
    sent`: the library read the legs' chains and refused the price, and no order was sent.
    Record it. Any other error, the gate's refusal of an order request the library tried to
    send included, gives `SPX debit spread off the tick: rejected, <error kind>` and stops the
    run with nothing open ([After a stop](#after-a-stop)): report it, since the library no
    longer refuses that price before sending. When no pair qualifies, `skipped, no usable
    contract: <reason>`; when the legs' quotes moved since the pick, `skipped, too near the
    market`; when a schedule no longer gives those ticks, `skipped, 3.03 isn't off the
    multi-leg tick and each leg's tick`; when a leg's multiplier makes it cost more than $310,
    `skipped, costs more than $310.00`; with less than $310 settled,
    `skipped, settled cash short`; after any other control line,
    `skipped, the on-tick control didn't rest with its price kept`.
- XSP debit spread — one spread through `order_option_debit_spread`, buying `--xsp-option-id`
  and selling `--xsp-spread-option-id`, both opening, at a net price far below the spread's.
  - Purpose: whether Robinhood takes an option spread order on an index and leaves it resting.
  - Safeguard: it runs only on a `margin` account at `option_level_3`, and is skipped
    otherwise with `skipped, gate account not margin at option_level_3 (<type>, <options
    level>)`; the spread's bid is the bought leg's bid less the sold leg's ask; the net price is
    at most half of it, in whole cents, floored to the largest of the legs' and the XSP chain's
    multi-leg tick at it, since the library refuses a net price off the multi-leg tick, and a
    spread bid of zero or less, or a price that floors to zero, skips the step as too near the
    market; the net price, raised to the largest of the legs' and the XSP chain's multi-leg
    tick at it, since Robinhood may re-price it to a tick, times the multiplier, from
    quotes read again just before the order, is at most $100 (`COST_CAP`), else `skipped,
    costs more than $100`; settled cash covers it; cancelled after its hold. When a leg or the
    chain gives no tick at that price, or the chain can't be read, the step is skipped with
    `skipped, no quote`.
  - Session: regular hours.
  - Expected answer: `XSP debit spread: rested (state confirmed), cancel confirmed, price kept:
    <yes, no or unknown>`, which answers the step whatever the price word.
    [Spread lines](#spread-lines) says what every other line means and what to do. On any
    account but a `margin` one at `option_level_3`, `XSP debit spread: skipped, gate account not
    margin at option_level_3 (<type>, <options level>)`; when a leg wasn't picked, `skipped, no
    usable contract: <reason>`; and, as the cost check's backstop
    ([Spread lines](#spread-lines)), `skipped, no tick at the net price to count a re-price by`.
    Each SPX spread is skipped the same ways.
- SPX debit spread at $3.05 — one SPX debit spread on the off-tick spread's two legs, its two
  legs on the confirmation screen, sent under the `SPX` symbol at a net price of 3.05
  (`SCHEDULE_PRICE`): at 3.00 and above, on SPX's multi-leg tick of 0.05 and off its legs'
  tick of 0.10.
  - Purpose: whether Robinhood holds a spread's net price to the chain's multi-leg tick or to
    its legs' tick. The off-tick spread, called before it on the same legs, is off both ticks
    at once, so it can't tell the two apart.
  - Safeguard: as the control's, and sent only after the control's line reads `rested
    (state confirmed)` with `price kept: yes`; otherwise `skipped, the on-tick control didn't
    rest with its price kept`. The off-tick spread's own line doesn't hold it back. From quotes
    read again just before the order, $3.10, the price Robinhood may re-price it to, must be at
    most half the spread's bid, so the spread bids at least $6.20, and the legs' `min_ticks` and
    the chain's multi-leg tick at $3.05 must still be 0.10 and 0.05. The screen shows `most it
    can cost: 310.000000`, $3.10 times the multiplier: one of the two orders allowed above $100,
    capped at $310 (`SCHEDULE_COST_CAP`); settled cash covers it.
  - Session: regular hours.
  - Expected answer: `SPX debit spread at $3.05: rested (state confirmed), cancel confirmed,
    price kept: yes` (Robinhood holds the net price to the multi-leg tick), the same with
    `price kept: no` (it re-prices it, to the legs' tick), or `SPX debit spread at $3.05:
    rejected, RequestRefusedError, status <n>` with a reason line naming the min tick
    (Robinhood holds it to the legs' tick). Record which. [Spread lines](#spread-lines) says
    what every other line means. When no pair qualifies, `skipped, no usable contract:
    <reason>`; when the legs' quotes moved since the pick, `skipped, too near the market`; when
    a schedule no longer gives those ticks, `skipped, 3.05 isn't on the multi-leg tick and off
    each leg's tick`; when a leg's multiplier makes it cost more than $310,
    `skipped, costs more than $310.00`; with less than $310 settled,
    `skipped, settled cash short`; after any other control line,
    `skipped, the on-tick control didn't rest with its price kept`. A fill stops the run
    ([After a stop](#after-a-stop)). Robinhood may still hold the control's or the XSP
    spread's cash when this step is reached: [Before you start](#before-you-start) gives that
    accepted risk.

## Spread lines

The spread steps read each order while its state is `unconfirmed` or `queued`, for up to
60 seconds (`STATE_WAIT_SECONDS`). A state of `confirmed` must then hold through 30 seconds
(`HOLD_SECONDS`) of reads before the step cancels the order and counts it as rested. Each line
whose order was read again ends with `price kept: yes`, `no` or `unknown`: whether Robinhood's
answers show the net price sent (`unknown` when one of them shows no price). The last read
decides the line. An order Robinhood rejected, failed or cancelled is a line, not a stop, and
leaves nothing still open. The off-tick spread sends no order, so none of these lines is its own:
its line is `raised before sending, ValueError, no order sent`, and any other end of its call
stops the run (SPX debit spread off the tick, under [Steps](#steps)).

Each spread step's price rule refuses a net price a schedule gives no tick at, with `skipped,
no quote`, so its cost counts the re-price. Should a price get past that, the step's cost check
skips it with `skipped, no tick at the net price to count a re-price by`, before its screen: a
backstop no price rule reaches today.

A spread line either answers its step's question or leaves it open. A line that leaves it open
counts as not run: the run still exits 0, but `final-gate-passed` doesn't move
([When the run ends](#when-the-run-ends)).

| Line | Answers | What to do |
|---|---|---|
| `rested (state confirmed), cancel confirmed, price kept: yes` | the control, the XSP spread and the spread at $3.05 | Record it. |
| `rested (state confirmed), cancel confirmed, price kept: no` | the XSP spread and the spread at $3.05 | The XSP or the $3.05 spread: record it. The control: report the line; the off-tick spread and the spread at $3.05 aren't sent. |
| `rested (state confirmed), cancel confirmed, price kept: unknown` | the XSP spread only | Report the line. |
| `rejected, <exception type>, status <n>` and its reason line | the spread at $3.05, when the reason line contains `min tick` in any case: Robinhood refuses the price; otherwise none | The $3.05 spread with `min tick` in its reason: record it. Otherwise, if the reason is one you can clear, such as buying power, market hours or a duplicate order, clear it and run again; otherwise report the reason line. |
| `placed, then rejected` | none: a rejection with no reason may be for the legs, the debit or the price | Report the line. |
| `placed, then failed` | none | Run again once. |
| `placed, then rejected after the cancel was sent`, or `failed` | none | Run again once; report the line if it comes again. |
| `placed, then cancelled by Robinhood` | none | Run again once; report the line if it comes again. |
| `state <word> when its wait ended`, `during the hold` or `at the cancel` | none: the order sat in another state, and the tool cancelled it | Record the word and report the line. |

A fill, a 5xx answer, a failed read or a failed cancel stops the run as at every order
([After a stop](#after-a-stop)).

## After a stop

The tool stops at the first rejection, fill or failed cancel it didn't expect, and at its own
safety stops; a spread Robinhood rejected, failed or cancelled is a line instead
([Spread lines](#spread-lines)). Nothing is retried.

### What to do

1. Unwind by hand in the app, from the `still open:` and `round trip unfinished:` lists:
   - Cancel each order still open. A `crypto API` step's order is a crypto order like the
     others: cancel it in the app.
   - Sell the bought quantity of each unfinished stock or crypto round trip. After `stopped at
     <round trip>: filled with no quantity`, the read gave no quantity: read the position in the
     app first.
   - A spread step under `round trip unfinished:` filled: close it in the app as one spread
     order, selling to close the bought leg and buying to close the sold leg together, never
     one leg alone.
   - Close at once any position a product order's fill left.
   - `still open: watchlist create` (and `watchlist duplicate create`) names a temporary list,
     not an order: delete each list named `final gate check <time>`, or that name followed by
     `renamed`.
2. Before any new transfer, read the app's transfer history after every transfer line except
   these:
   - A deposit or withdrawal line `raised before sending`, `declined` or a skip: nothing was
     sent.
   - A `rejected` or an `answered instead of raising` line on a refusal check's row, and the stop
     after it: nothing was sent. That row is the one without `(default account)` in its name, on
     a gate account other than the default.
   - An internal transfer line `sent, read back, state completed`, `declined` or a skip.
     `declined after pre_create` is not one of these.

   After any other transfer line the transfer may have been made. After `sent, account matches`,
   also check in the app which account the money moved in: the line shows only that Robinhood's
   record names the account, not which account the money moved through. A stop line followed by
   `money may have moved: <steps>` names transfers you approved whose step line never came, such
   as after a Ctrl-C: read their histories too.
3. Re-run only once everything is unwound. <!-- copy rerun-transfers -->On a re-run after a
   transfer was sent, decline its screen, or leave the transfers out with `--only`. With a gate
   account other than the default, declining a bank transfer's refusal check also skips its
   `(default account)` row, so that step makes no bank transfer.<!-- end copy -->

### What the tool prints

- After a rejection or a failed request, the step line
  `<step>: rejected, <exception type>, status <n>` (`no status` when Robinhood didn't answer),
  then the reason line when Robinhood answered.
- Then `stopped at <step>: <cause>`, then `still open: <steps>`, `money may have moved:
  <steps>` (a transfer approved whose step line never came) and `round trip unfinished:
  <steps>`, each only when it has a step. A run that ends with a round trip unfinished lists it
  the same way.
- After a Ctrl-C, or an error in the tool itself, `stopped at <step>: <exception type>` and the
  same lists before its traceback.

An order counts as still open from the moment `approve` is typed for it, and stays listed
after a failed send, since Robinhood may have taken it: a 5xx answer, a timeout, a broken
connection, an answer the tool can't read, or a session that can't be renewed after the
approval all leave it listed, and so does a 408 or 409, either of which may answer a request
Robinhood took. A 401 to an order's send stops the run with the order listed too: the tool
refuses the resend the library would make after renewing the session, as a session that can't
be renewed does; the official API's 401, a refusal of its keys, takes it off. Any other 4xx
answer, a connection never made, or a read showing that Robinhood rejected, failed or cancelled
the order takes it off, except that no 4xx takes off the crypto API raw v2 limit buy's order.

An order whose step a Ctrl-C stops before its approval isn't listed, since nothing was sent:
its step line reads `<step>: not sent, interrupted before its approval`. A Ctrl-C before the
deposit's approval, or at the no crypto account check, prints only the stop line.

## When the run ends

The closing lines:

- `failed: <step>`, for a step that failed without stopping the run, such as the withdrawal
  whose account isn't shown.
- `every order step skipped in <section>: <step>: <outcome>; ...`, each step with its reason,
  for a chosen section that placed nothing: its every order step was skipped, held, parked or
  not applicable. A declined step isn't a skip.

The exit code is non-zero after a stop, with a round trip unfinished, a failed step or a
section that placed nothing, and 0 otherwise, the XSP buy limit's rejection included.

A run that exits 0 then prints `final-gate-passed moved to <commit>`: the tag moves to the
commit it ran on, so the next run checks only what changed since. The tool never pushes it. It
prints `final-gate-passed not moved: <reason>` instead when:

- `--only` left out a section the changes chose;
- a step of a chosen section didn't run (`not run: <steps>`): skipped, held, declined, the
  step a stop came at, a transfer whose line isn't its expected answer, a refusal that isn't
  its step's answer (a 401 or 429, which refuse the caller rather than the request, never is),
  a spread line that leaves its question open, or never reached because its section ended
  early, so the next run chooses its section again. The crypto steps the account's kind rules
  out don't count;
- a tracked file has uncommitted edits (`uncommitted edits`), so the next run chooses the
  edits' sections again;
- git couldn't be read.

## Options

Each option is optional; without one, the tool picks the role's instrument
([How the tool picks instruments](#how-the-tool-picks-instruments)). The steps name each role
by its flag.

- `--stock`: the stock of the resting stock buys and the penny round trip.
- `--fractional-stock`: the stock of the $1 fractional round trip.
- `--option-id`: the equity option contract's id.
- `--xsp-option-id`: the XSP contract's id, for the XSP orders and the read-only option
  checks. The tool stops before any order if it isn't an option on XSP.
- `--xsp-spread-option-id`: the XSP contract the debit spread sells, while it buys
  `--xsp-option-id`'s. Name one of the same expiration and type, further from the money, whose
  ask is below the other's bid: the spread is skipped otherwise. On a `margin` account at
  `option_level_3` the tool stops before any order if it isn't an option on XSP; on any other
  account the spread is skipped and the flag isn't read.
- `--crypto-pair`: the crypto pair's asset code.
- `--account`: the gate account's number. Without it the gate account is the one the account
  listing marks as default. Every read and order that takes an account number names the gate
  account. The bank deposit and withdrawal move money only in the default account; with another
  gate account each first checks that the library refuses it. The internal transfer also names
  its second account, shown as its label, `{A<n>}`.
- `--only SECTION`: run only this section's steps, whatever changed; repeat it per section.
  The sections are `stock-orders`, `option-orders`, `crypto`, `crypto-trading-api`,
  `transfers`, `products`, `session`, `watchlists` and `reads`; the read-only checks run either
  way.
- `--product-contract PRODUCT=ID`: the contract one product's order is placed on, repeated per
  product.

## Which sections a run runs

A run runs only the sections its changes reach:

- `stock-orders`: the resting stock orders, the tax-lot sell and the stock round trips;
- `option-orders`: the equity option limit buy, the XSP orders and the SPX debit spreads;
- `session`: the refresh after a real 401, which login, the request path and the core reach;
- `crypto-trading-api`: the official Crypto Trading API's orders and reads, which
  `_crypto_trading_api/` reaches, and `_crypto/` and `_market_data/` too, whose code those
  orders use, and `tests/integration/cases/crypto_trading_api.py`, whose key loader the section
  uses;
- `watchlists`: the watchlist writes, which `_documents/_watchlists/` reaches;
- `crypto`, `transfers` and `products`: their steps in [Steps](#steps).

The read-only checks (`reads`: the account reads and the read-only option checks) run every
time. `--only` replaces the choice.

The changes are the files that differ between the working tree, committed or not, and the
commit the local tag `final-gate-passed` names (a moved file counts at both paths), and the
untracked files under `src/`. Without the tag, the base is the nearest `v*` tag reachable from
`HEAD`, and without either, every section runs. `SECTIONS_BY_PATH` in
`tests/integration/final_gate/selection.py` maps paths to sections. Login, the request path,
accounts and models, the gate's own files, a path under `src/` the table doesn't name, a
committed change to `pyproject.toml`'s `[project].dependencies`, and a committed `uv.lock`
change to a version locked for the package's dependencies or theirs reach every section; a lock
change to dev tools alone reaches none. An uncommitted edit to either file reaches no section
until it is committed; the tag doesn't move while the edit is uncommitted, so the first run
after the commit picks it up.

## How the tool picks instruments

The tool picks each instrument a flag doesn't name, with GETs only:

- The stocks: SPY (`DEFAULT_STOCK`), for both stock roles.
- The crypto pair: BTC (`DEFAULT_CRYPTO_PAIR`).
- The equity option, on the stock, and the XSP option: at the nearest expiration at least 7
  days out (`DAYS_OUT`), the out-of-the-money call (delta below 0.5) furthest from the money
  among those whose bid is at least $0.20 (`MIN_BID`) and whose cost at the ask, multiplier
  included, is at most $100 (`COST_CAP`).
- The debit spread's sold leg, picked when the gate account is `margin` at `option_level_3`: the
  nearest strike further out on the XSP option's expiration and type whose ask leaves the spread
  a bid (the XSP option's bid less that ask) of at least two cents, so half of it, the spread's
  price, is at least one cent, even with each leg's quote moved against the spread by its own
  bid-ask width, at least a cent (the moved-quote check: the XSP option's bid that much lower,
  the sold leg's ask that much higher). The step reads the quotes again before it sends and
  skips a price that no longer holds as too near the market; that margin covers a small move in
  between.
- The two legs of the on-tick control, picked when the gate account is `margin` at
  `option_level_3`: calls of SPX's own chain at its nearest expiration that meets
  the options' days-out floor above (`DAYS_OUT`), each `tradable` on both of Robinhood's
  tradability fields. Of the pairs whose sold leg is at a higher strike and whose spread prices
  off and above the legs' and the multi-leg tick within the options' cost cap above
  (`COST_CAP`), and still prices so under the moved-quote check, the narrowest strike gap, then
  the lowest net price, so the debit held is small. When no SPX call is tradable and an SPXW
  call is, the legs come from SPXW, still sent under the `SPX` symbol and priced on the SPX
  chain's multi-leg tick: a read of both chains on 2026-12-01 gave SPXW the same one, 0.05 at
  every price.
- The two legs of the SPX debit spreads off the tick and at $3.05, from the same calls: of the
  pairs whose sold leg is at a higher strike and whose spread still bids at least $6.20, twice
  $3.10, the price $3.05 may be re-priced to, under the moved-quote check, and costs at most $310
  (`SCHEDULE_COST_CAP`) at $3.10, the narrowest strike gap, then the highest bid once moved.
  The off-tick spread's 3.03 is held to the same, as if it were sent and re-priced to $3.10.
  Such pairs are wide or deep in the money; the control's legs, whose spread costs at most
  $100, bid too little.
- A buy stop on an option sits at least 5 ticks above the ask (`STOP_TICKS`), and at least one
  and a half times it.

The constants are in `tests/integration/final_gate/picks.py` and `safeguards.py`. When no
contract meets the rule, the steps that need it are skipped with the reason.

## Quote stream read

`make test-integration` runs the `stream_quotes` read with the other reads. It subscribes to
SPY's quotes and reads for 160 seconds, then subscribes to BRK.B's quotes on their own and reads
until the first update, for at most 90 seconds, so it takes about 160 to 250 seconds. Run it in
regular hours, when both quotes change many times a minute.

The SPY read alone passes or fails the case. It passes with `stream_quotes: <n> items` and the
updates' fields. When no update arrived in the 160 seconds it fails with
`stream_quotes: NoQuoteUpdateError no status`: the stream stayed open, but the library read no
quote from it. Then the BRK.B read doesn't run.

The BRK.B read checks that a share-class symbol streams: the library subscribes `BRK.B` as the
stream spells it, `BRK/B`, and gives its updates the symbol `BRK.B`. It never fails the case,
and prints one more line, holding no value:

- `stream_quotes: share class: updates arrived`: a BRK.B update arrived.
- `stream_quotes: share class: no update in 90 s`: the stream gave no BRK.B update, or went
  silent: 90 seconds is shorter than the 150 after which a silent stream ends, and the SPY read
  has already shown the stream lasts past those. The library drops an event under a spelling
  it didn't subscribe, so the stream may have stopped spelling `BRK.B` as `BRK/B`.
- `stream_quotes: share class: unknown to the quotes lookup`: Robinhood's quotes lookup doesn't
  know `BRK.B` (`UnknownQuoteSymbolsError`), so nothing was subscribed.
- `stream_quotes: share class: ended: <end>` or `stream_quotes: share class: raised <type>`:
  the read ended or failed otherwise. `<end>` reads as in the
  [quiet-stream probe's lines](#quiet-stream-probe).

A session that can't be renewed during the BRK.B read stops the run, as during any other read.

## Quiet-stream probe

`make test-integration` also runs `test_quiet_stream`, a read-only probe of how long Robinhood
keeps a quote stream open while the client sends nothing. It takes about 14 minutes. Run it
alone, or leave it out of a run:

```text
make test-integration ARGS='tests/integration/test_live.py::test_quiet_stream'
make test-integration ARGS="-k 'not test_quiet_stream'"
```

For each pause of 45, 75, 105, 135, 165 and 195 seconds, it subscribes to SPY's quotes anew,
sends nothing for the pause, then reads for 15 seconds. It prints one line per pause, then a
closing line:

- `quiet stream: <n> s survived`: the stream was still open after the pause.
- `quiet stream: <n> s ended: <end>`: the read after the pause raised. `<end>` is the
  exception type, then its `how` and close code when it carries them:
  `QuoteStreamEndedError robinhood <code>` is Robinhood closing the stream with that close
  code, and `QuoteStreamTimeoutError` means no message of any kind arrived for 150 seconds.
- `quiet stream: <n> s ended: <end> at the opening`: that subscription's opening raised, so
  its pause never ran and the probe stops there.
- `quiet stream: longest survived <n> s; first ended <n> s: <end>`, with `none` for either
  when no pause gives one. When every pause up to the longest survived and every later one
  ended, Robinhood's cutoff for a quiet client lies between those two. An end at the opening
  says nothing about the cutoff: with `first ended` at the opening, the cutoff is only known
  to be past the longest pause that survived.

An end after a long pause may come from a backlog rather than from the missing keepalive:
during a pause the client neither sends nor reads, so SPY's messages back up unread, and httpx2
queues a bounded number, then stops reading the socket. Such an end doesn't by itself show that
a keepalive sent from the client would have kept the stream open. Either way, the result shows
what a loop that spends that long on one update gets.

A pause the stream didn't last through doesn't fail the test; an opening or a read that fails
any other way does, with its failure line. A session that can't be renewed during the probe
stops the run, as during any other read.

## Drift check

`make drift-check` is a read-only live check of Robinhood's API against the library's models,
apart from the order steps above. It places no order and changes nothing on the account. It
logs in from the stored session as `make test-integration` does and runs each of the live
suite's read cases once, the [quote stream read](#quote-stream-read) among them, so a run that
passes takes at least 160 seconds. It doesn't run the refresh case, the quiet-stream probe or
the check for read methods without a case.

Run it in regular hours, as the quote stream read needs: outside them, or on a market holiday,
that read may get no update and fail, which says nothing about the models.

It runs only on the owner's machine, from the checkout, with the owner's stored session, and
never in CI: no workflow runs it, and `make check` doesn't either.

It prints one line per read, then a closing line. The quote stream read adds its
`stream_quotes: share class:` line after its own; it holds no field list, and isn't counted in
the closing line.

- A read that passed: `<method>: <n> items; not declared <k>: <paths>; not received <m>:
  <paths>`, `item` for one, each list of paths only when its count isn't 0. Not declared are
  the fields Robinhood sent that the model doesn't declare; not received are the declared
  fields no item of the answer carried. A field sent as `null` or `""` counts as received. A
  nested model's fields are named by their path, as `instrument.tradability`. A mapping's line
  counts its `entries` and never names a key. An answer holding no model, such as an empty
  list or a count of saved files, gets the live suite's line, with no field lists.
- A read the live suite skips: `<method>: skipped: <reason>`. A skip isn't a failure.
- A read that failed: `<method>: <exception type> <status>`, and nothing else. The other reads
  still run.
- The closing line, counts only:
  `drift-check: <p> passed, <s> skipped, <f> failed; <d> with fields listed`.

A field listed as not declared or not received never fails a read. The exit codes:

- `0`: every read passed or was skipped, whatever fields were listed.
- `1`: a read failed.
- `2`: the run stopped. The stored session can't be renewed (run
  `python -m tests.integration.setup_session` with the owner present), or the login failed,
  which its `login` line reports. pytest gives the same code for an interrupted run or a
  collection error, so read the message before acting.
- `5`: no read ran.

Its output holds names and counts only: method names, field names, exception types, statuses
and counts, never a token, an account number, a price, a quantity, a balance or any other value
from an answer, so it can be kept in a log. It writes no report file, no cache and no bytecode.
The only file it may change is the stored session, when it renews it.

To schedule it, add one entry to the owner's crontab (`crontab -e`), with the checkout's path
for `<checkout>`. This one runs it at 12:00 on weekdays, in regular hours on a machine set to a
mainland US time zone, and appends its output to a log in the home directory; elsewhere, pick
an hour between 09:30 and 16:00 New York time:

```text
0 12 * * 1-5 make -C <checkout> drift-check >> "$HOME/drift-check.log" 2>&1
```

The target runs with the checkout's `.venv` on its own, so `make` is the only command cron needs
on its `PATH`. A scheduler that flags a non-zero exit flags only a failed read, a stop or a run
in which no read ran.

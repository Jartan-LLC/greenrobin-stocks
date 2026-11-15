# Changelog

This file lists what changes for users in each release.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

<!--
Add each change users will notice, under a heading such as ### Added, ### Changed or ### Fixed.
Say what changes for them, not how or why it was done.
Say what they must do to upgrade, if anything.
Put a breaking change first under its heading, starting with "Breaking:".
-->

### Added

- The package ships type information (`py.typed`), so type checkers read its annotations.

### Changed

- Breaking: the package imports as `greenrobin_stocks`, with its functions at the top
  level. Replace `import robin_stocks.robinhood as rh` with `import greenrobin_stocks as rh`.
- Breaking: Python 3.13 or later is required.
- Breaking: `requests` is the only dependency installed with the package. Install `pyotp`,
  `python-dotenv` or `cryptography` yourself if your code uses them.
- Breaking: parameter names are snake_case, and a parameter named `id` says which ID it
  takes. If you pass these by name, use the new names:
  - `cancel_crypto_order`, `cancel_option_order`, `cancel_stock_order`,
    `get_stock_order_info`: `orderID` to `order_id`.
  - `delete_symbols_from_watchlist`, `get_fundamentals`, `get_instruments_by_symbols`,
    `get_quotes`, `get_stock_historicals`, `post_symbols_to_watchlist`: `inputSymbols` to
    `input_symbols`.
  - `find_options_by_expiration`: `inputSymbols` to `input_symbols`, `expirationDate` to
    `expiration_date`, `optionType` to `option_type`.
  - `find_options_by_expiration_and_strike`, `get_option_market_data`: `inputSymbols` to
    `input_symbols`, `expirationDate` to `expiration_date`, `strikePrice` to `strike_price`,
    `optionType` to `option_type`.
  - `find_options_by_specific_profitability`: `inputSymbols` to `input_symbols`,
    `expirationDate` to `expiration_date`, `strikePrice` to `strike_price`, `optionType` to
    `option_type`, `typeProfit` to `type_profit`, `profitFloor` to `profit_floor`,
    `profitCeiling` to `profit_ceiling`.
  - `find_options_by_strike`: `inputSymbols` to `input_symbols`, `strikePrice` to
    `strike_price`, `optionType` to `option_type`.
  - `find_tradable_options`, `get_option_historicals`, `get_option_instrument_data`:
    `expirationDate` to `expiration_date`, `strikePrice` to `strike_price`, `optionType` to
    `option_type`.
  - `get_bank_account_info`, `unlink_bank_account`: `id` to `bank_id`.
  - `get_crypto_quote_from_id`: `id` to `crypto_id`.
  - `get_latest_price`: `inputSymbols` to `input_symbols`, `priceType` to `price_type`,
    `includeExtendedHours` to `include_extended_hours`.
  - `get_option_instrument_data_by_id`, `get_option_market_data_by_id`: `id` to `option_id`.
  - `load_account_profile`, `request_get`: `dataType` to `data_type`.
  - `login`: `expiresIn` to `expires_in`.
  - `order`, `order_buy_stop_limit`, `order_sell_stop_limit`: `limitPrice` to `limit_price`,
    `stopPrice` to `stop_price`, `timeInForce` to `time_in_force`, `extendedHours` to
    `extended_hours`.
  - `order_buy_crypto_by_price`, `order_sell_crypto_by_price`: `amountInDollars` to
    `amount_in_dollars`, `timeInForce` to `time_in_force`.
  - `order_buy_crypto_by_quantity`, `order_sell_crypto_by_quantity`,
    `order_option_credit_spread`, `order_option_debit_spread`, `order_option_spread`:
    `timeInForce` to `time_in_force`.
  - `order_buy_crypto_limit`, `order_sell_crypto_limit`: `limitPrice` to `limit_price`,
    `timeInForce` to `time_in_force`.
  - `order_buy_crypto_limit_by_price`, `order_sell_crypto_limit_by_price`: `amountInDollars`
    to `amount_in_dollars`, `limitPrice` to `limit_price`, `timeInForce` to `time_in_force`.
  - `order_buy_fractional_by_price`, `order_sell_fractional_by_price`: `amountInDollars` to
    `amount_in_dollars`, `timeInForce` to `time_in_force`, `extendedHours` to
    `extended_hours`.
  - `order_buy_fractional_by_quantity`, `order_sell_fractional_by_quantity`,
    `order_buy_market`, `order_sell_market`: `timeInForce` to `time_in_force`,
    `extendedHours` to `extended_hours`.
  - `order_buy_limit`, `order_sell_limit`: `limitPrice` to `limit_price`, `timeInForce` to
    `time_in_force`, `extendedHours` to `extended_hours`.
  - `order_buy_option_limit`, `order_sell_option_limit`: `positionEffect` to
    `position_effect`, `creditOrDebit` to `credit_or_debit`, `expirationDate` to
    `expiration_date`, `optionType` to `option_type`, `timeInForce` to `time_in_force`.
  - `order_buy_option_stop_limit`, `order_sell_option_stop_limit`: `positionEffect` to
    `position_effect`, `creditOrDebit` to `credit_or_debit`, `limitPrice` to `limit_price`,
    `stopPrice` to `stop_price`, `expirationDate` to `expiration_date`, `optionType` to
    `option_type`, `timeInForce` to `time_in_force`.
  - `order_buy_stop_loss`, `order_sell_stop_loss`: `stopPrice` to `stop_price`,
    `timeInForce` to `time_in_force`, `extendedHours` to `extended_hours`.
  - `order_buy_trailing_stop`, `order_sell_trailing_stop`: `trailAmount` to `trail_amount`,
    `trailType` to `trail_type`, `timeInForce` to `time_in_force`, `extendedHours` to
    `extended_hours`.
  - `order_crypto`: `quantityOrPrice` to `quantity_or_price`, `amountIn` to `amount_in`,
    `limitPrice` to `limit_price`, `timeInForce` to `time_in_force`.
- Breaking: these functions take only their first parameters by position. Pass the rest by
  name:
  - `login`: everything after `password`.
  - `request_post`: everything after `payload`.
  - `find_options_by_specific_profitability`: everything after `input_symbols`.
  - `get_option_historicals`: everything after `option_type`.
  - `order`: everything after `side`.
  - `order_buy_market`, `order_sell_market`, `order_buy_fractional_by_quantity`,
    `order_sell_fractional_by_quantity`: everything after `quantity`.
  - `order_buy_fractional_by_price`, `order_sell_fractional_by_price`: everything after
    `amount_in_dollars`.
  - `order_buy_limit`, `order_sell_limit`: everything after `limit_price`.
  - `order_buy_stop_loss`, `order_sell_stop_loss`, `order_buy_stop_limit`,
    `order_sell_stop_limit`: everything after `stop_price`.
  - `order_buy_trailing_stop`, `order_sell_trailing_stop`: everything after `trail_amount`.
  - `order_buy_option_limit`, `order_sell_option_limit`, `order_buy_option_stop_limit`,
    `order_sell_option_stop_limit`: everything after `symbol`, including the required
    `quantity`, `expiration_date` and `strike`.
  - `order_option_spread`, `order_option_credit_spread`, `order_option_debit_spread`:
    everything after `spread`.
  - `order_crypto`: everything after `quantity_or_price`.
- Breaking: each module, such as `greenrobin_stocks.orders`, holds only its own functions
  and the ones it uses, and `from greenrobin_stocks import *` imports only the public
  functions. Import every function from `greenrobin_stocks`.
- Breaking: messages go to the `greenrobin_stocks` logger (Python's `logging`) instead of
  being printed, and the package attaches no handler. To see them, for example the
  app-approval and SMS prompts during `login`, attach one:
  `logging.basicConfig(level=logging.INFO)`. The `find_options_*` functions no longer draw
  a spinner on the terminal.
- Breaking: `login` stores the session as JSON in `robinhood<session_name>.session.json`,
  readable only by you (mode 0600). It ignores an old `robinhood*.pickle` file, so the first
  login after upgrading is a fresh one. You can delete the old file.
- Breaking: `login`'s `pickle_path` and `pickle_name` parameters are now `session_path` and
  `session_name`.
- Breaking: `update_session(key, None)` removes the header from the session instead of
  storing `None` in it. The requests sent are the same.

### Removed

- Breaking: the TD Ameritrade (`robin_stocks.tda`) and Gemini (`robin_stocks.gemini`) modules.
- Breaking: the package's `__author__`, `__email__` and `__license__` attributes. The
  installed distribution's metadata (`importlib.metadata`) holds the author and license.
- Breaking: the `cardType` parameter of `get_card_transactions` and the `priceType` parameter
  of `order_sell_fractional_by_quantity`. Neither had any effect.
- Breaking: `set_output` and `get_output`. Attach a `logging` handler to the
  `greenrobin_stocks` logger instead.

### Fixed

- Messages no longer hold account numbers, tokens, cookies, headers, response bodies or
  verification IDs. A URL in a message has no query string, and each part of its path that
  holds a digit reads `{id}`.
- `get_stock_quote_by_symbol` and `get_pricebook_by_symbol` return only the value `info`
  names. Before, they ignored `info` and returned the whole reply.
- `order_option_credit_spread` and `order_option_debit_spread` use the `time_in_force` and
  `account_number` you pass. Before, they looked up account `gtc` and sent no time in force.
- `login` returns `None` when Robinhood refuses the login with a reply that isn't JSON.
  Before, it raised `UnboundLocalError`.
- `filter_data` returns `None` and logs that the key is missing when `info` is set and the
  data is neither a list nor a dictionary. Before, it raised `UnboundLocalError`.
- `order_buy_trailing_stop` and `order_sell_trailing_stop` set the stop price from the
  extended-hours price only when `extended_hours` is True. Before, they used it whenever
  there was one, and with `extended_hours` True they also logged a warning about `price_type`.
- `get_margin_calls(symbol=...)` sends the symbol's instrument ID. Before, it raised
  `ValueError`.

[Unreleased]: https://github.com/Jartan-LLC/greenrobin-stocks/commits/main

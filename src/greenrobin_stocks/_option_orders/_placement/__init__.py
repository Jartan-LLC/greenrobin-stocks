"""Single-leg option order placement.

It imports the option-order vocabulary from
``greenrobin_stocks._option_orders._history``, never from ``greenrobin_stocks._option_orders``,
which imports this package.

Every name below is package-private: defined in its module, re-imported here, and exported
from no package. It binds only the names ``_spreads``, the slot's composition and the
placement tests import from this package. The single-leg order methods on both clients are
the mixins of ``methods``.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.
from greenrobin_stocks._option_orders._placement.bodies import (
    OrderLeg as OrderLeg,
    build_order_body as build_order_body,
)
from greenrobin_stocks._option_orders._placement.checks import (
    DIRECTIONS as DIRECTIONS,
    OPTION_TYPES as OPTION_TYPES,
    POSITION_EFFECTS as POSITION_EFFECTS,
    SIDES as SIDES,
    TIMES_IN_FORCE as TIMES_IN_FORCE,
    ContractTarget as ContractTarget,
    IdTarget as IdTarget,
    OrderKind as OrderKind,
    RawContract as RawContract,
    RawOptionId as RawOptionId,
    RawPrice as RawPrice,
    Side as Side,
    SingleLegArgs as SingleLegArgs,
    SingleLegSpec as SingleLegSpec,
    TimeInForce as TimeInForce,
    check_contract_target as check_contract_target,
    check_option_id as check_option_id,
    check_price as check_price,
    check_whole_quantity as check_whole_quantity,
    single_leg_order as single_leg_order,
)
from greenrobin_stocks._option_orders._placement.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._option_orders._placement.pipeline import (
    find_option as find_option,
    place_order as place_order,
    place_single_leg as place_single_leg,
    send_option_order as send_option_order,
)
from greenrobin_stocks._option_orders._placement.ticks import (
    check_multileg_tick as check_multileg_tick,
)

__all__: list[str] = []

CLIENT_DOC = """\
The option-order rules hold for every method that places an option order, the single-leg
``order_buy_option_*`` and ``order_sell_option_*`` methods and the spread methods, as each of
their docstrings says. A method's own docstring keeps what is its alone: its safety warnings,
the day-order expiry included, and the name and outcome of each error it raises.

A single-leg method without ``_by_id`` in its name finds its option as
``get_option_instrument_data`` does, from ``symbol``, ``expiration_date``, ``strike`` and
``option_type``. ``symbol`` is the underlying's symbol, trimmed and upper-cased by the lookup.
``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string; for a ``datetime``,
pass its ``.date()``. ``strike`` is a ``Decimal``, a ``str`` or an integral number greater
than zero, and ``option_type`` is ``"call"`` or ``"put"``. An order matches ``option_type``
exactly, so ``"Call"`` is refused, while the option reads trim and lower-case it. The contract
search finds active options only, so an option that isn't active raises
``OptionNotFoundError``, whether the order opens or closes.

The indexes SPX, NDX, VIX, RUT and XSP are taken too. A contract two of an index's chains list
raises ``AmbiguousOptionError``; order it with the method's ``_by_id`` twin.

A ``_by_id`` method reads its option as ``get_option_instrument_data_by_id`` does, an index
option's included. With ``position_effect="close"`` the order is sent whatever the option's
``state``, for Robinhood to accept or refuse; with ``"open"``, an option whose ``state`` isn't
``"active"`` raises ``InactiveOptionError``.

Each price of a limit or stop-limit order must be a positive whole number of cents. A single
leg's price must also be a multiple of the option's tick: of its ``below_tick`` for a price under
its ``cutoff_price``, and of its ``above_tick`` at or above it. Where the option gives no tick
for the price, a whole number of cents is the whole rule. A spread's net price follows the
spread rule below instead. The library never rounds a price: one off its tick is refused, and
each price is sent exactly as given.

A market order is sent with no price of the library's own: no limit, collar or price is added,
and it fills at the market price. It is good for the day by default, and ``"gtc"`` is refused
for it.

``quantity`` is a positive whole number, of contracts for a single leg and of spreads for a
spread. ``position_effect`` is ``"open"`` or ``"close"``. A single leg's direction follows its
side: a buy is sent as a debit and a sell as a credit. ``time_in_force`` is ``"gtc"`` (good till
cancelled), ``"gfd"`` (good for the day, the default), ``"ioc"`` or ``"opg"``.
``account_number`` names the account to place the order in; ``None`` uses the default account,
the one Robinhood marks or the only listed account.

An order that opens a position, or a spread leg that does, is refused with ``ValueError`` when
its option's ``tradability`` isn't ``"tradable"``, and raises ``IncompleteResponseError`` when
the option's record has none; a closing order is never refused on tradability.

``TypeError`` names an argument of the wrong type, such as a ``None``, ``float`` or ``bool``
number or a ``datetime`` expiration date; it is raised before any request. ``ValueError`` names
a refused value, such as a fractional quantity, a price off the option's tick, ``"gtc"`` on a
market order, or an ``account_number`` that isn't one of the listed accounts or matches two of
them only when letter case is ignored. A value checked against a read (the price tick, an
opening order's ``tradability``, an ``account_number``) is refused after that read, so the read
is sent but no order is; any other value is refused before any request.

``OptionNotFoundError`` means no option matches the contract or has the id, and
``AmbiguousOptionError`` that several match the contract. ``NoTradableChainError`` means the
symbol has no tradable option chain, and ``UnknownSymbolError`` that Robinhood doesn't know it.
``IncompleteResponseError`` means the option's record lacks a field the order needs: its ``id``
or ``url``, or for an opening order its ``tradability`` and, read by id, its ``state``.

Without ``account_number``, ``DefaultAccountError`` means Robinhood lists no account, or lists
several and marks none or several as the default. Before the order's POST,
``UnexpectedResponseError`` is raised when one of these holds. A page of the account listing
isn't a page of results, or links off Robinhood's hosts; or another read answered with something
other than what was asked for. ``UnreadableFieldError`` is raised before the POST when one of
these holds. A listed entry isn't a JSON object; or a read answered with a value a field can't
read, such as an ``is_default`` that can't be read (without ``account_number``), an
``account_number`` that isn't a string (given ``account_number``), or an account with no URL,
no number, a number that isn't ASCII letters and digits, or a URL that doesn't name its
number."""

"""Option spread placement.

It imports from ``greenrobin_stocks._option_orders._placement`` and
``greenrobin_stocks._option_orders._history``, never from ``greenrobin_stocks._option_orders``,
which imports this package.

A spread runs in stages: the leg keys and argument checks (``legs``), every leg checked before
any leg's request; the legs' lookups and the found-option checks (``resolution``); the
leg-underlying rule (``underlying``); and placement (``pipeline``). The find step with its
opening rule, and the account, body and send step, are placement's, the definitions the single
leg calls. Nothing is exported from the package.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.
from greenrobin_stocks._option_orders._spreads.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)

__all__: list[str] = []

CLIENT_DOC = """\
A spread, placed with ``order_option_spread``, ``order_option_credit_spread`` or
``order_option_debit_spread``, is two or more option legs at one net price, sent in the order
given. Each leg is a mapping that names its option either by ``option_id`` or by its contract,
``expiration_date``, ``strike`` and ``option_type``, not both; a leg's contract takes the
values a single leg's contract takes. Every leg also gives ``effect`` (``"open"`` or
``"close"``), ``action`` (``"buy"`` or ``"sell"``) and ``ratio_quantity`` (a positive whole
number of contracts per spread); any other key is refused. Each leg's option comes from the
option lookup, by contract or by id. A leg named by id must be an option on ``symbol``'s
tradable chain, the chain a leg by contract is searched on: its ``chain_id`` must equal, letter
case aside, the ``tradable_chain_id`` of ``symbol``'s instrument, which costs one read of the
instrument, sent only when a leg is named by id. A leg named by id with ``effect`` ``"close"``
is taken whatever its option's ``state``, for Robinhood to accept or refuse the order; one with
``effect`` ``"open"`` whose option isn't active raises ``InactiveOptionError``. ``direction`` is
``"credit"`` or ``"debit"``.

On an index spread, a leg by id may name an option on any of the chains the index lists (an SPX
spread takes an SPXW option); a contract leg two of the index's chains list raises
``AmbiguousOptionError``.

A spread's price is its net price, a positive whole number of cents. Below 3.00 it must also be
a multiple of the coarsest tick the legs give at that price: each leg's ``min_ticks`` gives its
tick for the net price, and the largest of them holds, so an SPX spread, whose legs tick in 0.05
below 3.00, is refused at 1.03 and sent at 1.05. A leg whose ``min_ticks`` gives no tick at that
price (absent, zero or negative, or no cutoff and unequal ticks) is left out, and with none
giving one whole cents is the whole rule. This is checked after the legs' lookups and before
the account read, so a refused spread sends no order. At or above 3.00 only whole cents is
checked: which tick Robinhood holds such a net price to is unconfirmed, and it may refuse one at
the POST. The library never rounds a price; it sends the one given.

The library sends a spread as given, without checking the account's options level;
``load_account_profile(account_number=...)`` gives that level as ``effective_option_level``.
The Limitations page's "Option spread orders" section gives the level Robinhood requires for
spreads.

A spread's ``TypeError`` also covers a ``spread`` that is a ``str`` or a mapping and a leg that
isn't a mapping. Its ``ValueError`` also covers fewer than two legs, an unknown leg key, a leg
giving both ``option_id`` and its contract, two legs whose lookups found the same option, a net
price off the rule above, and a leg by id whose option isn't on ``symbol``'s tradable chain (on
an index spread, not on a chain the index lists)."""

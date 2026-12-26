"""Order machinery every order area shares, owned by none of them.

The choice checks (``choices``) reach further: the account-history, bank, market-data and
option-quote reads use them too.

Package-private: nothing here is exported. The package imports nothing at package level. The
argument checks ``choices`` and ``ids`` and the open-order window (``window``) import only the
standard library. The argument check ``increments`` also imports ``_core``, which imports no
other slot, so any slot can import all four without an import cycle.
"""

"""Order machinery every order area shares, owned by none of them.

The choice checks (``choices``) serve reads in other areas too.

Package-private: nothing here is exported. The package imports nothing at package level. The
argument checks ``choices`` and ``ids`` and the open-order window (``window``) import only the
standard library. The argument check ``increments`` also imports ``_core``, which imports no
other slot, so any slot can import all four without an import cycle.
"""

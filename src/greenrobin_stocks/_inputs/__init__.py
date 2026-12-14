"""The rules for the numbers, dates and times a caller passes, owned by no slot.

Package-private: nothing here is exported. The package imports nothing at package level, and
its modules (``numeric_input``, ``time_input``) import only the standard library, so the model
base and any slot can import them without an import cycle.
"""

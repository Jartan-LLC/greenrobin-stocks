"""The rules for the values a caller passes, owned by no slot.

``numeric_input`` holds the rules for numbers, ``time_input`` those for dates and times,
``text_input`` the checks on a text, ``flag_input`` the check on a flag, and ``path_input`` the
checks on a directory or file name and the probe of the file a save replaces.

Package-private: nothing here is exported. The package imports nothing at package level, and
its modules import only the standard library, so the model base and any slot can import them
without an import cycle.
"""

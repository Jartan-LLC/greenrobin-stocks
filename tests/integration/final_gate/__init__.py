"""The final-gate tool: it places real orders on the owner's Robinhood account.

It runs only by its own command, ``python -m tests.integration.final_gate``, with the owner
present to approve each order; ``make check``, ``make test`` and ``make test-integration``
never run it. The run-sheet, ``tests/integration/final_gate_run_sheet.md``, lists its steps
in order. Importing the package does nothing.
"""

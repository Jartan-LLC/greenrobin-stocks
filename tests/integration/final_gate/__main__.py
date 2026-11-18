"""Start the final-gate tool: it places real orders on the owner's Robinhood account.

Run it only with the owner present, at the final gate. Each order shows its exact request
on an approval screen first, and is sent only when the owner types ``approve``; any other
answer declines it. ``make check``, ``make test`` and ``make test-integration`` never run
the tool, and no agent does.

From the checkout root, with the operator's stored session in place, type on one line::

    python -m tests.integration.final_gate --stock SYMBOL --fractional-stock SYMBOL
        --option-id ID --xsp-option-id ID --crypto-pair PAIR [--account NUMBER]
        [--product-contract PRODUCT=ID ...]

and, for the crypto section alone::

    python -m tests.integration.final_gate --crypto-only --crypto-pair PAIR [--account NUMBER]

``--account`` names the gate account by its number; without it the run acts on the account
the listing marks as default. ``--product-contract`` names the contract of one R-50
product's order and is repeated per product. A missing instrument stops the run before any
order, naming its role. When the stored session can't be renewed, the tool stops before any
read and names the setup command to run.

The run-sheet, ``tests/integration/final_gate_run_sheet.md``, lists the tool's steps in
order, each with its purpose, safeguard and expected answer, and says how to choose the
instruments.
"""

import sys

from greenrobin_stocks import Client
from greenrobin_stocks._core.clock import SystemClock
from tests.integration.final_gate import command
from tests.integration.final_gate.gate import Gate, gated_http_client


def main() -> int:
    """Run the tool on the real terminal, network and clock.

    Returns:
        The run's exit code.
    """
    gate = Gate(sys.stdin, sys.stdout)
    http_client = gated_http_client(gate)
    client = Client(http_client=http_client)
    try:
        return command.launch(
            sys.argv[1:],
            client=client,
            gate=gate,
            stdin=sys.stdin,
            stdout=sys.stdout,
            clock=SystemClock(),
        )
    finally:
        client.close()
        http_client.close()


if __name__ == "__main__":
    raise SystemExit(main())

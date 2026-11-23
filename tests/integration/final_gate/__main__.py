"""Start the final-gate tool: it places real orders on the owner's Robinhood account.

Run it only with the owner present, at the final gate. Each order shows its exact request
on an approval screen first, and is sent only when the owner types ``approve``; any other
answer declines it. ``make check``, ``make test`` and ``make test-integration`` never run
the tool.

From the checkout root, with the owner's stored session in place, run::

    python -m tests.integration.final_gate [--account NUMBER] [--stock SYMBOL] \
        [--fractional-stock SYMBOL] [--option-id ID] [--xsp-option-id ID] \
        [--xsp-spread-option-id ID] [--crypto-pair PAIR] [--product-contract PRODUCT=ID ...]

and, for the crypto section alone::

    python -m tests.integration.final_gate --only crypto [--crypto-pair PAIR] [--account NUMBER]

A run places orders only in the sections the changes since the last passing run reach;
``--only SECTION``, repeated per section, chooses them instead. ``--account`` names the gate
account by its number; without it the run acts on the account the listing marks as default.
The tool picks the instrument of each role no flag names, and shows every role's instrument
on one confirmation screen before any order.
``--product-contract`` names the contract of one product's order and is repeated per
product. When the stored session can't be renewed, the tool stops before any read and names
the setup command to run.

The run sheet, ``tests/integration/final_gate_run_sheet.md``, lists the tool's steps in
order, each with its purpose, safeguard and expected answer, and gives the rule the picks
follow.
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
            clock=SystemClock(),
        )
    finally:
        client.close()
        http_client.close()


if __name__ == "__main__":
    raise SystemExit(main())

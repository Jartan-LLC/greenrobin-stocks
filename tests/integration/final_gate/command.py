"""The final-gate tool's command: its options, and the live login before the run.

``parse_arguments`` maps the command's options into :class:`RunArguments`; every option is
optional, so the run itself names a missing role. ``launch`` parses them, logs the client in
through the live support, and stops with the setup message when the stored session can't be
renewed, before any read; otherwise it runs the steps with the collected R-50 product steps.
"""

import argparse
from collections.abc import Callable, Sequence
from typing import Final, TextIO

from greenrobin_stocks import Client, FullLoginRequiredError
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.products import collect_product_steps
from tests.integration.final_gate.run import STOP_EXIT, RunArguments, run
from tests.integration.live_login import SETUP_MESSAGE, SessionStop, log_in

_START_COMMAND: Final = "python -m tests.integration.final_gate"


def _product_contract(value: str) -> tuple[str, str]:
    product, separator, contract = value.partition("=")
    if not (separator and product and contract):
        msg = "expected PRODUCT=ID"
        raise argparse.ArgumentTypeError(msg)
    return product, contract


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=_START_COMMAND,
        description="Run the final gate's orders, each approved by the owner.",
    )
    parser.add_argument("--stock", help="the stock of the resting buys and the penny round trip")
    parser.add_argument("--fractional-stock", help="the stock of the fractional round trip")
    parser.add_argument("--option-id", help="the equity option contract's id")
    parser.add_argument("--xsp-option-id", help="the XSP option contract's id, for R-7's order")
    parser.add_argument("--crypto-pair", help="the crypto pair's asset code")
    parser.add_argument(
        "--account", help="the gate account's number; the listing's default without it"
    )
    parser.add_argument(
        "--crypto-only",
        action="store_true",
        help="run the account reads and the crypto section only",
    )
    parser.add_argument(
        "--product-contract",
        action="append",
        default=[],
        type=_product_contract,
        metavar="PRODUCT=ID",
        help="the contract an R-50 product's order is placed on; repeat it per product",
    )
    return parser


def parse_arguments(argv: Sequence[str]) -> RunArguments:
    """Map the command's options into the run's arguments.

    Args:
        argv: The command's arguments, without the program name.

    Returns:
        The instruments, the gate account and the mode, each role ``None`` when not named.

    Raises:
        SystemExit: An option is unknown or malformed, or a product's contract is named
            twice; argparse writes the usage and the error to standard error.
    """
    parser = _parser()
    options = parser.parse_args(list(argv))
    pairs: list[tuple[str, str]] = options.product_contract
    contracts = dict(pairs)
    if len(contracts) != len(pairs):
        parser.error("a product's contract is named more than once")
    return RunArguments(
        stock=options.stock,
        fractional_stock=options.fractional_stock,
        option_id=options.option_id,
        xsp_option_id=options.xsp_option_id,
        account_number=options.account,
        product_contracts=contracts,
        crypto_pair=options.crypto_pair,
        crypto_only=options.crypto_only,
    )


def launch(  # noqa: PLR0913 -- the core's collaborators, and the login (parent AD-5)
    argv: Sequence[str],
    *,
    client: Client,
    gate: Gate,
    stdin: TextIO,
    stdout: TextIO,
    clock: Clock,
    login: Callable[[Client], None] = log_in,
) -> int:
    """Parse ``argv``, log ``client`` in, and run the final gate's steps on it.

    Args:
        argv: The command's arguments, without the program name.
        client: A logged-out client storing its session where the live login reads it, its
            HTTP client passing each request to ``gate``.
        gate: The approval gate.
        stdin: The owner's input.
        stdout: Where the setup message, the step lines and the closing lists go.
        clock: The clock every wait reads and advances.
        login: Logs ``client`` in from its stored session or raises ``SessionStop``.

    Returns:
        The run's exit code, or :data:`STOP_EXIT` when the stored session can't be renewed.
    """
    arguments = parse_arguments(argv)
    try:
        login(client)
    except (SessionStop, FullLoginRequiredError):
        stdout.write(f"{SETUP_MESSAGE}\n")
        stdout.flush()
        return STOP_EXIT
    return run(
        arguments,
        client=client,
        gate=gate,
        stdin=stdin,
        stdout=stdout,
        clock=clock,
        product_steps=collect_product_steps(),
    )

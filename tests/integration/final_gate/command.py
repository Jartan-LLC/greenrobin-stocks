"""The final-gate tool's command: its options, and the live login before the run.

``parse_arguments`` maps the command's options into :class:`RunArguments`; every option is
optional, and the run picks the instrument of a role no option names. ``launch`` parses
them, logs the client in through the live support, and stops with the setup message when
the stored session can't be renewed, before any read; otherwise it reads the run's sections
from the checkout's changes, runs the steps with the collected product steps, and moves the
passing tag after a run that exits 0 with every step of its chosen sections run.
"""

import argparse
import dataclasses
from collections.abc import Callable, Sequence
from typing import Final, cast

from greenrobin_stocks import Client, FullLoginRequiredError
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.products import collect_product_steps
from tests.integration.final_gate.run import STOP_EXIT, RunArguments, run_ended
from tests.integration.final_gate.selection import Git, read_selection, record_pass, run_git
from tests.integration.final_gate.steps import GateSection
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
    parser.add_argument(
        "--stock", help="the stock of the resting buys and the penny round trip; SPY without it"
    )
    parser.add_argument(
        "--fractional-stock", help="the stock of the fractional round trip; SPY without it"
    )
    parser.add_argument(
        "--option-id", help="the equity option contract's id; picked on the stock without it"
    )
    parser.add_argument(
        "--xsp-option-id",
        help=(
            "the XSP option contract's id, for the XSP orders and the read-only option checks;"
            " picked without it"
        ),
    )
    parser.add_argument(
        "--xsp-spread-option-id",
        help=(
            "the id of the XSP contract the debit spread sells; it buys --xsp-option-id;"
            " picked without it"
        ),
    )
    parser.add_argument("--crypto-pair", help="the crypto pair's asset code; BTC without it")
    parser.add_argument(
        "--account", help="the gate account's number; the listing's default without it"
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        type=GateSection,
        choices=list(GateSection),
        metavar="SECTION",
        help=(
            "run only this section's steps, repeated per section, whatever changed: "
            + ", ".join(section.value for section in GateSection)
            + "; the read-only checks always run"
        ),
    )
    parser.add_argument(
        "--product-contract",
        action="append",
        default=[],
        type=_product_contract,
        metavar="PRODUCT=ID",
        help=(
            "the contract a product's order is placed on; repeat it per product."
            " 4.0.0 ships no product module, so it names nothing to place"
        ),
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
        xsp_spread_option_id=options.xsp_spread_option_id,
        account_number=options.account,
        product_contracts=contracts,
        crypto_pair=options.crypto_pair,
        only=frozenset(cast("list[GateSection]", options.only)),
    )


def launch(  # noqa: PLR0913 -- the run's collaborators, each replaced offline
    argv: Sequence[str],
    *,
    client: Client,
    gate: Gate,
    clock: Clock,
    login: Callable[[Client], None] = log_in,
    git: Git = run_git,
) -> int:
    """Parse ``argv``, log ``client`` in, and run the final gate's steps on it.

    Args:
        argv: The command's arguments, without the program name.
        client: A logged-out client storing its session where the live login reads it, its
            HTTP client passing each request to ``gate``.
        gate: The approval gate, whose ``stdin`` and ``stdout`` the run reads and writes; the
            setup message goes to its ``stdout`` too.
        clock: The clock every wait reads and advances.
        login: Logs ``client`` in from its stored session or raises ``SessionStop``.
        git: Runs ``git`` in the checkout, to read the changes and move the passing tag.

    Returns:
        The run's exit code, or :data:`STOP_EXIT` when the stored session can't be renewed.
        After a run that exits 0, a line says whether the passing tag moved, and why not.
    """
    arguments = parse_arguments(argv)
    try:
        login(client)
    except (SessionStop, FullLoginRequiredError):
        gate.stdout.write(f"{SETUP_MESSAGE}\n")
        gate.stdout.flush()
        return STOP_EXIT
    selection = read_selection(arguments.only, git)
    ended = run_ended(
        dataclasses.replace(arguments, selection=selection),
        client=client,
        gate=gate,
        clock=clock,
        product_steps=collect_product_steps(),
    )
    if ended.code == 0:
        gate.stdout.write(f"{record_pass(selection, git, not_run=ended.not_run)}\n")
        gate.stdout.flush()
    return ended.code

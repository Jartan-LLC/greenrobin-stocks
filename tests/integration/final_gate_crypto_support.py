"""Scripted final-gate runs, one section's or the whole run's, for the tests that run the gate."""

import dataclasses
from dataclasses import dataclass
from typing import Any

from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.run import run
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.steps import GateSection
from tests.integration.final_gate_offline import (
    FINAL_GATE_BANK_LINK,
    FINAL_GATE_CRYPTO_QUOTE,
    FINAL_GATE_GATE_NUMBER,
    FinalGateFactory,
    FinalGateRun,
    FinalGateScenario,
    FinalGateScenarioFactory,
    with_transfer_gate,
)

CRYPTO_ONLY = selecting({GateSection.CRYPTO}, "--only")
"""The selection ``--only crypto`` gives."""

APPROVE = f"{APPROVAL_WORD}\n"


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run: its collaborators and exit code, and the scenario it ran."""

    scenario: FinalGateScenario

    def screen_of(self, name: str) -> list[str]:
        (found,) = [block for block in self.screens if f"step: {name}" in block]
        return found


def start(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    typed: str = APPROVE * 3,
    *,
    terminal: bool = True,
    crypto_only: bool = True,
    **overrides: Any,
) -> Ran:
    """Run a scenario, by default for the crypto section alone, the pair priced."""
    overrides.setdefault("crypto_quote", FINAL_GATE_CRYPTO_QUOTE)
    scenario = scenario_factory(**overrides)
    setup = setup_factory(typed, terminal=terminal, confirm=APPROVAL_WORD)
    selection = CRYPTO_ONLY if crypto_only else scenario.arguments.selection
    arguments = dataclasses.replace(scenario.arguments, selection=selection)
    code = run(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        product_steps=(),
    )
    return Ran(setup, code, scenario)


FULL_RUN_APPROVALS = 9 + 4 + 1 + 2 + 2 + 2 + 1 + 3
"""The full run's screens: the resting orders, the round trips' buys and sells, the no crypto
account check, the deposit's and the withdrawal's refusal checks and their default-account rows,
the internal transfer's two and the single-leg XSP orders; the spreads skip on the cash
account."""


def full_run(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    **overrides: Any,
) -> Ran:
    """A cash account, no crypto account, every order accepted, the deposit's link usable."""
    return start(
        setup_factory,
        scenario_factory,
        APPROVE * FULL_RUN_APPROVALS,
        crypto_only=False,
        accounts=with_transfer_gate(type="cash", effective_option_level="option_level_2"),
        named_account=FINAL_GATE_GATE_NUMBER,
        bank_links=[FINAL_GATE_BANK_LINK],
        **overrides,
    )

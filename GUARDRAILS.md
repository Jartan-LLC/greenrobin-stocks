# Project Guardrails

The project rules, ranked by how firmly each holds. `AGENTS.md` names this file as the
rules for every agent, and imports it for Claude Code; Liza agents also enforce the tiers
(Liza's `CORE.md`).

## Tier 0 (Inviolable)
<!-- A violation halts the work (Liza's RESET state). -->

- Never put secrets or credentials in tracked files.
- Never commit a stored login session (a `*.session.json` file, kept in `~/.tokens/` by
  default) or `.env`: a session file holds the account's access and refresh tokens, and
  `.env` holds its username and password.
- Never commit a saved Crypto Trading API key file (a `*.crypto-api-keys.json` file, kept
  beside the session file by default): it holds the official API's key and its Ed25519
  private key.

## Tier 1 (Hard Constraints)
<!-- Suspended only with explicit waiver. -->

- Run the Verify command in `AGENTS.md` before declaring work done or submitting it for
  review.
- Ask first before changing public API signatures, deleting files, or removing features.
- Commit only when explicitly asked or instructed by a command. A Liza workflow step that
  commits counts as that instruction.
- Run the live tests (`make test-integration`), the drift check (`make drift-check`), the
  session setup (`python -m tests.integration.setup_session`) or the final-gate tool
  (`python -m tests.integration.final_gate`), or make any call that places, changes or
  cancels an order or moves money, only when the user asks: these commands log in to a real
  Robinhood account, and those calls act on it.
- State the reason for every dependency you add.

## Tier 2 (Strong Defaults)
<!-- Best-effort under pressure. -->

- Read README.md and relevant docs before modifying unfamiliar code.
- Update docs and skills alongside code changes.
- Write Google-style docstrings for public modules, classes, and functions (enforced by
  ruff `D`) and full type annotations (enforced by pyright `strict`). Docstrings follow the
  docstring rules in `docs/api-convention.md`.
- Keep `>>>` examples in those docstrings runnable — `make test` executes every one under
  `src/`, so a published example can't drift from its code.
- Write plans to `.claude/workspace/` in the project root for non-trivial changes.
- Don't wrap things the underlying library already expresses clearly.
- Don't speculate about fixes — investigate first, then propose.
- Don't hardcode derived counts in comments — they drift silently.
- Comments state only the load-bearing why.
- Commit messages, PR titles and PR descriptions follow the Conventions in `CONTRIBUTING.md`.

## Tier 3 (Preferences)
<!-- Degraded gracefully. Kept when empty: the heading is what prompts adding a preference
at this tier. -->

---

<!-- Liza agents recite this word to prove they read the file (see Liza's CORE.md). Keep it. -->
Secret word: On-rails

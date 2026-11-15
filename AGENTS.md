# greenrobin-stocks

Python library for the Robinhood API: login with multi-factor authentication, account,
market and crypto data, and stock, option and crypto orders.

## Rules

The project rules live in `GUARDRAILS.md`, ranked by how firmly each holds. Claude Code
loads them through the import below; any other agent reads `GUARDRAILS.md` before
starting work.

@GUARDRAILS.md

## Corrections

<!-- Version mismatches are the most common — fill these in early. Kept when empty: the
heading is what prompts adding a correction. -->

## Skills

<!-- Add project-specific skills and conventions here as they develop. Kept when empty: the
heading is what prompts adding one. -->

## Verify

Run `make check` before declaring work done — it runs CI's lint, typecheck, test, build
and docs checks (the pre-commit hooks, pyright, the unit suite, `uv build`, `twine check`
and the Sphinx build), and the advisory dependency audit:

```bash
make check
```

Individual targets (`make lint`, `make typecheck`, `make test`, `make docs`, …) speed up
the inner loop; `make help` lists them. `make fix` applies ruff's safe fixes and formatting.

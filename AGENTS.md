# greenrobin-stocks

An unofficial Python client for Robinhood's private API and its official Crypto Trading API. Log
in, read account, market, crypto and futures data, place stock, option and crypto orders, and
stream live quotes.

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
and docs checks (the pre-commit hooks, pyright, the unit suite, the public-signature check
against the last release tag, two builds compared byte for byte, `twine check` and the Sphinx
build), and the advisory dependency audit:

```bash
make check
```

Individual targets (`make lint`, `make typecheck`, `make test`, `make docs`, …) speed up
the inner loop; `make help` lists them. `make fix` applies ruff's safe fixes and formatting.

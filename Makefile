# Task runner for the local dev loop. Run `make` or `make help` to list targets.
.PHONY: help install lint fix typecheck test test-versions test-integration drift-check docs check all

# Every target uses this checkout's .venv, which `make install` creates. It is put on
# PATH unconditionally, so a recipe finds the tools the moment the .venv exists, even in
# the run that creates it. UV_SYSTEM_PYTHON would send `uv pip install` to the system
# Python instead.
export VIRTUAL_ENV := $(CURDIR)/.venv
export PATH := $(VIRTUAL_ENV)/bin:$(PATH)
unexport UV_SYSTEM_PYTHON

# The unit suite's coverage floor (#68), a whole percent. It never rises on its own; raise
# it by hand.
COVERAGE_FLOOR := 99
# Precision 2 compares the total to the hundredth: at the default 0, 90.6 rounds up and passes 91.
COVERAGE_ARGS = --cov --cov-report=term:skip-covered --cov-precision=2 --cov-fail-under=$(COVERAGE_FLOOR)
PYTHON_VERSIONS := 3.11 3.12 3.13 3.14

help:  ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-17s %s\n", $$1, $$2}'

# --inexact keeps what the second step installs (the gate tools) across later syncs.
# pre-commit install refuses a checkout without git or with core.hooksPath set, which Liza
# sets in task worktrees.
install:  ## Install the project, its dev and docs groups, and the gate tools into .venv, then wire the pre-commit hook
	uv sync --locked --all-groups --inexact
	uv pip install --python .venv -r ci/requirements.txt
	@if ! git rev-parse --git-dir >/dev/null 2>&1; then :; \
	elif [ -n "$$(git config core.hooksPath)" ]; then echo "core.hooksPath is set; skipping pre-commit install"; \
	else pre-commit install; fi

lint:  ## Lint all files via pre-commit
	pre-commit run --all-files

# A hook run that rewrites files exits 1; the rerun passes unless a finding or error remains.
fix:  ## Apply ruff's safe fixes and formatting via its pre-commit hooks (git-tracked files: `git add` new ones first)
	pre-commit run ruff-check --all-files || pre-commit run ruff-check --all-files
	pre-commit run ruff-format --all-files || pre-commit run ruff-format --all-files

typecheck:  ## Static type check (pyright, strict)
	pyright

test:  ## Run the unit suite (matches CI: excludes integration-marked tests) and fail below the coverage floor
	pytest -m "not integration" $(COVERAGE_ARGS)

# Each version gets its own environment outside the checkout and runs through it: the
# exported VIRTUAL_ENV and PATH point at .venv, which must stay as it is. The docs group,
# which the tests that build pages with Sphinx need, needs the Python set by its own
# `requires-python`, under [tool.uv.dependency-groups] in pyproject.toml.
test-versions:  ## Run the unit suite, coverage floor included, under each supported Python (uv fetches a missing one)
	@tmp=$$(mktemp -d) || exit 1; trap 'rm -rf "$$tmp"' EXIT; trap 'exit 130' INT TERM; failed=; \
	for v in $(PYTHON_VERSIONS); do \
	  env="$$tmp/$$v"; echo "=== Python $$v"; \
	  if UV_PROJECT_ENVIRONMENT="$$env" uv sync --locked --python "$$v" $$([ "$$v" = 3.11 ] || echo --group docs) --quiet \
	    && "$$env/bin/python" -VV \
	    && VIRTUAL_ENV="$$env" PATH="$$env/bin:$$PATH" COVERAGE_FILE="$$tmp/$$v.coverage" \
	       "$$env/bin/python" -m pytest -m "not integration" $(COVERAGE_ARGS); \
	  then echo "=== Python $$v: passed"; \
	  else echo "=== Python $$v: FAILED"; failed="$$failed $$v"; fi; \
	done; \
	if [ -n "$$failed" ]; then echo "Failed under Python:$$failed"; exit 1; fi; \
	echo "Passed under Python: $(PYTHON_VERSIONS)"

test-integration:  ## Run the live tests against a real Robinhood account, by hand only: make test-integration ARGS='-k get_historical_portfolio'
	pytest -m integration $(ARGS)

drift-check:  ## Read-only live check of the API against the models, on the owner's machine, never in CI: tests/integration/final_gate_run_sheet.md
	PYTHONDONTWRITEBYTECODE=1 python -m pytest -m integration -p no:cacheprovider -p tests.integration.drift_plugin tests/integration/test_live.py::test_read

docs:  ## Build the docs site, warnings-as-errors
	sphinx-build -W -b html docs docs/_build/html

check:  ## Run CI's lint, typecheck, test, build and docs checks, and the advisory audit
	$(MAKE) lint typecheck test
	python -m tests.signature_check.check
	python -m tests.reproducible_build.check
	python -m twine check dist/*
# Advisory, as in CI: known vulnerabilities are reported without failing the gate.
	-pip-audit
	$(MAKE) docs

all: check  ## Alias for `check`

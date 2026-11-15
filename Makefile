# Task runner for the local dev loop. Run `make` or `make help` to list targets.
.PHONY: help install typecheck test test-integration check all

# Every target uses this checkout's .venv, which `make install` creates. It is put on
# PATH unconditionally, so a recipe finds the tools the moment the .venv exists, even in
# the run that creates it. UV_SYSTEM_PYTHON would send `uv pip install` to the system
# Python instead.
export VIRTUAL_ENV := $(CURDIR)/.venv
export PATH := $(VIRTUAL_ENV)/bin:$(PATH)
unexport UV_SYSTEM_PYTHON

help:  ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-17s %s\n", $$1, $$2}'

# --inexact keeps what the second step installs (the gate tools) across later syncs.
install:  ## Install the project, its dev and docs groups, and the gate tools into .venv
	uv sync --locked --all-groups --inexact
	uv pip install --python .venv -r ci/requirements.txt

typecheck:  ## Static type check (pyright, strict)
	pyright

test:  ## Run the unit suite (matches CI: excludes integration-marked tests)
	pytest -m "not integration"

test-integration:  ## Run the live tests against a real Robinhood account, by hand only: make test-integration ARGS='-k TestStocks'
	pytest -m integration $(ARGS)

check:  ## Run CI's typecheck, test and build checks, and the advisory audit
	$(MAKE) typecheck test
	uv build
	python -m twine check dist/*
# Advisory, as in CI: known vulnerabilities are reported without failing the gate.
	-pip-audit

all: check  ## Alias for `check`

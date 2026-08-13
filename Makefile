.PHONY: install lint format typecheck test coverage check cdk-synth demo demo-duplicate demo-transient-failure demo-permanent-failure demo-malformed demo-replay

PYTHON ?= python3
export JSII_RUNTIME_PACKAGE_CACHE := $(CURDIR)/.cache/jsii

install:
	$(PYTHON) -m pip install -e '.[dev]'

lint:
	$(PYTHON) -m ruff check .

format:
	$(PYTHON) -m ruff format .

typecheck:
	$(PYTHON) -m mypy

test:
	$(PYTHON) -m pytest

coverage:
	$(PYTHON) -m pytest --cov=rep --cov-report=term-missing

cdk-synth:
	$(PYTHON) -m infra.cdk.app

check: lint typecheck test cdk-synth

demo:
	$(PYTHON) -m rep.demo success

demo-duplicate:
	$(PYTHON) -m rep.demo duplicate

demo-transient-failure:
	$(PYTHON) -m rep.demo transient

demo-permanent-failure:
	$(PYTHON) -m rep.demo permanent

demo-malformed:
	$(PYTHON) -m rep.demo malformed

demo-replay:
	$(PYTHON) -m rep.demo replay

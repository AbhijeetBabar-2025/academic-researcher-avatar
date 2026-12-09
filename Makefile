# Avatar Harness task runner. Requires bash and jq.
SHELL := /bin/bash
PY ?= $(shell [ -x .venv/bin/python ] && echo .venv/bin/python || echo python3)
SCRIPTS := $(shell find kernel scripts tests avatars -name '*.sh' -not -path './.git/*')
JSON := $(shell find . -name '*.json' -not -path './.git/*' -not -path './.harness/*')
LISTS := $(wildcard feature_list.json) $(filter-out avatars/_template/%,$(wildcard avatars/*/feature_list.json))

.PHONY: setup lint test test-core test-sh test-py golden validate check vcr status minimal refdoc

# Tests answer from fixture files; a test that forgets its fixture gets "no fixture for ..." instead of the network.
test-core test-sh test-py golden: export ARA_FIXTURES ?= $(CURDIR)/tests/fixtures/empty.json

setup: ## Check tools and make sure an avatar is active
	@command -v jq >/dev/null || { echo "jq missing: brew install jq"; exit 1; }
	@chmod +x $(SCRIPTS)
	@[ -L .harness/active ] || bash scripts/avatar.sh switch work
	@echo "setup ok"

lint: ## Layer 1: bash syntax and JSON validity
	@for f in $(SCRIPTS); do bash -n "$$f" || { echo "syntax error: $$f"; exit 1; }; done
	@for f in $(JSON); do jq empty "$$f" 2>/dev/null || { echo "invalid JSON: $$f"; exit 1; }; done
	@for f in $$(find ara -name '*.py'); do $(PY) -m py_compile "$$f" || { echo "syntax error: $$f"; exit 1; }; done
	@echo "lint ok"

test-core: ## Core suite, each avatar's tests, project tests
	@bash tests/run.sh
	@bash scripts/test-avatars.sh
	@bash tests/project.sh

test-sh: ## Ported scholar tests (tests/sh/*.sh)
	@for f in tests/sh/*.sh; do bash $$f || exit 1; done

test-py: ## Python unit tests
	@$(PY) -m unittest discover -s tests/py -t .

golden: ## The golden run alone: a fixture run from intake to export (test-py runs it too)
	@$(PY) -m unittest tests.py.test_golden_run

test: test-core test-sh test-py ## Layer 2: behaviour tests

validate: ## Every avatar meets the contract
	@bash scripts/avatar.sh validate --all

check: lint validate test ## Layer 3: full pipeline; must exit 0

vcr: ## Verified completion rate per feature list (L07)
	@for f in $(LISTS); do jq -r --arg f "$$f" '[.features[] | select(.state == "passing")] as $$p | [.features[] | select(.state == "passing" or .state == "active")] as $$a | "\($$f): \($$p | length)/\($$a | length) activated features passing, \([.features[] | select(.state == "not_started")] | length) not started"' "$$f"; done

refdoc: ## Rebuild templates/apa-reference.docx from the installed Pandoc (commit the result)
	@$(PY) -m ara.refdoc templates/apa-reference.docx

status:
	@bash scripts/avatar.sh status

minimal: ## Remove optional parts (research example, maker-checker loop); keep the core
	@bash scripts/minimal.sh

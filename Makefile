# Avatar Harness task runner. Requires bash and jq.
SHELL := /bin/bash
SCRIPTS := $(shell find kernel scripts tests avatars -name '*.sh' -not -path './.git/*')
JSON := $(shell find . -name '*.json' -not -path './.git/*' -not -path './.harness/*')
LISTS := $(wildcard feature_list.json) $(filter-out avatars/_template/%,$(wildcard avatars/*/feature_list.json))

.PHONY: setup lint test validate check vcr status minimal

setup: ## Check tools and make sure an avatar is active
	@command -v jq >/dev/null || { echo "jq missing: brew install jq"; exit 1; }
	@chmod +x $(SCRIPTS)
	@[ -L .harness/active ] || bash scripts/avatar.sh switch work
	@echo "setup ok"

lint: ## Layer 1: bash syntax and JSON validity
	@for f in $(SCRIPTS); do bash -n "$$f" || { echo "syntax error: $$f"; exit 1; }; done
	@for f in $(JSON); do jq empty "$$f" 2>/dev/null || { echo "invalid JSON: $$f"; exit 1; }; done
	@echo "lint ok"

test: ## Layer 2: behaviour tests (core suite, then each avatar's tests/run.sh)
	@bash tests/run.sh
	@bash scripts/test-avatars.sh
	@bash tests/project.sh

validate: ## Every avatar meets the contract
	@bash scripts/avatar.sh validate --all

check: lint validate test ## Layer 3: full pipeline; must exit 0

vcr: ## Verified completion rate per feature list (L07)
	@for f in $(LISTS); do jq -r --arg f "$$f" '[.features[] | select(.state == "passing")] as $$p | [.features[] | select(.state == "passing" or .state == "active")] as $$a | "\($$f): \($$p | length)/\($$a | length) activated features passing, \([.features[] | select(.state == "not_started")] | length) not started"' "$$f"; done

status:
	@bash scripts/avatar.sh status

minimal: ## Remove optional parts (research example, maker-checker loop); keep the core
	@bash scripts/minimal.sh

#!/bin/bash
# Step 0b.4 acceptance: repo hygiene files, honest README, notices and CI workflow.
#   bash tests/steps/ara-0b4.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }
has() { grep -qiE -- "$1" "$2"; }
# README with the Goals section removed: unproven claim words are only allowed there.
readme_no_goals() { awk '/^## /{skip = ($0 ~ /^## Goals/)} !skip' README.md; }

for f in README.md LICENSE CONTRIBUTING.md SECURITY.md .github/workflows/check.yml requirements.txt; do
  STEP="$f exists and is non-empty"; step test -s "$f"
done
STEP="LICENSE is the Apache-2.0 text"; step has "Apache License" LICENSE
STEP="README has no unproven claim words outside Goals"
step bash -c "! $(declare -f readme_no_goals); ! readme_no_goals | grep -qiwE 'best|guarantee[sd]?'"
STEP="README never claims undetectable or human-like text"; step bash -c "! grep -qiE 'undetectable|human-like' README.md"
STEP="README states drafting and disclosure"; step bash -c "grep -qi 'draft' README.md && grep -qi 'disclos' README.md"
STEP="README states the never-list"
step bash -c "grep -qi 'ProQuest' README.md && grep -qi 'detector' README.md && grep -qi 'authorship' README.md && grep -qi 'publish' README.md"
STEP="README has a status table pointing at EXECUTION_PLAN"; step bash -c "grep -q 'docs/EXECUTION_PLAN.md' README.md && grep -qi 'planned' README.md && grep -qi 'status' README.md"
STEP="SECURITY.md names private vulnerability reporting"; step has "private vulnerability reporting" SECURITY.md
STEP="NOTICE credits avatar-harness-skills, DeerFlow and ARS"
step bash -c "grep -qi 'avatar-harness-skills' NOTICE && grep -qi 'Apache' NOTICE && grep -qi 'deer-flow' NOTICE && grep -q 'CC BY-NC 4.0' NOTICE && grep -qi 'walkinglabs' NOTICE"
STEP="requirements pin pypdf 5.1.0, every pinned package with two hashes"
step bash -c "grep -q '^pypdf==5.1.0' requirements.txt && n=\$(grep -c '^[A-Za-z]' requirements.txt) && [ \"\$n\" -ge 1 ] && [ \"\$(grep -c -- '--hash=sha256:[0-9a-f]\{64\}' requirements.txt)\" -eq \$((2*n)) ]"
STEP=".venv/ is gitignored"; step grep -qx '.venv/' .gitignore
W=.github/workflows/check.yml
STEP="workflow has the required settings"
step bash -c "grep -q 'make check' $W && grep -q 'contents: read' $W && grep -q 'actions/checkout@v4' $W && grep -q 'ubuntu-latest' $W && grep -q 'macos-latest' $W && grep -q 'fail-fast: false' $W && grep -q 'timeout-minutes: 15' $W && grep -q 'timeout-minutes: 14' $W && grep -q -- '--require-hashes' $W"
if command -v ruby >/dev/null 2>&1; then
  STEP="workflow parses as YAML"; step ruby -ryaml -e 'YAML.load_file(ARGV[0])' "$W"
else
  echo "  skip workflow YAML parse (no ruby); grep checks above apply"
fi
STEP="git ls-files workspace is empty"; step test -z "$(git ls-files workspace)"
[ $fail -eq 0 ]

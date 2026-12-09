#!/bin/bash
# Step 7 acceptance: finalize and export (the finalize gate, the title page, the export, the process record and the
# APA reference document); the export guard rules; CI with Pandoc; the /paper finalize steps; the agent length margins.
#   bash tests/steps/ara-7.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }
P=.claude/commands/paper.md
CI=.github/workflows/check.yml

STEP="finalize gate is in the built-gates list"; step $PY -c 'from ara import gates; assert "finalize" in gates._BUILT'
STEP="pandoc, refdoc, finalize, export, record and golden-run unit tests"; step $PY -m unittest tests.py.test_pandoc \
  tests.py.test_refdoc tests.py.test_finalize tests.py.test_export_md tests.py.test_record tests.py.test_export \
  tests.py.test_golden_run
STEP="the committed reference document has the refdoc.EXPECTED values"; step $PY -c '
from ara import refdoc
with open(refdoc.PATH, "rb") as f:
    assert refdoc.key_values(f.read()) == refdoc.EXPECTED'
STEP="stage-finalize tests pass"; step bash tests/sh/stage-finalize.sh
STEP="academic guard tests pass"; step bash tests/sh/academic-guard.sh
STEP="export guard rules exist"; step sh -c 'jq -e "[.deny[].id] | index(\"academic-export-write\") and index(\"academic-export-shell\")" avatars/academic/guardrails.json'
STEP="CI installs Pandoc on ubuntu"; step grep -q 'apt-get install -y pandoc' "$CI"
STEP="CI installs Pandoc on macos"; step grep -q 'brew install pandoc' "$CI"
STEP="CI requires Pandoc (ARA_REQUIRE_PANDOC)"; step grep -q 'ARA_REQUIRE_PANDOC' "$CI"
STEP="finalize is verified with --exported"; step $PY -c '
from ara import run
assert run.verification("x", "finalize").endswith("--exported")'
STEP="paper.md mentions ara gate finalize <slug>"; step grep -q 'ara gate finalize <slug>' "$P"
STEP="paper.md mentions stage.sh approve <slug> finalize"; step grep -q 'stage.sh approve <slug> finalize' "$P"
STEP="paper.md mentions ara export <slug>"; step grep -q 'ara export <slug>' "$P"
STEP="paper.md mentions title-page.json"; step grep -q 'title-page.json' "$P"
STEP="paper.md marks stage-finalize"; step grep -q 'stage-finalize' "$P"
STEP="paper.md stays at most 80 lines"; step sh -c '[ "$(wc -l < "$1")" -le 80 ]' _ "$P"
for a in reviewer-journal-fit reviewer-methods reviewer-domain reviewer-writing devils-advocate; do
  STEP="$a keeps a margin under ara's 1,500 limit (1,400 characters)"; step grep -q '1,400 characters' ".claude/agents/$a.md"
done
STEP="editor keeps a margin under ara's 3,000 limit (2,800 characters)"; step grep -q '2,800 characters' .claude/agents/editor.md
AGENT_TOOLS='tools: Read'
for a in reviewer-journal-fit reviewer-methods reviewer-domain reviewer-writing devils-advocate editor; do
  AG=".claude/agents/$a.md"
  # the exact line: no Write, Edit or Bash (a missing tools: line would inherit every tool)
  STEP="$a keeps exactly its read-only tools"; step sh -c '
    [ "$(sed -n "/^---$/,/^---$/p" "$1" | grep "^tools:")" = "$2" ]' _ "$AG" "$AGENT_TOOLS"
done
[ $fail -eq 0 ]

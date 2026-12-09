#!/bin/bash
# Step 7.S acceptance (the approval ledger): stage.sh records each approval outside the repo, the gates refuse an
# unrecorded one, stage.sh adopt records a run's existing approvals, and the guard denies the agent the ledger.
#   bash tests/steps/ara-7s.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }
G=avatars/academic/guardrails.json

STEP="ledger unit tests and the gate ledger tests"; step $PY -m unittest tests.py.test_ledger \
  tests.py.test_gate_research.GateResearchTest.test_forged_approval_with_correct_hashes_refused \
  tests.py.test_gate_research.GateResearchTest.test_approval_with_entry_removed_refused \
  tests.py.test_gate_research.GateResearchTest.test_planted_run_copy_refused \
  tests.py.test_gate_research.GateResearchTest.test_approval_bytes_changed_refused \
  tests.py.test_gate_research.GateResearchTest.test_approval_swapped_between_reads_refused \
  tests.py.test_gate_research.GateResearchTest.test_gate_without_seam_ignores_workspace_ledger \
  tests.py.test_gate_plan.GatePlanTest.test_rule9_research_approval_not_in_ledger \
  tests.py.test_gate_draft.GateDraftTest.test_rule13_plan_approval_not_in_ledger_fails \
  tests.py.test_finalize.FinalizeTest.test_approval_not_in_ledger \
  tests.py.test_export.ExportTest.test_refuses_approval_not_in_ledger \
  tests.py.test_export.ExportTest.test_gate_exported_refuses_approval_not_in_ledger \
  tests.py.test_run.RunTest.test_status_unrecorded_approval \
  tests.py.test_integrity.IntegrityTest.test_plan_ts_ignored_when_unrecorded
STEP="stage-approve tests pass (ledger, L7 and adopt sections)"; step bash tests/sh/stage-approve.sh
STEP="stage-guard tests pass"; step bash tests/sh/stage-guard.sh
STEP="academic guard clean-up tests pass (approval ledger block)"; step bash tests/sh/academic-guard-cleanup.sh
STEP="ARA_LEDGER_DIR is in academic-env-override's match"; step sh -c \
  'jq -e "[.deny[] | select(.id == \"academic-env-override\") | .match | test(\"LEDGER_DIR\")] | any" "$1"' _ "$G"
STEP="adopt is in academic-approval-shell's match"; step sh -c \
  'jq -e "[.deny[] | select(.id == \"academic-approval-shell\") | .match | test(\"adopt\")] | any" "$1"' _ "$G"
STEP="stage.sh usage names adopt"; step sh -c 'bash scripts/stage.sh 2>&1 | grep -q "stage.sh adopt <slug>"'
STEP="guardrails.json stays at most 410 lines"; step sh -c '[ "$(wc -l < "$1")" -le 410 ]' _ "$G"
[ $fail -eq 0 ]

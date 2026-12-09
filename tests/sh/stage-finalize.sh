#!/bin/bash
# scripts/stage.sh approve <slug> finalize, unchanged, on a finalized golden run (decisions D1, D2): the strict gate
# passes, the approval records every finalize input with "" for a missing optional one, and ara reads it as current.
# A run without integrity-2.json is refused. Zero tokens, zero network: ARA_TEST_MODE=1 + ARA_RECHECK_CMD replaces the
# live recheck and ARA_TTY stands in for /dev/tty (the guard denies setting them).
#   bash tests/sh/stage-finalize.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
check() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }

TMPD="${TMPDIR:-/tmp}"; TMPD="${TMPD%/}"
T="$(mktemp -d "$TMPD/stage-finalize-test.XXXXXX")"; trap 'rm -rf "$T"' EXIT
unset ARA_FIXTURES ARA_TEST_MODE ARA_RECHECK_CMD ARA_TTY ARA_STRICT
YES="$T/yes"; printf 'y\n' > "$YES"

# copy <dir>: a tar copy of the repo (outside git) with a finalized golden run in <dir>/ws
copy() {
  mkdir -p "$1/repo" "$1/ws"
  (cd "$REPO" && tar --exclude ./.git --exclude ./.harness --exclude ./workspace --exclude ./.venv -cf - .) |
    (cd "$1/repo" && tar -xf -)
  (cd "$1/repo" && ARA_WORKSPACE="$1/ws" ARA_FIXTURES="$1/repo/tests/fixtures/empty.json" python3 -c \
    'from tests.fixtures.integrity import make_golden; from tests.fixtures import rounds; make_golden(); rounds.finalized("my-paper")') ||
    { echo "could not build the finalized test run in $1"; exit 1; }
}
stage() {
  (cd "$1/repo" && ARA_WORKSPACE="$1/ws" ARA_TEST_MODE=1 ARA_TTY="$YES" ARA_RECHECK_CMD=true \
    bash scripts/stage.sh approve my-paper finalize --yes)
}

echo "stage.sh approve finalize on a finalized run"
A="$T/a"; copy "$A"
APPROVAL="$A/ws/runs/my-paper/approvals/finalize.json"
stage "$A" >"$T/out" 2>&1; rc=$?
check "the finalize approval is given (exit 0)" test "$rc" -eq 0
[ "$rc" -eq 0 ] || sed 's/^/       /' "$T/out"
WANT="$(cd "$A/repo" && python3 -c 'import json; from ara import run; print(json.dumps(sorted(run.APPROVAL_INPUTS["finalize"])))')"
check "the approval records every finalize input (D1)" jq -e --argjson want "$WANT" '(.inputs | keys) == $want' "$APPROVAL"
check "a missing response-2.json is recorded as \"\"" jq -e '.inputs["response-2.json"] == ""' "$APPROVAL"
check "a missing title-page.json is recorded as \"\"" jq -e '.inputs["title-page.json"] == ""' "$APPROVAL"
check "a missing response-final.json is recorded as \"\"" jq -e '.inputs["response-final.json"] == ""' "$APPROVAL"
check "response-final.json is a finalize input (B5)" jq -e '.inputs | has("response-final.json")' "$APPROVAL"
check "paper.md is recorded with its sha-256" jq -e '.inputs["paper.md"] | test("^[0-9a-f]{64}$")' "$APPROVAL"
check "ara reads the approval as current (D2)" sh -c "cd '$A/repo' && ARA_TEST_MODE=1 ARA_WORKSPACE='$A/ws' python3 -c \
  'import sys; from ara import finalize; sys.exit(0 if finalize.approval_problem(\"my-paper\") is None else 1)'"
check "ara gate finalize (test mode) reads the approval as current" sh -c "cd '$A/repo' && ARA_TEST_MODE=1 ARA_WORKSPACE='$A/ws' python3 -m ara gate finalize my-paper"
E="$(cd "$A/repo" && ARA_TEST_MODE=1 ARA_WORKSPACE="$A/ws" python3 -c 'from ara import ledger; print(ledger.entry_path("my-paper", "finalize"))')"
check "the finalize approval is in the approval ledger" test -f "$E"
check "the entry records the approval's sha-256" test "$(jq -r .sha256 "$E" 2>/dev/null)" = "$(shasum -a 256 "$APPROVAL" | cut -d' ' -f1)"
check "the entry records slug, name and workspace realpath" jq -e --arg w "$(cd "$A/ws" && pwd -P)" \
  '.slug == "my-paper" and .name == "finalize" and .workspace == $w and (.ts | test("^[0-9]{4}-..-..T..:..:..Z$"))' "$E"
check "under test mode the entry lies in the workspace's .ara-ledger" sh -c "case '$E' in '$(cd "$A/ws" && pwd -P)'/.ara-ledger/*) exit 0 ;; esac; exit 1"

echo "stage.sh approve finalize without integrity gate 2"
B="$T/b"; copy "$B"
rm -f "$B/ws/runs/my-paper/integrity-2.json"
stage "$B" >"$T/out" 2>&1; rc=$?
check "a run without integrity-2.json is refused (exit 1)" test "$rc" -eq 1
check "the refusal names the gate" grep -q "gate finalize does not pass" "$T/out"
check "nothing approved" test ! -e "$B/ws/runs/my-paper/approvals/finalize.json"

echo "stage-finalize: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]

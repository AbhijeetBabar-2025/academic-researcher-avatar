#!/bin/bash
# Academic avatar evidence. Zero network: checks run against the verified library (workspace/library/refs.json).
#   --require-library    the library holds at least one verified paper and the search log names saved raw data
#   --require-report     at least one literature brief exists in workspace/runs/*/brief.md
#   --require-feedback   at least one feedback file exists in workspace/feedback/
# A run with run.json is judged by its research gate (`python3 -m ara gate research <slug>`). A legacy brief (no
# run.json): As of date, fixed sections, saved raw search data, a matrix, and references that pass `python3 -m ara verify`.
# The workspace is ARA_WORKSPACE (default <repo>/workspace). Paths in logs and briefs are relative to the repo root.
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT" || exit 1
WS="${ARA_WORKSPACE:-$ROOT/workspace}"
ARA="python3 -E -s -m ara"
SAY="python3 -m ara"
REQ_LIB=0; REQ_REPORT=0; REQ_FEEDBACK=0
for a in "$@"; do
  case "$a" in
    --require-library) REQ_LIB=1 ;;
    --require-report) REQ_REPORT=1 ;;
    --require-feedback) REQ_FEEDBACK=1 ;;
    *) echo "academic verify: unknown option $a"; exit 2 ;;
  esac
done

fail=0
problem() { printf 'WHAT: %s\nWHY: %s\nFIX: %s\n' "$1" "$2" "$3"; fail=1; }

# Library and search log
if [ $REQ_LIB -eq 1 ]; then
  n="$(jq 'length' "$WS/library/refs.json" 2>/dev/null || echo 0)"
  [ "$n" -ge 1 ] || problem "the verified library is empty" "papers enter the library only after a Crossref check" \
    "run: $SAY search \"<topic>\" then $SAY add <doi>..."
  if [ -s "$WS/library/search-log.jsonl" ]; then
    while IFS= read -r raw; do
      [ -f "$raw" ] || problem "search log names $raw, which does not exist" "searches must be reproducible" "re-run the search"
    done < <(jq -r '.raw' "$WS/library/search-log.jsonl")
  else
    problem "no searches logged" "the brief must say how papers were found" "run: $SAY search \"<topic>\""
  fi
fi

# Briefs
count=0
for r in "$WS"/runs/*/brief.md; do
  [ -f "$r" ] || continue
  count=$((count + 1))
  run="$(dirname "$r")"
  if [ -f "$run/run.json" ]; then
    out="$(ARA_WORKSPACE="$WS" $ARA gate research "$(basename "$run")" 2>&1)" || { printf '%s\n' "$out"; fail=1; }
    continue
  fi
  grep -Eq '^As of: [0-9]{4}-[0-9]{2}-[0-9]{2}' "$r" ||
    problem "$r: no 'As of: YYYY-MM-DD' line" "literature changes; readers need the search date" "add 'As of: <search date>'"
  for s in Question "Search log" Themes Convergences Disagreements Gaps References; do
    grep -Eq "^## $s\$" "$r" || problem "$r: no '## $s' section" "the brief layout is fixed (see avatars/academic/INSTRUCTIONS.md)" "add the '## $s' section"
  done
  raw="$(sed -n 's/^Raw data: *//p' "$r" | head -1)"
  if [ -z "$raw" ]; then
    problem "$r: no 'Raw data:' line" "the search behind the brief must be reproducible" "add 'Raw data: <path of the saved search JSON>'"
  elif [ ! -f "$raw" ]; then
    problem "$r: 'Raw data: $raw' does not exist" "the search behind the brief must be reproducible" "point it at the file $SAY search saved"
  fi
  out="$($ARA verify "$r" --matrix "$(dirname "$r")/matrix.csv" 2>&1)" || { printf '%s\n' "$out"; fail=1; }
done
if [ $count -eq 0 ] && [ $REQ_REPORT -eq 1 ]; then
  problem "no literature brief in $WS/runs/" "this feature needs a brief" "write workspace/runs/<slug>/brief.md and matrix.csv"
fi

# Feedback on the user's drafts
fb=0
for f in "$WS"/feedback/*.md; do
  [ -f "$f" ] || continue
  fb=$((fb + 1))
  d="$(sed -n 's/^Draft: *//p' "$f" | head -1)"
  if [ -z "$d" ] || [ ! -f "$d" ]; then
    problem "$f: 'Draft:' line missing or the draft '$d' does not exist" "feedback must name the draft it reviews" \
      "add 'Draft: workspace/drafts/<file>'"
  fi
  grep -q '^## Citation check$' "$f" ||
    problem "$f: no '## Citation check' section" "draft citations must be checked against the verified library" \
      "run $SAY verify <draft> --refs-only and record the result under '## Citation check'"
done
if [ $fb -eq 0 ] && [ $REQ_FEEDBACK -eq 1 ]; then
  problem "no feedback in $WS/feedback/" "this feature needs feedback on a draft you wrote" "put a draft in workspace/drafts/ and ask for feedback"
fi

[ $fail -eq 0 ] && echo "academic: $count brief(s), $fb feedback file(s) pass the checks"
exit $fail

#!/bin/bash
# Academic avatar evidence gate (avatars/academic/verify.sh). Zero tokens, zero network.
#   bash tests/sh/academic-verify.sh
# Ported from the research-assistant "verify.sh (evidence gate)" group. Runs in a throwaway copy of the repo.
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
check() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }
contains() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }
expect_out() { # name needle output
  if contains "$3" "$2"; then ok "$1"; else bad "$1" "wanted '$2' in: $(printf '%s' "$3" | head -3)"; fi
}

H="$(mktemp -d "${TMPDIR:-/tmp}/academic-verify-test.XXXXXX")"; trap 'rm -rf "$H"' EXIT
(cd "$REPO" && tar --exclude ./.git --exclude ./.harness --exclude ./workspace -cf - .) | (cd "$H" && tar -xf -)
W="$H/workspace"
mkdir -p "$W/library/raw" "$W/runs/eo-performance" "$W/feedback" "$W/drafts"
export ARA_WORKSPACE="$W"
DOI=10.1108/apjie-05-2018-0028
jq -n --slurpfile cr "$REPO/tests/fixtures/crossref-work.json" '{"crossref:10.1108/apjie-05-2018-0028": $cr[0]}' > "$H/fixtures.json"
export ARA_FIXTURES="$H/fixtures.json"
sc() { (cd "$H" && python3 -E -s -m ara "$@"); }
sc add $DOI >/dev/null
REF="$(sc apa $DOI)"
RAW="workspace/library/raw/eo-search-2026-12-06.json"
echo '{"results": []}' > "$H/$RAW"
printf '{"date":"2026-12-06","query":"eo","returned":0,"raw":"%s"}\n' "$RAW" > "$W/library/search-log.jsonl"
R="$W/runs/eo-performance/brief.md"; M="$W/runs/eo-performance/matrix.csv"
cat > "$R" <<EOT
# Entrepreneurial orientation and firm performance

As of: 2026-12-06

Raw data: $RAW

## Question
Does entrepreneurial orientation relate to performance?

## Search log
OpenAlex, "eo", 2015 onwards.

## Themes
Education strengthens the link (Cho & Lee, 2018).

## Convergences
None yet with one paper.

## Disagreements
None yet with one paper.

## Gaps
Only one paper so far.

## References
$REF
EOT
printf '%s\n' "doi,citation,research_question,method,sample,key_findings,limitations,evidence_from,peer_review_confirmed" \
  "$DOI,(Cho & Lee 2018),EO and performance,Survey,Korean students,EO predicts performance,Single country,abstract,unknown" > "$M"
V="$H/avatars/academic/verify.sh"

echo "verify.sh (evidence gate)"
check "a good brief, library and search pass" bash "$V" --require-library --require-report
cp "$R" "$R.bak"; grep -v '^## Gaps$' "$R.bak" > "$R"
expect_out "a brief without Gaps fails" "no '## Gaps' section" "$(bash "$V" 2>&1)"
cp "$R.bak" "$R"; grep -v '^Raw data:' "$R.bak" > "$R"
expect_out "a brief without raw data fails" "no 'Raw data:' line" "$(bash "$V" 2>&1)"
cp "$R.bak" "$R"; mv "$M" "$M.off"
expect_out "a brief without a matrix fails" "does not exist" "$(bash "$V" 2>&1)"
mv "$M.off" "$M"; rm "$R.bak"
mv "$W/library" "$W/library.off"; mkdir "$W/library"
expect_out "--require-library fails on an empty library" "the verified library is empty" "$(bash "$V" --require-library 2>&1)"
rm -rf "$W/library"; mv "$W/library.off" "$W/library"
mv "$W/library/search-log.jsonl" "$W/library/search-log.off"
expect_out "--require-library fails with no search log" "no searches logged" "$(bash "$V" --require-library 2>&1)"
mv "$W/library/search-log.off" "$W/library/search-log.jsonl"
rm "$H/$RAW"
expect_out "a search log naming missing raw data fails" "which does not exist" "$(bash "$V" --require-library 2>&1)"
echo '{"results": []}' > "$H/$RAW"
expect_out "--require-feedback fails with none" "no feedback" "$(bash "$V" --require-feedback 2>&1)"
printf 'Draft: workspace/drafts/essay.md\n\n## Citation check\nok\n' > "$W/feedback/essay-feedback.md"
expect_out "feedback naming a missing draft fails" "does not exist" "$(bash "$V" --require-feedback 2>&1)"
printf '# My essay\n' > "$W/drafts/essay.md"
check "feedback on an existing draft passes" bash "$V" --require-feedback
printf 'Draft: workspace/drafts/essay.md\n' > "$W/feedback/essay-feedback.md"
expect_out "feedback without a citation check fails" "no '## Citation check' section" "$(bash "$V" 2>&1)"
expect_out "an unknown option is refused" "unknown option" "$(bash "$V" --bogus 2>&1)"
echo "verify.sh on a run with run.json (I3)"
rm -f "$W/feedback/essay-feedback.md"
(cd "$H" && python3 -E -s -m ara run new new-run --topic "eo" >/dev/null)
printf '## Question\nq\n\n## Method\nm\n\n## Findings\nf\n\n## Gaps\ng\n\n## References\n' > "$W/runs/new-run/brief.md"
out="$(bash "$V" 2>&1)"
expect_out "a new-format brief is judged by the research gate" "the research plan has no human approval for new-run" "$out"
if contains "$out" "new-run/brief.md: no '## Search log' section"; then bad "a new-format brief is not held to the legacy sections"; else ok "a new-format brief is not held to the legacy sections"; fi
expect_out "the legacy brief is still checked the old way" "eo-performance/brief.md" "$(grep -v '^## Gaps$' "$R" > "$R.x"; mv "$R.x" "$R"; bash "$V" 2>&1)"
rm -rf "$W/runs/new-run"
rm -rf "$W"
check "an empty workspace passes with no requirements" bash "$V"
expect_out "an empty workspace fails --require-report" "no literature brief" "$(bash "$V" --require-report 2>&1)"

echo; echo "academic verify passed: $PASS  failed: $FAIL"; [ $FAIL -eq 0 ]

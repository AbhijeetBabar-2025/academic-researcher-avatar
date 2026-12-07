#!/bin/bash
# ara scholar tests (ported from the research-assistant avatar). Zero tokens, zero network (adapters answer from fixtures).
#   bash tests/sh/scholar.sh
# Every test runs in a throwaway workspace, never the real library or reports.
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
FXDIR="$REPO/tests/fixtures"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
check() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }
contains() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }
expect_out() { # name needle output
  if contains "$3" "$2"; then ok "$1"; else bad "$1" "wanted '$2' in: $(printf '%s' "$3" | head -3)"; fi
}

H="$(mktemp -d "${TMPDIR:-/tmp}/academic-test.XXXXXX")"; trap 'rm -rf "$H"' EXIT
mkdir -p "$H/workspace/library" "$H/workspace/reports"
cp -R "$REPO/ara" "$H/ara"
A="$H/workspace"
export ARA_WORKSPACE="$H/workspace"
DOI=10.1108/apjie-05-2018-0028

# Canned API answers: one real OpenAlex search, one real Crossref record, a 404 and a book.
jq -n --slurpfile oa "$FXDIR/openalex-search.json" --slurpfile cr "$FXDIR/crossref-work.json" '{
  "openalex:search:entrepreneurial orientation": $oa[0],
  "openalex:search:x": $oa[0],
  "openalex:search:abstracts": {meta: {count: 2}, results: [
    {doi: "https://doi.org/10.5555/OA-1", title: "With abstract", publication_year: 2020,
     abstract_inverted_index: {world: [1], Hello: [0], again: [2]}},
    {doi: "https://doi.org/10.5555/oa-2", title: "No abstract", publication_year: 2020, abstract_inverted_index: null}]},
  "crossref:10.5555/jats-1": {message: {DOI: "10.5555/JATS-1", type: "journal-article", title: ["Jats"],
     author: [{given: "Ann", family: "Author"}], issued: {"date-parts": [[2020]]},
     abstract: "<jats:title>Abstract</jats:title><jats:p>Plain   <jats:italic>text</jats:italic> here.</jats:p>"}},
  "crossref:10.1108/apjie-05-2018-0028": $cr[0],
  "crossref:10.9999/invented-2021": null,
  "crossref:10.5555/online-first": {message: {DOI: "10.5555/online-first", type: "journal-article",
     title: ["Online first"], "container-title": ["Family Business Review"], volume: "34", issue: "2",
     author: [{given: "Marylène", family: "Gagné"}], issued: {"date-parts": [[2019, 12, 20]]},
     "published-online": {"date-parts": [[2019, 12, 20]]}, "published-print": {"date-parts": [[2021, 6]]}}},
  "crossref:10.5555/book-1": {message: {DOI: "10.5555/book-1", type: "book", title: ["A book"],
     author: [{given: "Ann", family: "Author"}], issued: {"date-parts": [[2019]]}}}
}' > "$H/fixtures.json"
export ARA_FIXTURES="$H/fixtures.json"
sc() { (cd "$H" && python3 -E -s -m ara "$@"); }
apa() { # record-json -> APA string
  python3 -I -c 'import sys, json; sys.path.insert(0, sys.argv[1]); import ara.apa; print(ara.apa.reference(json.loads(sys.argv[2])))' "$H" "$1"
}
cites() {
  python3 -I -c 'import sys, json; sys.path.insert(0, sys.argv[1]); import ara.apa; print("  |  ".join(ara.apa.citations(json.loads(sys.argv[2]))))' "$H" "$1"
}
rec() { # authors-json title year [extra-json]
  jq -nc --argjson a "$1" --arg t "$2" --argjson y "$3" --argjson x "${4:-null}" \
    '{doi: "10.5555/x", title: $t, title_override: null, journal: "Journal of Small Business", volume: "5", issue: "", pages: "1-9", year: $y, authors: $a} + ($x // {})'
}
person() { jq -nc --arg f "$1" --arg g "$2" '{family: $f, given: $g}'; }

echo "APA-7 references (golden)"
check "real Crossref record formats exactly" test "$(sc add $DOI >/dev/null 2>&1; sc apa $DOI)" = \
  "Cho, Y. H., & Lee, J.-H. (2018). Entrepreneurial orientation, entrepreneurial education and performance. *Asia Pacific Journal of Innovation and Entrepreneurship*, *12*(2), 124–134. https://doi.org/10.1108/apjie-05-2018-0028"
one="[$(person Shane Scott)]"
check "one author, Title Case title becomes sentence case" test "$(apa "$(rec "$one" "The Promise Of Entrepreneurship As A Field Of Research" 2000)")" = \
  "Shane, S. (2000). The promise of entrepreneurship as a field of research. *Journal of Small Business*, *5*, 1–9. https://doi.org/10.5555/x"
# real run 2: Title Case titles that keep long prepositions (during, between) lowercase were left in Title Case
expect_out "Title Case with a lowercase 'during' becomes sentence case" \
  "Shane, S. (2021). Not all remote workers are similar: Technology acceptance and wellbeing during the second wave of the COVID-19 pandemic." \
  "$(apa "$(rec "$one" "Not All Remote Workers Are Similar: Technology Acceptance and Wellbeing during the Second Wave of the COVID-19 Pandemic" 2021)")"
expect_out "Title Case with a lowercase 'between' becomes sentence case" \
  "Shane, S. (2021). Work from home: Measuring satisfaction between work–life balance and work stress." \
  "$(apa "$(rec "$one" "Work from Home: Measuring Satisfaction between Work–Life Balance and Work Stress" 2021)")"
expect_out "a sentence-case title with 'during' is left alone" \
  "Shane, S. (2021). Remote work during the pandemic in Egypt." \
  "$(apa "$(rec "$one" "Remote work during the pandemic in Egypt" 2021)")"
three="[$(person Alpha Ann),$(person Beta 'Bo B.'),$(person Gamma Cy)]"
check "three authors: commas and ampersand" sh -c "test \"\$1\" = 'Alpha, A., Beta, B. B., & Gamma, C. (2020). Small firms. *Journal of Small Business*, *5*, 1–9. https://doi.org/10.5555/x'" _ "$(apa "$(rec "$three" "Small firms" 2020)")"
many="[$(for i in $(seq 1 22); do printf '%s,' "$(person "Fam$i" "Given")"; done | sed 's/,$//')]"
out="$(apa "$(rec "$many" "Big team" 2021)")"
expect_out "21+ authors: first 19, ellipsis, last" "Fam19, G., . . . Fam22, G. (2021)" "$out"
check "21+ authors: no ampersand" sh -c "! printf '%s' \"\$1\" | grep -q '&'" _ "$out"
expect_out "no year gives (n.d.)" "Shane, S. (n.d.)." "$(apa "$(rec "$one" "Undated" null)")"
expect_out "group author ends with a period" "World Bank. (2020). Doing business." "$(apa "$(rec '[{"name":"World Bank"}]' "Doing business" 2020)")"
expect_out "acronyms survive sentence case" "Using SME data in the EU." "$(apa "$(rec "$one" "Using SME Data In The EU" 2020)")"
expect_out "word after a colon stays capitalised" "Growth: A review of theory." "$(apa "$(rec "$one" "Growth: A Review Of Theory" 2020)")"
expect_out "title_override wins" "Silicon Valley start-ups." "$(apa "$(rec "$one" "Silicon Valley Start-Ups" 2020 '{"title_override":"Silicon Valley start-ups"}')")"
expect_out "punctuation does not stop sentence case (real title)" "Family business succession: What’s motivation got to do with it?" "$(apa "$(rec "$one" "Family Business Succession: What’s Motivation Got to Do With It?" 2019)")"
expect_out "capital after a colon in a sentence-case title" "Restoring operations post data disaster: The role of IT investment." "$(apa "$(rec "$one" "Restoring operations post data disaster: the role of IT investment" 2021)")"
expect_out "hyphenated first word: second part lowercased" "Cyber-security issues in healthcare information technology." "$(apa "$(rec "$one" "Cyber-Security Issues in Healthcare Information Technology" 2017)")"
expect_out "all-caps surnames become title case" "Vest, J. R., & Kash, B. A. (2016)" "$(apa "$(rec "[$(person VEST 'Joshua R.'),$(person KASH 'Bita A.')]" "Strategies" 2016)")"
expect_out "HTML entities in journal names are decoded" "*Industrial Management & Data Systems*" "$(apa "$(rec "$one" "Restoring" 2021 '{"journal":"Industrial Management &amp; Data Systems"}')")"
expect_out "sentence-case titles are left alone" "Entrepreneurship in India." "$(apa "$(rec "$one" "Entrepreneurship in India" 2020)")"

echo "in-text citations"
expect_out "one author" "(Shane, 2000)  |  Shane (2000)" "$(cites "$(rec "$one" t 2000)")"
expect_out "two authors" "(Cho & Lee, 2018)  |  Cho and Lee (2018)" "$(sc cite $DOI)"
expect_out "three or more authors" "(Alpha et al., 2020)  |  Alpha et al. (2020)" "$(cites "$(rec "$three" t 2020)")"

echo "library (Crossref check)"
check "verified paper is stored" jq -e --arg d $DOI 'map(.doi) | index($d)' "$A/library/refs.json"
out="$(sc add 10.9999/invented-2021 2>&1)"; r=$?
check "invented DOI is rejected (exit 1)" test $r -eq 1
expect_out "invented DOI says it is not in Crossref" "not in Crossref" "$out"
check "invented DOI never enters the library" sh -c "! grep -q invented '$A/library/refs.json'"
# real run 2: zsh passed every DOI as one argument; live Crossref answered with the first DOI's record, the record was
# stored and writing the abstract crashed (file name too long)
# The fixture answers the joined string with the first DOI's record (as live Crossref did), and the string is long
# enough that an abstract file named after it cannot be written: without the refusal, ara add stores and then crashes.
JOINED="$(for i in $(seq 1 20); do printf '10.5555/jats-1 '; done)10.5555/online-first"
jq --arg k "crossref:$JOINED" '. + {($k): .["crossref:10.5555/jats-1"]}' "$ARA_FIXTURES" > "$H/fx.tmp" && mv "$H/fx.tmp" "$ARA_FIXTURES"
n0=$(jq length "$A/library/refs.json")
out="$(sc add "$JOINED" 2>&1)"; r=$?
check "several DOIs in one argument are refused (exit 1)" test $r -eq 1
expect_out "and the fix says one DOI per argument" "each DOI as its own argument" "$out"
check "no traceback for several DOIs in one argument" sh -c "! printf '%s' \"\$1\" | grep -q Traceback" _ "$out"
check "nothing is stored for several DOIs in one argument" test "$(jq length "$A/library/refs.json")" -eq "$n0"
out="$(sc add 10.5555/book-1 2>&1)"; r=$?
check "a book is rejected by default" test $r -eq 1
expect_out "rejection names the type" "is a book, not a journal article" "$out"
check "--allow-type accepts it" sc add 10.5555/book-1 --allow-type
sc add 10.5555/online-first >/dev/null 2>&1
expect_out "online-first paper uses the print (issue) year" "Gagné, M. (2021)." "$(sc apa 10.5555/online-first)"
out="$(sc title 10.1108/apjie-05-2018-0028 "Entrepreneurial orientation, Entrepreneurial education and performance" 2>&1)"
expect_out "title sets an APA title override" "Entrepreneurial orientation, Entrepreneurial education and performance." "$(sc apa 10.1108/apjie-05-2018-0028)"
check "title override survives a re-add" sh -c "cd '$H' && python3 -E -s -m ara add 10.1108/apjie-05-2018-0028 >/dev/null && python3 -E -s -m ara apa 10.1108/apjie-05-2018-0028 | grep -q ', Entrepreneurial education'"
out="$(sc title 10.1108/apjie-05-2018-0028 "Something else entirely" 2>&1)"; r=$?
check "title refuses a change of words (exit 1)" test $r -eq 1
expect_out "and explains that only capitals may change" "only capitalisation" "$out"
check "title --clear removes the override" sh -c "cd '$H' && python3 -E -s -m ara title 10.1108/apjie-05-2018-0028 --clear >/dev/null && ! python3 -E -s -m ara apa 10.1108/apjie-05-2018-0028 | grep -q ', Entrepreneurial education'"
check "DOI URLs are normalised" sh -c "cd '$H' && python3 -E -s -m ara apa https://doi.org/10.1108/APJIE-05-2018-0028 | grep -q '^Cho'"
out="$(sc apa 10.9999/invented-2021 2>&1)"; r=$?
check "apa refuses an unverified DOI" test $r -eq 1
expect_out "and says how to fix it" "python3 -m ara add 10.9999/invented-2021" "$out"

echo "search (OpenAlex)"
out="$(sc search "entrepreneurial orientation" --from 2015 --limit 2 2>&1)"; r=$?
check "search succeeds from the fixture" test $r -eq 0
raw="$(ls "$A"/library/raw/entrepreneurial-orientation-search-*.json 2>/dev/null | head -1)"
check "raw search JSON saved" test -s "$raw"
check "raw result has the bare DOI" jq -e --arg d $DOI '.results[0].doi == $d' "$raw"
check "abstract rebuilt from the inverted index" jq -e '.results[0].abstract | length > 200' "$raw"
check "filters keep journal articles with DOIs" jq -e '.filters | index("type:article") and index("has_doi:true")' "$raw"
check "search is logged with its raw file" jq -e -s '.[-1].raw | test("library/raw/entrepreneurial-orientation-search-")' "$A/library/search-log.jsonl"
jq 'del(."openalex:search:x")' "$H/fixtures.json" > "$H/nofx.json"
out="$(ARA_FIXTURES="$H/nofx.json" sc search x 2>&1)"
expect_out "tests can never reach the network" "no fixture for openalex:search" "$out"

echo "abstracts (library/abstracts/<doi-slug>.txt)"
AB="$A/library/abstracts"
out="$(sc add 10.5555/jats-1 2>&1)"
check "Crossref abstract is stored under the doi slug" test -s "$AB/10-5555-jats-1.txt"
check "JATS tags are stripped" test "$(cat "$AB/10-5555-jats-1.txt")" = "Abstract Plain text here."
check "a DOI that differs from Crossref's only in case prints no NOTE" sh -c "! printf '%s' \"\$1\" | grep -q NOTE" _ "$out"
# fix round 1: an alias DOI resolves to a record with another DOI; record and abstract must share Crossref's DOI
jq '. + {"crossref:10.5555/alias-1": {message: {DOI: "10.5555/Real-1", type: "journal-article", title: ["Real"],
  author: [{given: "Ann", family: "Author"}], issued: {"date-parts": [[2020]]}, abstract: "<jats:p>Real abstract.</jats:p>"}}}' \
  "$ARA_FIXTURES" > "$H/fx.tmp" && mv "$H/fx.tmp" "$ARA_FIXTURES"
out="$(sc add 10.5555/alias-1 2>&1)"
check "an alias DOI is stored under Crossref's DOI" jq -e 'map(.doi) | index("10.5555/real-1")' "$A/library/refs.json"
check "its abstract is written under Crossref's DOI" test -s "$AB/10-5555-real-1.txt"
check "no abstract under the requested alias" test ! -e "$AB/10-5555-alias-1.txt"
expect_out "a NOTE names the requested DOI" "NOTE: 10.5555/alias-1" "$out"
expect_out "and Crossref's DOI" "10.5555/real-1" "$out"
expect_out "the NOTE says to replace the alias in the run's CSV files" \
  "replace 10.5555/alias-1 with 10.5555/real-1 in screening.csv, matrix.csv and quotes.csv" "$out"
sc search abstracts >/dev/null 2>&1
check "OpenAlex abstract is rebuilt in word order" test "$(cat "$AB/10-5555-oa-1.txt")" = "Hello world again"
check "a result without an abstract writes no file" test ! -e "$AB/10-5555-oa-2.txt"
printf 'kept\n' > "$AB/10-5555-oa-1.txt"
sc search abstracts >/dev/null 2>&1
check "an existing abstract is never overwritten" test "$(cat "$AB/10-5555-oa-1.txt")" = "kept"

echo "verify (citations against the library)"
R="$A/reports/eo-performance-2026-12-06.md"; M="${R%.md}.matrix.csv"
REF="$(sc apa $DOI)"
write_brief() { # in-text citation, reference line
  cat > "$R" <<EOF
# Entrepreneurial orientation and firm performance

As of: 2026-12-06

Raw data: ${raw#$H/}

## Question
Does entrepreneurial orientation relate to performance?

## Search log
OpenAlex, "entrepreneurial orientation", 2015 onwards.

## Themes
Education strengthens the link $1.

## Convergences
None yet with one paper.

## Disagreements
None yet with one paper.

## Gaps
Only one paper so far.

## References
$2
EOF
}
printf '%s\n' "doi,citation,research_question,method,sample,key_findings,limitations,evidence_from,peer_review_confirmed" \
  "$DOI,(Cho & Lee 2018),EO and performance,Survey,Korean students,EO predicts performance,Single country,abstract,unknown" > "$M"
write_brief "(Cho & Lee, 2018)" "$REF"
check "a correct brief verifies" sc verify "$R" --matrix "$M"
write_brief "(Cho & Lee, 2019)" "$REF"
expect_out "wrong year is caught" "(Cho, 2019) has no matching reference" "$(sc verify "$R" 2>&1)"
write_brief "(Cho & Lee, 2018; Smith, 2020)" "$REF"
expect_out "a citation with no reference is caught" "(Smith, 2020) has no matching reference" "$(sc verify "$R" 2>&1)"
write_brief "Cho and Lee (2018)" "$REF"
check "narrative citation counts" sc verify "$R" --matrix "$M"
write_brief "(Cho & Lee, 2018) and doi 10.9999/invented-2021" "$REF"
expect_out "an unverified DOI in the text is caught" "10.9999/invented-2021 is not in the verified library" "$(sc verify "$R" 2>&1)"
write_brief "(Cho & Lee, 2018)" "$(printf '%s' "$REF" | sed 's/124–134/124–139/')"
expect_out "a hand-edited reference is caught" "does not match APA-7" "$(sc verify "$R" 2>&1)"
write_brief "(Cho & Lee, 2018)" "Cho, Y. H. (2018). Some paper. Journal."
expect_out "a reference without a DOI is caught" "reference without a DOI" "$(sc verify "$R" 2>&1)"
write_brief "nothing cited here" "$REF"
expect_out "an uncited reference is caught" "is never cited in the text" "$(sc verify "$R" 2>&1)"
check "--refs-only skips the in-text checks" sc verify "$R" --refs-only
write_brief "(Cho & Lee, 2018)" "$REF"
head -1 "$M" > "$M.empty"
expect_out "a cited paper with no matrix row is caught" "no matrix row for cited paper" "$(sc verify "$R" --matrix "$M.empty" 2>&1)"
sed 's/,abstract,/,guess,/' "$M" > "$M.bad"
expect_out "evidence_from must be abstract or full-text" "evidence_from is 'guess'" "$(sc verify "$R" --matrix "$M.bad" 2>&1)"
sed 's/,unknown$/,probably/' "$M" > "$M.bad"
expect_out "peer_review_confirmed must be yes or unknown" "peer_review_confirmed is 'probably'" "$(sc verify "$R" --matrix "$M.bad" 2>&1)"
rm -f "$M.empty" "$M.bad"


echo; echo "scholar passed: $PASS  failed: $FAIL"; [ $FAIL -eq 0 ]

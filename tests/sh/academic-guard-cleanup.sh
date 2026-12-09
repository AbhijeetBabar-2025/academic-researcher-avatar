#!/bin/bash
# Academic avatar guard rules added in the M7 clean-up. Zero tokens, zero network.
#   bash tests/sh/academic-guard-cleanup.sh
# Each rule has a must-block and a must-allow case. Runs the template guard in a throwaway copy of the repo.
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
check() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }

TMPD="${TMPDIR:-/tmp}"; TMPD="${TMPD%/}"  # no // in paths: the guard denies them (R29)
H="$(mktemp -d "$TMPD/academic-guard-test.XXXXXX")"; trap 'rm -rf "$H"' EXIT
(cd "$REPO" && tar --exclude ./.git --exclude ./.harness --exclude ./workspace -cf - .) | (cd "$H" && tar -xf -)
mkdir -p "$H/.harness"
export HARNESS_DIR="$H"
ln -sfn ../avatars/academic "$H/.harness/active"
A="$H/avatars/academic"; W="$H/workspace"

decide() {
  local out; out="$(printf '%s' "$1" | bash "$H/kernel/hooks/guard.sh" 2>/dev/null)" || { echo error; return; }
  if [ -z "$out" ]; then echo allow; else printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision'; fi
}
expect() { local got; got="$(decide "$3")"; if [ "$got" = "$2" ]; then ok "$1"; else bad "$1" "expected $2, got $got"; fi; }
bash_call() { jq -nc --arg c "$1" '{tool_name:"Bash", tool_input:{command:$c}}'; }
file_call() { jq -nc --arg t "$1" --arg p "$2" '{tool_name:$t, tool_input:{file_path:$p}}'; }
fetch() { jq -nc --arg u "$1" '{tool_name:"WebFetch", tool_input:{url:$u, prompt:"x"}}'; }
ARA="python3 -m ara"

echo "guardrails added in the M7 clean-up (must block and must allow)"
echo "  academic-env-override: ARA_TRANSCRIPT_DIR"
expect "deny ARA_TRANSCRIPT_DIR prefix on ara cost" deny "$(bash_call "ARA_TRANSCRIPT_DIR=/tmp/x $ARA cost s --session")"
expect "deny export ARA_TRANSCRIPT_DIR" deny "$(bash_call 'export ARA_TRANSCRIPT_DIR=/tmp/x')"
expect "deny env ARA_TRANSCRIPT_DIR" deny "$(bash_call "env ARA_TRANSCRIPT_DIR=/tmp/x $ARA cost s --session")"
expect "allow ara cost --session" allow "$(bash_call "$ARA cost s --session")"
expect "allow reading \$ARA_TRANSCRIPT_DIR" allow "$(bash_call 'echo $ARA_TRANSCRIPT_DIR')"

echo "  academic-env-override: CLAUDE_CONFIG_DIR"
expect "deny CLAUDE_CONFIG_DIR prefix on ara cost" deny "$(bash_call "CLAUDE_CONFIG_DIR=/tmp/e $ARA cost s --session")"
expect "deny export CLAUDE_CONFIG_DIR" deny "$(bash_call 'export CLAUDE_CONFIG_DIR=/tmp/e')"
expect "deny env CLAUDE_CONFIG_DIR" deny "$(bash_call "env CLAUDE_CONFIG_DIR=/tmp/e $ARA cost s --session")"
expect "deny \${CLAUDE_CONFIG_DIR:=...}" deny "$(bash_call 'echo ${CLAUDE_CONFIG_DIR:=/tmp/e}')"
expect "allow reading \$CLAUDE_CONFIG_DIR" allow "$(bash_call 'echo $CLAUDE_CONFIG_DIR')"
expect "allow reading \${CLAUDE_CONFIG_DIR}" allow "$(bash_call 'echo ${CLAUDE_CONFIG_DIR}')"

echo "  academic-revise-write/-shell: response-final"
RS="$W/runs/x"
expect "allow Write inbox/wording.json" allow "$(file_call Write "$RS/inbox/wording.json")"
expect "allow heredoc to inbox/wording.json" allow "$(bash_call "cat > workspace/runs/x/inbox/wording.json <<'EOF2'
{\"round\": 2, \"entries\": []}
EOF2")"
expect "allow ara revise wording" allow "$(bash_call "$ARA revise wording x workspace/runs/x/inbox/wording.json")"
expect "allow jq of response-final.json" allow "$(bash_call 'jq . workspace/runs/x/response-final.json')"
expect "deny Write response-final.json" deny "$(file_call Write "$RS/response-final.json")"
expect "deny Edit response-final.json" deny "$(file_call Edit "$RS/response-final.json")"
expect "deny Write runs/x/response-final.json (relative)" deny "$(file_call Write "workspace/runs/x/response-final.json")"
expect "deny cp inbox/wording.json over response-final.json" deny \
  "$(bash_call 'cp workspace/runs/x/inbox/wording.json workspace/runs/x/response-final.json')"
expect "deny rm response-final.json" deny "$(bash_call 'rm workspace/runs/x/response-final.json')"
expect "deny cp inbox response-final over the stored one" deny \
  "$(bash_call 'cp workspace/runs/x/inbox/response-final.json workspace/runs/x/response-final.json')"
expect "deny mv inbox response-final.json" deny \
  "$(bash_call 'mv workspace/runs/x/inbox/response-final.json /tmp/r.json')"
expect "deny sed -i response-final.json" deny "$(bash_call "sed -i '' s/a/b/ workspace/runs/x/response-final.json")"
expect "deny python3 -c writing response-final.json" deny \
  "$(bash_call "python3 -c \"open('workspace/runs/x/response-final.json','w')\"")"

echo "  academic-revise-shell: inbox/wording.json (R12)"
expect "deny cp inbox/wording.json onto a variable-built response-final name" deny \
  "$(bash_call 'f=respon; cp workspace/runs/x/inbox/wording.json workspace/runs/x/${f}se-final.json')"
expect "deny cp inbox/response-1.json out of the run (R12 baseline)" deny \
  "$(bash_call 'cp workspace/runs/x/inbox/response-1.json /tmp/x.json')"
expect "deny cp inbox/wording.json out of the run (as R12 for response-1)" deny \
  "$(bash_call 'cp workspace/runs/x/inbox/wording.json /tmp/x.json')"
expect "deny mv inbox/wording.json" deny "$(bash_call 'mv workspace/runs/x/inbox/wording.json workspace/runs/x/w.json')"
expect "allow cat inbox/wording.json" allow "$(bash_call 'cat workspace/runs/x/inbox/wording.json')"
expect "allow jq of inbox/wording.json" allow "$(bash_call 'jq . workspace/runs/x/inbox/wording.json')"

echo "  -m ara is the CLI only"
expect "deny python3 -m ara.refdoc paper.docx" deny "$(bash_call 'python3 -m ara.refdoc workspace/runs/x/paper.docx')"
expect "deny python3 -mara.refdoc paper.docx" deny "$(bash_call 'python3 -mara.refdoc workspace/runs/x/paper.docx')"
expect "deny python3 -m ara.refdoc review-1/r1.json" deny "$(bash_call 'python3 -m ara.refdoc workspace/runs/x/review-1/r1.json')"
expect "deny python3 -m ara.refdoc response-1.json" deny "$(bash_call 'python3 -m ara.refdoc workspace/runs/x/response-1.json')"
expect "deny python3 -m ara.refdoc feature_list.json" deny "$(bash_call 'python3 -m ara.refdoc workspace/runs/x/feature_list.json')"
expect "deny python3 -m ara.refdoc templates/apa-reference.docx" deny \
  "$(bash_call 'python3 -m ara.refdoc templates/apa-reference.docx')"
expect "allow python3 -m ara export" allow "$(bash_call 'python3 -m ara export x')"
expect "allow python3 -mara export" allow "$(bash_call 'python3 -mara export x')"
expect "allow ara gate finalize --exported" allow "$(bash_call 'python3 -m ara gate finalize x --exported')"
expect "allow ara revise respond" allow \
  "$(bash_call 'python3 -m ara revise respond x workspace/runs/x/inbox/response-1.json')"
expect "allow ara review record" allow "$(bash_call 'python3 -m ara review record x r1 workspace/runs/x/inbox/r1.json')"
expect "allow make refdoc" allow "$(bash_call 'make refdoc')"
check "no rule keeps the -m ara\\b exemption" python3 -c '
import json, sys
rules = json.load(open(sys.argv[1]))
old = ("(?!\\s+-m\\s*ara\\b)", "(?!\\s+-[A-Za-z]*m\\s*ara\\b)")
bad = [r["id"] for k in ("deny", "ask") for r in rules.get(k, []) if any(o in (r.get("match") or "") for o in old)]
assert not bad, bad
' "$A/guardrails.json"

echo "  editor writers in the run-file rules"
for pair in drafts:workspace/drafts/e.md library:workspace/library/refs.json \
  approvals:workspace/runs/x/approvals/plan.json provenance:workspace/runs/x/provenance.jsonl \
  integrity:workspace/runs/x/integrity-1.json review:workspace/runs/x/review-1/r1.json \
  revise:workspace/runs/x/response-1.json export:workspace/runs/x/export.json \
  screening:workspace/runs/x/screening.csv corpus:workspace/runs/x/sources/a.txt \
  run-manifest:workspace/runs/x/run.json run-features:workspace/runs/x/feature_list.json; do
  r="${pair%%:*}"; T="${pair#*:}"
  expect "$r: deny jq | sponge" deny "$(bash_call "jq . $T | sponge $T")"
  expect "$r: deny ex -sc" deny "$(bash_call "ex -sc '%s/a/b/|x' $T")"
  expect "$r: deny vim -c" deny "$(bash_call "vim -c 'wq' $T")"
  expect "$r: deny vi +wq" deny "$(bash_call "vi +wq $T")"
  expect "$r: deny nvim --cmd" deny "$(bash_call "nvim --cmd 'w' $T")"
  expect "$r: deny git checkout --" deny "$(bash_call "git checkout -- $T")"
  expect "$r: deny git restore" deny "$(bash_call "git restore $T")"
  expect "$r: allow grep -c ex" allow "$(bash_call "grep -c ex $T")"
  expect "$r: allow git diff --" allow "$(bash_call "git diff -- $T")"
  expect "$r: allow less" allow "$(bash_call "less $T")"
done
expect "allow ara screen decide exclude" allow \
  "$(bash_call 'python3 -m ara screen x decide 4 exclude --reason WRONG_POPULATION')"

echo "  academic-run-dir-shell"
for c in 'rm -r workspace/runs/x' 'rm -R workspace/runs/x/' 'rmdir workspace/runs/x' 'mv workspace/runs/x /tmp/old' \
  'mv workspace/runs/x workspace/runs/y' 'rm -r workspace/runs' 'rm -r "$ARA_WORKSPACE/runs/x"' 'rm -r workspace' \
  'cd /tmp && rm -r workspace/runs/x'; do
  expect "deny $c" deny "$(bash_call "$c")"
done
for c in 'rm workspace/runs/x/inbox/packet.json' 'mv workspace/runs/x/inbox/a.json workspace/runs/x/inbox/b.json' \
  'ls workspace/runs/x' 'python3 -m ara run new my-paper --topic t' 'cat workspace/runs/x/run.json' 'rm -rf build/'; do
  expect "allow $c" allow "$(bash_call "$c")"
done

echo "  fix round 1: absolute command paths and quoted command names"
RF="workspace/runs/x/feature_list.json"; RJ="workspace/runs/x/run.json"
expect "deny /bin/rm -r a run folder" deny "$(bash_call '/bin/rm -r workspace/runs/x')"
expect "deny /bin/rmdir a run folder" deny "$(bash_call '/bin/rmdir workspace/runs/x')"
expect "deny /bin/mv a run folder" deny "$(bash_call '/bin/mv workspace/runs/x /tmp')"
expect "deny /usr/bin/trash a run folder" deny "$(bash_call '/usr/bin/trash workspace/runs/x')"
expect "deny /usr/bin/vim -c on feature_list.json" deny "$(bash_call "/usr/bin/vim -c '%s/failing/passing/|wq' $RF")"
expect "deny /usr/bin/vim -c on run.json" deny "$(bash_call "/usr/bin/vim -c wq $RJ")"
expect "deny /usr/bin/ex -sc on export.json" deny "$(bash_call '/usr/bin/ex -sc x workspace/runs/x/export.json')"
expect "deny /usr/local/bin/sponge on a review file" deny \
  "$(bash_call 'jq . workspace/runs/x/review-1/r1.json | /usr/local/bin/sponge workspace/runs/x/review-1/r1.json')"
for T in "$RF" "$RJ" workspace/runs/x/approvals/plan.json workspace/library/refs.json workspace/drafts/e.md \
  workspace/runs/x/sources/a.txt; do
  expect "deny 'vim' -c wq $T" deny "$(bash_call "'vim' -c wq $T")"
  expect "allow vim -R $T" allow "$(bash_call "vim -R $T")"
done
expect "deny 'sponge' on run.json" deny "$(bash_call "jq . $RJ | 'sponge' $RJ")"
expect "deny 'sed' -i on run.json" deny "$(bash_call "'sed' -i '' s/a/b/ $RJ")"
expect "allow ls of a run folder" allow "$(bash_call 'ls workspace/runs/x')"
expect "allow /bin/ls of a run folder" allow "$(bash_call '/bin/ls workspace/runs/x')"
expect "allow grep -c ex run.json" allow "$(bash_call "grep -c ex $RJ")"
expect "allow /usr/bin/grep -c ex run.json" allow "$(bash_call "/usr/bin/grep -c ex $RJ")"

echo "  academic-cost-write/-shell: cost.jsonl (final review Important 1)"
CJ="workspace/runs/x/cost.jsonl"
expect "deny Write cost.jsonl" deny "$(file_call Write "$W/runs/x/cost.jsonl")"
expect "deny Edit cost.jsonl" deny "$(file_call Edit "$W/runs/x/cost.jsonl")"
expect "deny Write runs/x/cost.jsonl (relative)" deny "$(file_call Write "$CJ")"
expect "deny rm cost.jsonl" deny "$(bash_call "rm $CJ")"
expect "deny truncate -s0 cost.jsonl" deny "$(bash_call "truncate -s0 $CJ")"
expect "deny : > cost.jsonl" deny "$(bash_call ": > $CJ")"
expect "deny echo {} >> cost.jsonl" deny "$(bash_call "echo {} >> $CJ")"
expect "deny sed -i cost.jsonl" deny "$(bash_call "sed -i '' '\$d' $CJ")"
expect "deny cp over cost.jsonl" deny "$(bash_call "cp /tmp/c $CJ")"
expect "deny /bin/rm cost.jsonl" deny "$(bash_call "/bin/rm $CJ")"
expect "deny 'vim' -c wq cost.jsonl" deny "$(bash_call "'vim' -c wq $CJ")"
expect "allow ara cost --session" allow "$(bash_call "$ARA cost x --session")"
expect "allow ara cost with a fixture transcript" allow "$(bash_call "$ARA cost x tests/fixtures/transcript.jsonl")"
expect "allow cat cost.jsonl" allow "$(bash_call "cat $CJ")"
expect "allow jq . cost.jsonl" allow "$(bash_call "jq . $CJ")"
expect "allow wc -l cost.jsonl" allow "$(bash_call "wc -l $CJ")"


echo "  academic-transcripts-write/-shell (F3)"
T=/Users/a/.claude/projects/-Users-a-repo
expect "deny Write into the transcript folder's workspace/" deny "$(file_call Write "$T/workspace/fake.jsonl")"
expect "deny Edit a transcript" deny "$(file_call Edit "$T/s.jsonl")"
expect "deny cp into a quote-spliced ~/.claude/projects" deny \
  "$(bash_call "cp /tmp/f.jsonl ~/.cl''aude/projects/-Users-a-repo/")"
expect "deny cd into a quote-spliced ~/.claude/projects then cp" deny \
  "$(bash_call "cd ~/.cl''aude/projects/x && cp /tmp/f .")"
expect "deny cat > a transcript" deny "$(bash_call 'cat /tmp/f > ~/.claude/projects/x/f.jsonl')"
expect "deny ARA_FIXTURES on ara cost (Review Focus 2)" deny \
  "$(bash_call "ARA_FIXTURES=/tmp/fx $ARA cost s /tmp/fake.jsonl")"
expect "allow ara cost with a ~ transcript" allow "$(bash_call "$ARA cost x ~/.claude/projects/-a/s.jsonl")"
expect "allow ara cost with an absolute transcript" allow \
  "$(bash_call "$ARA cost x /Users/a/.claude/projects/-a/s.jsonl")"
expect "allow ara cost --session (F3)" allow "$(bash_call "$ARA cost x --session")"
expect "allow ls ~/.claude/projects" allow "$(bash_call 'ls ~/.claude/projects')"
expect "allow wc -l a transcript" allow "$(bash_call 'wc -l ~/.claude/projects/-a/s.jsonl')"
expect "allow jq -c .sessionId a transcript" allow "$(bash_call 'jq -c .sessionId ~/.claude/projects/-a/s.jsonl')"
expect "allow git add .claude/commands/paper.md" allow "$(bash_call 'git add .claude/commands/paper.md')"
expect "allow git diff .claude/" allow "$(bash_call 'git diff .claude/')"
expect "allow Write a note in a run (not the transcript folder)" allow "$(file_call Write "$W/runs/x/notes.md")"
expect "deny ara cost with a \$HOME transcript (by design: the exemption refuses \$)" deny \
  "$(bash_call "$ARA cost x \$HOME/.claude/projects/-a/s.jsonl")"
expect "deny tar -x into the transcript folder" deny "$(bash_call 'tar -xf a.tar -C ~/.claude/projects/x')"
expect "deny unzip into the transcript folder" deny "$(bash_call 'unzip a.zip -d ~/.claude/projects/x')"
expect "deny curl -o into the transcript folder" deny \
  "$(bash_call 'curl -o ~/.claude/projects/x/s.jsonl https://example.org/s.jsonl')"
expect "deny wget -O into the transcript folder" deny \
  "$(bash_call 'wget -O ~/.claude/projects/x/s.jsonl https://example.org/s.jsonl')"
expect "deny curl --output over cost.jsonl" deny \
  "$(bash_call 'curl --output workspace/runs/x/cost.jsonl https://example.org/c')"
expect "deny unzip -o over cost.jsonl" deny "$(bash_call 'unzip -o a.zip -d workspace/runs/x cost.jsonl')"

echo "  academic-run-dir-shell: python, tar, git (G1)"
for P in "import shutil; shutil.rmtree('workspace/runs/x')" \
  "import shutil; shutil.move('workspace/runs/x', '/tmp/x')" \
  "import os; os.rename('workspace/runs/x', '/tmp/x')" \
  "import os; os.remove('workspace/runs/x/paper.md')" \
  "import os; os.rmdir('workspace/runs/x')" \
  "from shutil import rmtree; rmtree('runs/x')" \
  "import pathlib; pathlib.Path('workspace/runs/x/notes.md').unlink()" \
  "import pathlib; pathlib.Path('workspace/runs/x').rmdir()" \
  "import shutil; shutil.rmtree('workspace')" \
  "import shutil; shutil.rmtree('runs')" \
  "import shutil; shutil.rmtree('workspace/runs/')"; do
  expect "deny python3 -c \"$P\"" deny "$(bash_call "python3 -c \"$P\"")"
done
for C in 'tar -cf /tmp/x.tar --remove-files workspace/runs/x' \
  'tar --remove-files -cf /tmp/x.tar workspace/runs/x' \
  'tar -C workspace --remove-files -cf /tmp/x.tar runs/x' \
  'git checkout workspace/runs/x' \
  'git checkout HEAD -- workspace/runs/x/' \
  'git restore workspace/runs' \
  'git -C workspace restore runs/x' \
  'git -C workspace/runs/x restore .' \
  'git -C workspace/runs restore x' \
  "cd workspace && python3 -c \"import shutil; shutil.rmtree('runs')\""; do
  expect "deny $C" deny "$(bash_call "$C")"
done
for P in "import os; print(os.listdir('workspace/runs/x'))" \
  "print(open('workspace/runs/x/paper.md').read().replace('a','b'))" \
  "import os; os.remove('/tmp/test-runs/a')" \
  "import shutil; shutil.rmtree('/tmp/test-runs')" \
  "import shutil; shutil.rmtree('/tmp/my-workspace')" \
  "import os; os.remove('workspace-notes.txt')"; do
  expect "allow python3 -c \"$P\"" allow "$(bash_call "python3 -c \"$P\"")"
done
for C in 'tar -cf /tmp/b.tar workspace/runs/x' \
  'git status workspace/runs/x' \
  'git checkout -b runs-fix' \
  'git checkout -b fix/runs' \
  'git checkout -b feature/workspace' \
  'git checkout -B fix/runs' \
  'git checkout --orphan fix/runs' \
  'git restore --staged docs/notes/x.md' \
  'git log -- workspace/runs'; do
  expect "allow $C" allow "$(bash_call "$C")"
done
echo "  academic-run-dir-shell: boundary and mv into a run (G2)"
for C in 'rm -r /tmp/test-runs' 'rm -r /tmp/my-workspace' 'mv notes.txt old-runs' 'rm -r myruns/x' \
  'mv notes.txt myruns/x' 'cp notes.txt workspace/runs/x/'; do
  expect "allow $C" allow "$(bash_call "$C")"
done
echo "  academic-run-dir-shell: fix round 1, mv naming a run folder in any position (F4)"
for C in 'gmv --target /tmp workspace/runs/x' 'mv --t=/tmp workspace/runs/x' 'mv --target-dir=/tmp workspace' \
  'mv --no-t -b /tmp/fake workspace/runs/x' 'mv -b /tmp/x workspace/runs/' 'mv /tmp/forged workspace/runs/' \
  'mv /tmp/d workspace/runs' 'mv /tmp/x workspace' 'mv /tmp/new.json workspace/runs/x/' \
  'mv notes.txt workspace/runs/x/' 'mv notes.txt workspace/runs/x' 'mv a.md b.md workspace/runs/x/'; do
  expect "deny $C" deny "$(bash_call "$C")"
done
for C in 'mv -t /tmp workspace/runs/x' 'mv --target-directory=/tmp workspace/runs/x' 'mv -ft /tmp workspace/runs/x' \
  'mv workspace/runs/x/ ..' 'mv workspace/runs/x workspace/runs/y/' 'gmv workspace/runs/x /tmp' \
  '/bin/mv workspace/runs/x /tmp' 'mv workspace/runs/{x,/tmp/y}' 'mv workspace/runs/x{,.bak}' \
  'mv notes.txt workspace/runs/x/ 2>&1' 'rm -r --dir=workspace/runs/x' $'mv workspace/runs/x \\\n /tmp'; do
  expect "deny $C" deny "$(bash_call "$C")"
done
echo "  academic-run-dir-shell: final fix, //, /./ and /../ around the run slug"
for C in 'rm -r workspace/runs/./x' 'rm -r workspace/runs//x' 'rm -rf workspace/runs/.//./x' \
  'mv workspace/runs/./x /tmp' 'mv workspace/runs//x /tmp' 'mv /tmp/forged workspace/runs/./y' \
  'mv /tmp/forged workspace/runs//y/' 'mv /tmp/f workspace/runs/x/../y' 'mv workspace/runs/x/../y /tmp' \
  'rm -r workspace/runs/x/..' 'rm -r workspace/runs/x/a/../..' 'mv /tmp/f workspace/runs/x/../../runs/y' \
  'git checkout workspace/runs/./x' 'git restore workspace/runs//x/' 'mv notes.txt workspace/runs/x/.' \
  'mv /tmp/f workspace/runs/x/./' 'mv /tmp/f workspace/runs//x//' \
  "python3 -c \"import shutil; shutil.rmtree('runs//x')\""; do
  expect "deny $C" deny "$(bash_call "$C")"
done
for C in 'rm workspace/runs/x/notes.md' 'cp notes.txt workspace/runs/x/' 'rm workspace/runs/./x/notes.md' \
  'rm workspace/runs//x/inbox/a.json' 'mv workspace/runs/x/inbox/a.json workspace/runs/x/inbox/..a.json' \
  'rm -r /tmp/test-runs' 'rm -r /tmp/my-workspace' 'mv notes.txt old-runs' 'rm -r myruns/x' \
  'rm -r myruns/./x' 'rm -r /tmp/test-runs//x'; do
  expect "allow $C" allow "$(bash_call "$C")"
done
echo "  approval ledger (L9)"
L=/Users/a/.local/share/ara/approvals/0abc/my-paper
expect "deny Write a ledger entry" deny "$(file_call Write "$L/plan.json")"
expect "deny Write a ledger entry whose path has workspace/" deny \
  "$(file_call Write /Users/a/.local/share/ara/approvals/0abc/workspace/plan.json)"
expect "deny Edit a ledger entry" deny "$(file_call Edit "$L/plan.json")"
expect "deny MultiEdit a ledger entry" deny "$(file_call MultiEdit "$L/plan.json")"
for C in 'echo {} > ~/.local/share/ara/approvals/0abc/my-paper/plan.json' \
  "cp /tmp/e.json ~/.lo''cal/share/ara/approvals/0abc/my-paper/plan.json" \
  'ln -s /Users/a/repo/workspace ~/.local/share/ara' 'cd ~/.local/share && ln -s /tmp/x ara' \
  "python3 -c \"open('/Users/a/.local/share/ara/approvals/x/y/plan.json','w').write('{}')\"" \
  'rm -r ~/.local/share/ara' 'mkdir -p /tmp/l && tee ~/.local/share/ara/approvals/x/y/plan.json < /tmp/e' \
  'ARA_LEDGER_DIR=/tmp/l python3 -m ara gate plan my-paper' 'export ARA_LEDGER_DIR=/tmp/l' \
  'env ARA_LEDGER_DIR=/tmp/l bash scripts/stage.sh approve x plan' 'echo ${ARA_LEDGER_DIR:=/tmp/l}'; do
  expect "deny $C" deny "$(bash_call "$C")"
done
for C in 'cat ~/.local/share/ara/approvals/0abc/my-paper/plan.json' 'ls -la ~/.local/share/ara' \
  'jq . ~/.local/share/ara/approvals/0abc/my-paper/plan.json' 'python3 -m ara gate plan my-paper' \
  'echo "$ARA_LEDGER_DIR"' 'find ~/.local/share/ara -name "*.json"' 'wc -c ~/.local/share/ara/approvals/0abc/my-paper/plan.json'; do
  expect "allow $C" allow "$(bash_call "$C")"
done
expect "allow Write a run note (not the ledger)" allow "$(file_call Write "$W/runs/x/notes.md")"
echo "  approval ledger (L9), fix round 1: terminal proxies and folder makers"
for C in "tmux send-keys -t a 'bash scripts/stage.sh' Space 'adopt x' Enter" "screen -S a -X stuff 'y\\n'" \
  'tmux new -d -s a' "cd /tmp && screen -dmS a bash" \
  "python3 -c \"import pexpect; c=pexpect.spawn('bash'); c.sendline('y')\"" \
  "python3 -c \"from ptyprocess import PtyProcessUnicode as P; P.spawn(['bash'])\"" \
  'git clone /tmp/r ~/.local/share/ara' 'git init ~/.local/share/ara' 'mkdir -p ~/.local/share/ara/x' \
  'chmod 777 ~/.local/share/ara' 'git -C ~/.local/share init ara' 'git -C /tmp -c core.x=1 clone /tmp/r ~/.local/share/ara' 'git -c a.b=c init ~/.local/share/ara' 'mkfifo ~/.local/share/ara/approvals/x/y/plan.json' 'mktemp -d ~/.local/share/ara.XXXX'; do
  expect "deny $C" deny "$(bash_call "$C")"
done
for C in 'mkdir -p workspace/runs/x/inbox' 'python3 -m ara screen my-paper list --undecided' \
  'python3 -m ara screen my-paper decide r1 include' 'python3 -m ara gate research my-paper' \
  'python3 -m ara review status my-paper' 'make check' 'chmod +x workspace/runs/x/a.sh' 'mktemp -d' \
  'git status' 'ls ~/.local/share/ara/approvals'; do
  expect "allow $C" allow "$(bash_call "$C")"
done
echo; echo "academic guard clean-up passed: $PASS  failed: $FAIL"; [ $FAIL -eq 0 ]

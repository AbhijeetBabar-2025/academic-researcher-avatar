# Adding or updating an avatar

An avatar is a folder in `avatars/` that fills four seams (see `kernel/ARCHITECTURE.md`).
You never edit `kernel/` to add one.

## 1. Create it
```bash
bash scripts/avatar.sh new accounting "Bookkeeping and reconciliation; read-only on money"
```
This copies `avatars/_template/` and validates the result.

## 2. Fill the four files
| File | What to write | Rules |
| --- | --- | --- |
| `INSTRUCTIONS.md` | Role, what to read first, domain rules (with why + expiry), definition of done | Under 150 lines; detail goes in `avatars/<name>/docs/` |
| `guardrails.json` | Extra `deny` and `ask` rules | No `allow`; ids must not start with `core-`; each rule has `id, tool, what, why, fix`; optional `match` regex and `field` (`subject` or `input`) |
| `feature_list.json` | Features as behaviour + verification command + state + evidence | One session per feature; states `not_started, active, blocked, passing` |
| `verify.sh` | The avatar's definition of evidence; exit 0 = done | Print failures as WHAT / WHY / FIX |

`avatar.json` names the skills and tools the avatar uses and its `verify` command.

## 3. Check and switch
```bash
bash scripts/avatar.sh validate accounting
bash scripts/avatar.sh switch accounting     # or /avatar switch accounting
make check
```

## 4. Test your guardrails
Add cases to `tests/run.sh` (phase4 shows the pattern: `expect_decision "<name>" deny "<tool call JSON>"`).
An untested guardrail fails silently on the one call that matters.

## Updating an avatar
- Change one file at a time and run `bash scripts/avatar.sh validate <name>` after each.
- Tightening a rule is always allowed. To relax one, delete the avatar rule; core rules cannot be relaxed.
- Review rules monthly: delete any whose expiry has passed (L04, L12).

## Rule writing tips
- `tool` matches the tool name (`^Bash$`, `^mcp__.*gmail.*`).
- `match` matches the Bash command, else the file path, else the input JSON. Use `"field": "input"`
  to match the whole input JSON (for example, the text an Edit writes).
- Regexes use jq's Oniguruma syntax; lookahead `(?!...)` works.

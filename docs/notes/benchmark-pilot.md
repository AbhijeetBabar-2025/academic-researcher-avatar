# Benchmark pilot: runbook

The pilot is one full ARA run on topic T1 (`evals/BENCHMARK.md`). It measures what a full run costs, which sets
the per-system cap. The budget is USD 30, approved by the user on 2026-12-06. Only the user can start it, because
it spends tokens and each stage needs the user's approval in their own terminal.

## Before you start

- Settings are fixed in `evals/BENCHMARK.md` `## Frozen settings`: the model, the seed, the prices and the
  15,000,000-token cap.
- Use a throwaway workspace so the pilot never mixes with your coursework:
  `export ARA_WORKSPACE="$(mktemp -d)/pilot-ws"` and `mkdir -p "$ARA_WORKSPACE"`. Write the path down.

## Run it

1. In that same terminal, start Claude Code in the repo: `cd <repo> && claude --model claude-opus-5-5`.
2. Type:
   `/paper new "Harness engineering in AI development"`. Tell it: 2000 words, years 2022-2026, paper type
   literature-review, token cap 15000000, drafting on. It runs
   `python3 -m ara run new pilot-t1 --topic ... --words 2000 --from 2022 --to 2026 --token-cap 15000000`.
3. At each approval stop, run the printed `ARA_WORKSPACE=... bash scripts/stage.sh approve pilot-t1 <name>` line in a
   second terminal. Read what it shows, answer `y`, then tell the session you approved.
4. At each stop, the session prints a `COST:` line. At 80% it warns you; at the cap it stops. Do not raise the cap
   during the pilot. A run that hits the cap is recorded as incomplete.
5. Keep going until `finalize` and `export` are done, or until the cap stops the run.

## After it ends

- Run `python3 -m ara cost pilot-t1 --session` for the token counts, or read `runs/pilot-t1/cost.jsonl`.
- USD = (input x 4.00 + output x 20.00 + cache_write x 5.00 + cache_read x 0.20) / 1,000,000.
- Suggested cap per system per topic = 1.5 x the pilot USD (see `## Cost cap`). Your approval of that cap is the
  next step. Then run the remaining eight runs, which need a new approval for their total spend.
- Keep the run folder: its draft and references are the ARA/T1 result, scored with the rest.

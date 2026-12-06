---
description: Run a maker-checker loop on the active avatar's next feature until its check passes
argument-hint: [feature-id] [max-rounds]
---

Run a maker-checker loop in the **active avatar**. Arguments: $ARGUMENTS
(feature id, default = the avatar's active or first not_started feature; max rounds, default 5).

Setup (once):
1. `bash scripts/avatar.sh status` to get the avatar and feature.
2. If missing, create `avatars/<avatar>/loop/goal.md` from `kernel/loop/goal-template.md`
   and `avatars/<avatar>/loop/loop-state.md` from `kernel/loop/loop-state-template.md`.
3. Set the feature's state to `active` (WIP = 1).

Each round:
1. **Maker**: you, following `kernel/loop/maker-prompt.md` with the avatar and feature filled in.
2. **Checker**: start a subagent with a fresh context (Agent tool) and give it only
   `kernel/loop/checker-prompt.md` with the avatar and feature filled in, plus the goal file path.
   Do not pass it your reasoning. The checker runs `scripts/verify-feature.sh`, the judge of done.
3. Append the round to `loop-state.md`: what the maker did, the checker verdict, its evidence.
4. Stop when: the checker says `VERDICT: pass` and verify-feature printed PASSING;
   or max rounds is reached; or the same failure repeats 2 rounds; or a human decision is needed.

At the end, update `avatars/<avatar>/progress.md` and report: rounds used, final verdict,
what remains. Never mark the feature passing by hand; the guard blocks it anyway.

# Goal (copy to avatars/<avatar>/loop/goal.md and fill in)

<!-- Adapted from learn-harness-engineering (MIT), Lecture 13 goal template. -->

## Goal
<!-- One sentence: the end state, not the next step. -->

## Avatar
<!-- Which avatar runs this loop. Its guardrails and verify.sh apply. -->

## Feature
<!-- The feature id in avatars/<avatar>/feature_list.json this loop drives to passing. -->

## Acceptance criteria (each checkable by a command)
- [ ] `bash scripts/verify-feature.sh avatars/<avatar>/feature_list.json <id>` prints PASSING
- [ ] `make check` exits 0

## Scope
Fair game:
- 
Hands off:
- Anything the avatar's guardrails deny; core files under `kernel/`.

## Stop conditions
- All acceptance criteria pass (the checker confirms; the maker never decides).
- Max rounds: 5
- No progress for 2 consecutive rounds (same failure repeats): stop and report.
- A blocker that needs a human (credentials, approval, a product decision): stop and ask.

## Budget
- Max rounds as above; stop early if the context is more than about 60% used and write state.

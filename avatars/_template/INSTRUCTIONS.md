# Avatar: __AVATAR_NAME__

__AVATAR_DESCRIPTION__

## Role
<!-- One or two sentences: what this avatar does and for whom. -->

## Read first
1. `avatars/__AVATAR_NAME__/progress.md`: current state and next steps.
2. `avatars/__AVATAR_NAME__/feature_list.json`: pick ONE `not_started` feature.

## Domain rules (soft; hard rules go in guardrails.json)
<!-- Each rule: the rule, why it exists, when it can be removed. -->

## Definition of done
`bash avatars/__AVATAR_NAME__/verify.sh` exits 0, then `make check` exits 0.
Mark a feature passing only with `bash scripts/verify-feature.sh avatars/__AVATAR_NAME__/feature_list.json <id>`.

## Topic docs (read only when needed)
<!-- - `avatars/__AVATAR_NAME__/docs/<topic>.md`: when to read it -->

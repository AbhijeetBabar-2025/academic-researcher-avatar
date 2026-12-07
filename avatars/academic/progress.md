# academic progress

## Current State
- The avatar works on the `workspace/` layout and calls `python3 -m ara` for sources and references.
- Last verified: never

## Done
- Ported from the research-assistant academic avatar (scholar.py became the `ara` package).

## In progress

## Known issues
- OpenAlex relevance search is noisy; short, specific phrases work best.
- All findings are abstract-level unless the full text was read; peer_review_confirmed is unknown until the user checks.
- Data analysis needs packages (pandas, statsmodels or similar); not added until the user approves them.

## Next steps
1. Run `bash scripts/verify-feature.sh avatars/academic/feature_list.json academic-001`.
2. The stage pipeline (run intake, gates, approvals) arrives in later tasks.

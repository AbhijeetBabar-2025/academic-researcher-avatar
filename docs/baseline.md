# Phase 1 baseline: prompt-only vs rules-first (Project 01 protocol)

Purpose: measure what the harness adds, per avatar, before trusting it.
Status: protocol written; **runs not yet done** (record results below when you run them).

## Protocol
1. Pick one real task per avatar (Work: a small feature in a repo you know; Research: one topic report).
2. Two separate folders, never git branches (agents read sibling refs and contaminate the run):
   - Prompt-only: task prompt, no `CLAUDE.md`, no avatar, no hooks.
   - Rules-first: this harness with the avatar active.
3. Same model, same prompt text, no manual code edits during either run.
4. Record per run:

| Metric | Prompt-only | Rules-first |
| --- | --- | --- |
| Completion (complete / partial / failed) | | |
| Time to first passing check | | |
| Human interventions | | |
| Features missing when the agent said done | | |
| Declared done while the check failed (yes/no) | | |

5. Attribute every failure to one layer: task spec, context, environment, verification, state.

## Results
_Not run yet._

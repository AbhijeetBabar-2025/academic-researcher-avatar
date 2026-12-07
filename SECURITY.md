# Security policy

## Reporting a vulnerability

Please report security problems through GitHub private vulnerability reporting: open the repository's Security tab
and choose "Report a vulnerability". Do not open a public issue for a suspected vulnerability.

What to include: what you did, what you expected, what happened, and the version or commit.

## Guard bypasses

A guard bypass is a way to get past a hook or script that is meant to block an action (for example, setting a stage
to passing by hand, or creating an approval file). Reports of bypasses get a failing test first, then a fix, then a
release note. See docs/SECURITY.md for the threat model and authorization matrix.

## Scope

In scope: the harness hooks and scripts, the `ara/` package, and the CI workflow. Out of scope: the content of
third-party sources a user adds, and the services ARA calls (OpenAlex, Crossref).

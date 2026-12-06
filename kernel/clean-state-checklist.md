# Clean-state checklist (every avatar, every session exit)

<!-- Adapted from learn-harness-engineering (MIT), Lecture 12. -->

A session is complete only when the feature is verified **and** every box below is true.

- [ ] Build / lint: `make lint` passes
- [ ] Tests: `make check` passes (including tests that existed before this session)
- [ ] Progress: the active avatar's `progress.md` Current State and Next steps are updated
- [ ] Feature list: states are true (passing only via `scripts/verify-feature.sh`; stuck = `blocked` + note)
- [ ] No stray artifacts: no debug prints, temp files, commented-out code, or `TODO` added this session
- [ ] Startup path works: `bash kernel/hooks/session-start.sh` prints the avatar and next feature
- [ ] Decisions recorded in `DECISIONS.md` if any were made

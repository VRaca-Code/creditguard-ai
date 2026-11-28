## Summary

<!-- What changes and why. Reference the backlog ID, e.g. LG-01. -->

Backlog item:

## Changes

-

## Verification

<!-- Paste the actual commands and results. Do not summarise results you did not observe. -->

| Check | Command | Result |
| --- | --- | --- |
| Backend tests (SQLite) | `make test` | |
| Backend tests (PostgreSQL) | `CREDITGUARD_TEST_BACKEND=postgres make test` | |
| Frontend | `cd web && npm run typecheck && npm test` | |

Skipped tests, and why:

## Not verified

<!-- Frameworks, services or providers this change depends on that did not run. Write "none" if everything ran. -->

## Checklist

- [ ] No secrets, keys or real financial documents added
- [ ] Financial calculations remain deterministic Python
- [ ] No silent fallback from a live LLM to deterministic execution; execution mode recorded correctly
- [ ] No claim of independent validation; `VALIDATOR_MODE=not_performed` unchanged
- [ ] Organisation scoping and permissions on any new route
- [ ] Tests added or updated; no assertion weakened, no skip hidden
- [ ] `CHANGELOG.md` and the backlog item updated

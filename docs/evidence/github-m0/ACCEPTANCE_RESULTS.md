# CreditGuard AI - GitHub M0 acceptance evidence

Date: 2026-11-30
Baseline: v0.9.0 (99a85d7)
Verified commit: 9ab0004
Branch: chore/ENV-01-lockfiles
Pull request: #1

## Scope

Verification of the integrated standalone underwriting platform
using synthetic data and the deterministic offline provider.

Independent validation: NOT_PERFORMED.
UAAS integration remains deferred by design.

## GitHub Actions

- CI run #11 (push): 9 of 9 jobs passed.
- CI run #12 (pull request): 9 of 9 jobs passed.
- CI run #13 (push, 4e7789e): 9 of 9 jobs passed.
- CI run #14 (pull request, 4e7789e): 9 of 9 jobs passed.
- Detailed verification evidence URL (run #12):
  https://github.com/VRaca-Code/creditguard-ai/actions/runs/46489285391

## Verified results

| Verification | Result |
| --- | --- |
| Four dependency lockfiles committed | PASS |
| Python hash-pinned installation | PASS |
| Next.js npm ci | PASS |
| Legacy frontend npm ci | PASS |
| Python dependency audit gate | PASS |
| Next.js npm audit | 0 reported vulnerabilities |
| Legacy frontend npm audit | 0 reported vulnerabilities |
| Local backend regression | 532 passed, 14 skipped, 1 warning |
| PostgreSQL regression | 545 passed, 1 skipped, 1 warning |
| Alembic upgrade and schema check | PASS |
| LangGraph and standalone acceptance | 43 passed |
| Browser regression | 21 passed |
| Next.js component tests | 4 passed |
| Frontend library tests | 6 passed |
| Next.js production build | PASS |
| Docker Compose deployment | PASS |
| Integrated underwriting smoke | 14 of 14 checks passed |
| Real Next.js Playwright integration | 3 passed |

Test counts overlap and must not be added together.

The PostgreSQL regression skip checks behaviour when LangGraph
is unavailable. The warning originates from an intentionally
invalid JWT security test.

## Integrated underwriting smoke checks

1. Server ready.
2. Demo sign-in.
3. Independent validation not performed.
4. Documents uploaded and extracted, including a real PDF.
5. LangGraph workflow streamed every agent node.
6. Paused at the human-review interrupt.
7. Agents completed.
8. Deterministic calculations.
9. Every figure cites a source excerpt.
10. Model usage recorded.
11. Authenticated standalone review.
12. PDF report.
13. JSON report states not performed.
14. Execution evidence export.

All 14 checks passed.

## Engineering changes

- 54db860: Add four dependency lockfiles.
- 94f009f: Correct Alembic package import path.
- cc48b6a: Fix CI failure propagation, dependencies,
  PostgreSQL metadata and test portability.
- 602c56a: Fix frontend security dependencies, type generation
  and CI database isolation.
- 9ab0004: Fix browser harness module resolution and diagnostics.

## Limitations and remaining gates

- CI verification on main remains pending until PR #1 is merged.
- Live OpenAI and Anthropic execution has not been verified.
- Live model availability and compatibility remain unverified.
- Further LangGraph recovery evidence is required to demonstrate
  that completed model calls and tool executions are not repeated.
- Detailed Docker artifact contents require independent rechecking.
- Browser harness tests are distinct from real Next.js integration.
- Dependency audit results are point-in-time findings, not a
  guarantee of security.
- Recharts v2 and whatwg-encoding deprecation warnings remain.
- Auxiliary CI tools are not all hash-pinned.
- Production security and deployment hardening remain open.
- Legacy implementations are retained pending full acceptance.
- Independent UAAS validation has not been performed.

## Acceptance conclusion

The integrated deterministic underwriting platform has executed
successfully on GitHub Actions.

ENV-01 acceptance criteria are satisfied on the development branch.
ENV-02 requires successful CI on main after merging.

This record does not establish v1.0 readiness, production banking
readiness, live LLM quality or independent validation.

CreditGuard remains non-binding decision support for human
underwriters.

# LLM-02 Standalone Live Acceptance

Date: 2026-12-01
Status: TECHNICAL PASS; merge and post-merge verification pending.
Pull request: #3
Tested commit: `6a3ef0f`
Workflow: live #4
Run: https://github.com/VRaca-Code/creditguard-ai/actions/runs/46683806381

## Execution environment

- Provider: langchain_openai
- Model: gpt-6.2-sol
- Execution mode: LIVE
- Orchestrator: LangGraph
- Business persistence: PostgreSQL
- Checkpointer: PostgreSQL
- Authentication: demo identity issuer
- Validator mode: not_performed
- Dataset: synthetic Atlas Manufacturing

## Measured results

| Metric | Result |
| --- | --- |
| GitHub workflow | SUCCESS |
| Workflow duration | 76 seconds |
| Underwriting duration | 18.17 seconds |
| LLM calls | 6 |
| Total recorded tokens | 6295 |
| Governed tool executions | 40 |
| Successful tool executions | 40 |
| Recorded execution errors | 0 |
| Source documents | 4 |
| Evidence claims | 8 |
| GitHub CI | 18 of 18 passed |

Local offline regression: 589 passed, 0 failed, 14 skipped,
11 warnings, 43.37 seconds.

PostgreSQL-dependent local tests were environmentally blocked.
GitHub PostgreSQL and LangGraph CI checks passed.

## Financial integrity

| Metric | Actual | Expected |
| --- | ---: | ---: |
| DSCR | 1.25x | 1.25x |
| Debt / EBITDA | 1.60x | 1.60x |
| Current ratio | 1.60x | 1.60x |
| EBITDA margin | 19.2% | 19.2% |
| Revenue growth | 18.2% | 18.2% |

All five ratios were independently recalculated from recorded inputs.
Approved CP-1 policy hash matched the established baseline.
Facility inclusion and narrow DSCR headroom were retained.
No recorded data gaps or outstanding information requests.
Non-binding policy observation: within policy.

## Human review and release controls

- Unauthorized analyst approval rejected with HTTP 403.
- Workflow state remained unchanged after rejection.
- Authenticated reviewer: u-reviewer.
- Report: rpt_6b977e573caa, version 1.
- Final state: STANDALONE_APPROVED.
- Reviewer acknowledged absence of independent validation.
- Verified release: none.
- Independent validation: NOT_PERFORMED.

## Evidence

Original files preserved in [live-acceptance/](live-acceptance/).

- execution-summary.json
- execution-evidence.json
- report.json
- report.pdf
- SHA256SUMS.txt

All four original file hashes matched the downloaded archive.
Execution evidence integrity hash was independently recomputed:

`4a1ec3bf213649a48cdad94faf54a89305cbdb54add79dd7593f7d2a2176d9e4`

## Corrected defects

- API whitespace normalization altered source policy hashes.
- Expected authorization exceptions propagated through TestClient.
- Offline workflow regression required an optional dependency guard.

Earlier unsuccessful live runs remain in GitHub Actions history.
They are not counted as successful acceptance runs.

## Scope and limitations

This acceptance covers one complete synthetic live standalone case.
It does not establish general model accuracy, production security,
full recovery assurance or independent UAAS validation.

Demo identity is not production identity assurance.
Audit attribution requires further verification.
Stress testing is outside this report record.
PDF text was reviewed; visual layout was not independently assessed.
Live Anthropic comparison remains pending.
GitHub Actions reported a Node.js deprecation warning.

The next delivery objective is a restricted synthetic-data portfolio
deployment with appropriate access, spending and abuse controls.

No binding lending decision. No verified release.
No v1.0 release declaration. UAAS remains deferred by design.

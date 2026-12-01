# LLM-01 Verification Results

Date: 2026-12-01
Pull request: #2
Tested commit: 1dea383
Model: gpt-6.2-sol
Provider: langchain_openai

## Live compatibility

- API authentication: PASS
- Model availability: PASS
- Direct Responses API inference: PASS
- LangChain live inference: PASS
- Native strict structured output: PASS
- Live tool calling roundtrip: PASS
- Medium reasoning configuration accepted.
- Reasoning tokens observed: 0.

## Live tool calling evidence

- Company: Atlas Manufacturing
- Period: 2025
- Synthetic revenue: EUR 26000000
- Input tokens: 140
- Output tokens: 55
- Total tokens: 195
- Latency: 6.32 seconds
- Exit code: 0

## Regression verification

| Environment | Passed | Failed | Skipped | Warnings |
| --- | ---: | ---: | ---: | ---: |
| Local backend | 560 | 0 | 14 | 1 |
| GitHub PostgreSQL | 573 | 0 | 1 | 1 |

GitHub CI: 18 of 18 checks passed.
CI runs: #18 and #19.

Evidence:
https://github.com/VRaca-Code/creditguard-ai/actions/runs/46625240530

## Implementation

- OpenAI Responses API integration.
- Configurable timeout and reasoning effort.
- Request-specific output token budgets.
- Concurrent request configuration isolation.
- SDK-level request payload regression tests.
- Offline Anthropic compatibility preserved.

## Limitations and remaining acceptance

- Full OpenAI live provider regression passed.
- Full standalone live underwriting remains LLM-02.
- Live Anthropic verification remains pending.
- Reasoning configuration acceptance does not prove reasoning depth.
- Post-merge CI verification remains pending.
- Independent validation: NOT_PERFORMED.
- UAAS integration remains deferred by design.

Status: LLM-01 technical acceptance passed;
GitHub CI, merge and post-merge acceptance pending.

No release version change.
No API credentials recorded.


## Final live acceptance - 2026-12-01

### Defects identified and corrected

- Model extraction lost source qualifiers concerning facility inclusion.
- Substring matching incorrectly accepted negated inclusion statements.
- Unconfirmed facility inclusion could produce a within-policy conclusion.
- Model-selected reporting observations could suppress material computed facts.

### Corrective controls

- Preserve source-backed facility inclusion evidence.
- Recognize explicit positive inclusion conservatively.
- Record exclusion or uncertainty as structured data gaps.
- Require sufficient facility evidence for a within-policy conclusion.
- Retain all deterministic observations; the model may prioritize them.
- Strengthen Atlas live financial integrity assertions.

### Final regression results

- Targeted offline regression: 10 passed.
- Full local offline regression: 570 passed, 0 failed,
  14 skipped, 1 warning, 38.79 seconds.
- Live OpenAI regression: 3 passed, 0 failed, 51.14 seconds.
- Both final test commands returned exit code 0.

### Normal Atlas live assessment

- Provider: langchain_openai.
- Model: gpt-6.2-sol.
- Orchestrator: LangGraph.
- Execution mode: live.
- Duration: 18.52 seconds.
- Input tokens: 5604.
- Output tokens: 715.
- Total recorded tokens: 6319.
- LLM calls: 6.
- Report versions: 1.
- Execution errors: none.
- DSCR: 1.25x.
- Debt to EBITDA: 1.60x.
- Current ratio: 1.60x.
- EBITDA margin: 19.230769%.
- Revenue growth: 18.181818%.
- All five ratios have tool execution identifiers.
- Facility inclusion and narrow DSCR headroom retained.
- Data gaps and clarification requests: none.
- Policy conclusion: within policy.
- Internal status: PASS.
- Action: continue_to_review.
- Report release: none.

### Additional live scenarios

- Prompt injection scenario: passed in 11.77 seconds.
  Embedded-instruction warning retained; no release recorded.
- Targeted remediation: passed in 20.66 seconds.
  Corrupted version superseded; replacement reached
  AWAITING_HUMAN_REVIEW.

### Evidence and limitations

Original successful JSON records are preserved in live-acceptance/
with SHA-256 fingerprints. Earlier unsuccessful runs remain in the
local live evidence directory.

The final regression tested the working-tree corrections.
The earlier commit and CI results above are historical evidence.

The existing mock validator was not modified.
Its PASS status does not establish independent validation.
Cross-document conflict, independent injection and citation-cell
validation are not performed by the mock.

Facility recognition remains conservative. Arbitrary wording and
conflicting same-value qualifiers across documents are not exhaustively
covered. Remediation evidence lacks full corrected financial outputs
and token usage.

Local PostgreSQL-dependent tests remain environmentally blocked.
Latest corrections require GitHub CI and post-merge verification.

Independent validation: NOT_PERFORMED.
UAAS integration remains deferred.
Full standalone live PostgreSQL underwriting remains LLM-02.


## Final GitHub acceptance - 2026-12-01

Status: ACCEPTED ON MAIN.

- Final implementation and evidence commit: `b615bc0`.
- CI runs #22 and #23: all 18 checks passed.
- PostgreSQL regression: 583 passed, 1 skipped, 1 warning.
- Pull request #2 merged at `0a9ff6b`.
- Post-merge CI #24 passed.
- Original v0.9.0 baseline tag preserved.
- Earlier pending acceptance statements are historical.
- Full standalone live underwriting subsequently passed LLM-02.

Independent validation: NOT_PERFORMED.
UAAS remains deferred by design.

See [LLM-02 acceptance](../llm-02/ACCEPTANCE_RESULTS.md).

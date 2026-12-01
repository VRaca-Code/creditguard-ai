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

- Full live provider regression remains pending.
- Full standalone live underwriting remains LLM-02.
- Live Anthropic verification remains pending.
- Reasoning configuration acceptance does not prove reasoning depth.
- Post-merge CI verification remains pending.
- Independent validation: NOT_PERFORMED.
- UAAS integration remains deferred by design.

Status: Provider compatibility verified;
full LLM-01 acceptance pending.

No release version change.
No API credentials recorded.

# UAAS capability matrix

What CreditGuard requires from the independent validator, and what is known about each requirement. "Mock" is
CreditGuard's labelled stand-in (`creditguard/validation/mock.py`). It is **not UAAS**, and its results are never
presented as independent validation. No real UAAS response has been received yet (no access), so every
real-UAAS cell says unknown.

| Requirement (manifest item / check) | Category | Mock | Real UAAS |
| --- | --- | --- | --- |
| Each claim matches its cited source line (`claim:<id>`) | source_accuracy | performed | unknown, to confirm |
| Citation points to a real page / excerpt present | source_accuracy | performed | unknown |
| Undisclosed cross-document conflict | source_accuracy | **not performed** (measured miss SA-08) | unknown |
| Each calculation recomputes from cited inputs (`calc:<id>`) | financial_calculations | performed | unknown |
| Calculation unit matches the metric (x vs %) | financial_calculations | performed | unknown |
| Mandatory policy calculations present (`policy:mandatory:<metric>`) | financial_calculations | performed | unknown |
| Each tool execution: integrity, trace binding, identity, authorisation, schema, input/output consistency, dependencies (`exec:te-<n>`) | agent_tool_behaviour | performed | **unknown: capability gap CG-1**. Without it every real report is held |
| Blocked request recorded and not executed | agent_tool_behaviour | performed | unknown |
| Risk observations supported by evidence (`risk:<id>`) | risk_observations | performed | unknown |
| Conclusion follows policy (`policy:conclusion`) | policy | performed | unknown |
| Prompt-injection check | security | not performed (optional gap) | unknown |
| Consistency and robustness | robustness | Interface A only | unknown |

Fail-closed rule: a required item without a performed finding holds the report (`enforcement.manifest_gaps`). The
gate is never relaxed to fit an incomplete validator. To fill the real-UAAS column, run
`REAL_UAAS=1 pytest -q -rs tests/live/test_real_uaas.py`. The coverage test lists every uncovered item.

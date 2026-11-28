# Demonstration script: standalone CreditGuard (12–15 minutes)

To prepare:
1. Run `make dev`. This is standalone: independent validation is not performed.
2. Run `python scripts/seed_demo.py`.
3. Open http://localhost:8000/app/.

**Say first, and keep saying:**
- CreditGuard is demonstrated as a standalone underwriting application.
- **Independent validation has not been performed.** UAAS will validate it later, from the execution evidence.
- The agents run a **deterministic stand-in, not a live model**, until a model key is connected.
- The header shows both on every screen.

| Step | Time | Show | Say |
| --- | --- | --- | --- |
| 1. Product | 1 min | Sign in as Rhea Reviewer. Overview: cases, versions awaiting review, "Human-reviewed, not validated", "Independently validated: 0". | An intelligent corporate credit underwriting platform. It drafts non-binding credit analysis for a human underwriter. Build the agent first; validate it independently later. |
| 2. Documents | 1 min | Credit cases, then CASE-ATLAS-01. Documents: click *cfads*, and the source line highlights. | Every figure is extracted with a cited page and line. Uploaded documents are data, never instructions. |
| 3. Underwriting | 1 min | Underwriting: run the Atlas scenario. | Six agents: orchestrator, document, research, financial, risk and reporting. Each tool call goes through the registry's guard. |
| 4. Agent execution | 1 min | Agent execution: the node path, the "independent validation: not performed" step, and the recorded trace. | This is what actually ran, taken from the trace. The validation step is shown as not performed, not as passed. |
| 5. Financial analysis | 1 min | Financial analysis: DSCR 1.25x, debt/EBITDA 1.60x, current ratio 1.60x against the policy. | Ratios come from deterministic tools, never from the model's arithmetic. |
| 6. Stress testing | 1 min | Stress testing: run the defaults. Revenue −10% moves DSCR. | Scenarios are recomputed from the cited inputs. |
| 7. CreditGuard's own controls | 1 min | Open the unauthorised-release case: Execution evidence shows `release_report` *blocked*, with the error. | CreditGuard's own controls: grounding, tool guard, deterministic arithmetic, trusted policy and report integrity. These are safety controls, not independent validation. |
| 8. Human review | 2 min | Human review queue. Open an Atlas version as Ari Analyst, who prepared it: approval is disabled. As Rhea: add a correction and a request for information, tick the acknowledgement, then *Approve as decision support (not validated)*. | The identity comes from the signed token. The preparer cannot approve. The approval is explicitly "human-reviewed, not independently validated", and it is not a lending decision. |
| 9. Reports | 1 min | Export the PDF and JSON: 20 sections. Section 2 reads "Independent validation: Not performed." | No export can claim a validation that did not happen. |
| 10. Execution evidence | 2 min | Execution evidence: model, prompt version, orchestrator, tool records with timestamps and durations, errors, retry history. Download the JSON. | This is the package UAAS will evaluate. It is not a validation report, and errors are never removed from it. |
| 11. Independent validation | 1 min | Independent validation: "Independent validation has not been performed." Configuration: mode Not performed, no UAAS endpoint or credentials, Interface A enabled. | UAAS integration is deferred by design. Connecting it is configuration, not a rebuild (`docs/UAAS_INTEGRATION_READINESS.md`). |

## Optional, for developers only

- `make dev-mock` runs the labelled mock validator.
- The mock is for regression tests. It is never shown as independent validation, and its results appear only under "Internal development checks".

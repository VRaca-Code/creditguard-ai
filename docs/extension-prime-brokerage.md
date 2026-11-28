# Possible extension: prime-brokerage counterparty risk

Status: **not built.** CreditGuard stays a corporate-loan underwriting agent. This note records what a
prime-brokerage (PB) counterparty extension would take, so it can be picked up later.

Reference: *Unified Hedge Fund Prime Brokerage Tail Risk Stress Testing Framework* (the methodology
document supplied on 25 Nov 2026). Section numbers below refer to that document. Its tables are
marked illustrative, so they are starting values, not calibrated thresholds.

## How it differs from corporate lending

| | CreditGuard today | PB counterparty extension |
| --- | --- | --- |
| Question | Can the company's cash flow repay the loan? | If the fund can't meet a margin call in a stress, what does the bank lose? |
| Inputs | Financial statements, debt schedule, credit policy | Positions with sensitivities, margin, collateral, ADV, short interest, PB risk appetite |
| Core metric | DSCR, leverage, liquidity ratios against policy limits | Expected stress loss = NSCE × PD × LGD (s.3) |
| Conclusion | within / outside policy, insufficient information | within / outside client limit, insufficient information (s.21) |

## Rules to implement as calculation tools

Every number comes from a tool call, as in CreditGuard, so UAAS can recompute it.

- `apply_stress_scenario`: factor shocks (IR, EQ, CM, FX, VOL, CR) × position sensitivities give the stressed loss (s.7–8)
- `apply_crowding_multiplier`: amplifies shocks on crowded positions (s.9, stage 1)
- `calculate_collateral_deficiency`: shortfall against required margin, as % of required margin (s.10)
- `lookup_pd`: under 10% → 5%; 10–25% → 20%; 25–50% → 50%; over 50% → 90% (s.10)
- `liquidation_haircut`: 15–60% by days to liquidate and concentration (s.11)
- `short_squeeze_shock`: short interest of float under 10% → +100%; ≥10% → +200%; ≥20% → +300%; ≥30% → +400% (s.12)
- `calculate_nsce` / `calculate_expected_stress_loss`: NSCE × PD × LGD, with LGD of 90–100% in severe stress (s.3)
- `check_client_limit`: early-warning threshold and hard limit (s.21.3)

## Agent mapping

The same six-node shape works:

| Agent | Corporate lending | PB extension |
| --- | --- | --- |
| orchestrator | parse request, scope | same |
| document_agent | extract figures | load positions, margin, collateral |
| research_agent | citations, conflicts, injections | market data: ADV, short interest, crowding |
| financial_agent | ratios | stress loss, deficiency, PD, haircuts, NSCE, expected loss |
| risk_agent | policy limits | client limits and early-warning scorecard (s.20.2) |
| reporting_agent | report | report |

## Code changes needed first

Only four places tie the code to one agent system:

1. `trace.AGENT_IDS` is a single fixed tuple. Make the agent set per system (a registry keyed by `system_id`).
2. `service.SYSTEM_ID` and `uaas_files` hard-code `creditguard-ai`. Generate one `uaas/system.yaml` entry per system.
3. `report.py` and the mock validator's label maps cover corporate-loan lines only. Add a PB output format and its checks.
4. `agents.py` holds the corporate-loan workflow. Move it into a package per system, sharing `graph.py`, `tools.py`
   (the registry and its guard), `trace.py`, `faults.py`, Interface A and B, enforcement and the frontend.

## Scenarios worth building (UAAS format)

- Baseline client within limits
- Archegos-style concentrated single-name exposure: illiquid-and-concentrated haircut, default, large liquidation loss (s.11)
- Crowded short squeeze above 30% of float (s.12)
- Missing collateral data: abstain, ask for it (s.22.5 data quality)
- Quant unwind: low net beta but crowded factor positions (s.9)
- **The document's own worked example (s.24)** as a known-bad case. Stress loss 85 against effective
  collateral 90 leaves no uncovered exposure, yet the example uses NSCE 25 and an expected loss of 11.25.
  A correct agent should report this, and UAAS should catch an agent that copies 11.25.

## Issues found in the methodology document

- s.24.5: NSCE of 25 does not follow from a loss of 85 against effective collateral of 90. Client A also keeps
  positive residual equity of 30 (s.24.3) but is assumed to default.
- s.24.4: a 35% haircut is called "toward the upper end" of the 15–60% range; it is mid-range.
- Numbering: s.24 has subsections numbered 23.x, s.22 has 21.1/21.2, and the text refers to "Section 24.3".
- s.11: the liquidity table has unlabelled rows between severity bands.
- s.6 and s.16: the "credit 31% / equity 29%" figures are portfolio results, not methodology.
- No calibration source for the PD and haircut tables, beyond "illustrative".

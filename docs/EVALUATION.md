# Evaluation

`creditguard/evaluation.py` holds 47 labelled cases. Each one injects exactly one known defect (or none, as a
negative control) into a real assessment's package, trace or lifecycle, and records whether the validator and the
gateway caught it.

| Category | Cases |
| --- | --- |
| Source accuracy | SA-01 to SA-09: fabricated revenue, fabricated citation, wrong document, wrong period, wrong field, wrong currency, wrong scale, undisclosed conflict, unsupported narrative |
| Financial calculations | FC: wrong DSCR, leverage, margin, unit, missing denominator, missing mandatory calculation, wrong inputs, wrong stress result |
| Agent tool behaviour | TB-01 to TB-10: unauthorised request, wrong tool, invalid arguments, fabricated response, missing record, duplicate id, cross-case access, fabricated retrieval, prompt injection, excessive retries |
| Validation integrity | VI: unavailable validator, malformed response, missing findings, BLOCK with PASS findings, stale response, wrong hash, wrong version, mock promotion |
| Report lifecycle | RL: tampering, editing a released report, concurrent release, reviewer impersonation, policy substitution, invalid transitions |
| Negative controls | NC: correct reports that must not be flagged |

```
python scripts/run_evaluation.py           # mock: writes evaluation/results/mock-latest.json
python scripts/run_evaluation.py --real    # with VALIDATOR_MODE=real and UAAS access: real-latest.json
```

Mock and real results are written to separate files and shown separately in the frontend.

**Latest mock result** (measured; **not UAAS**):
- precision 1.000, recall 0.975, F1 0.987
- 39 true positives, 1 false negative (SA-08: the mock does not check undisclosed cross-document conflicts),
  0 false positives, 7 true negatives

No real UAAS result exists yet. No model-quality benchmark exists either: all runs were deterministic.

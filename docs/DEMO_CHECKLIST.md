# Demonstration checklist (standalone)

**Before the demo**
- [ ] `make test` passes. Skips are listed with their BLOCKED reasons.
- [ ] `make acceptance` passes: A–H, with A, E and F's LangGraph parts BLOCKED unless LangGraph is installed.
- [ ] `make dev` is running and `/ready` returns `"ready": true`.
- [ ] `VALIDATOR_MODE` is not set, or is `not_performed`.
- [ ] `python scripts/seed_demo.py` completed: seven scenarios, the refusal case, the tool-guard fault and one standalone approval.

**Check the screens**
- [ ] The header reads "Independent validation: not performed" and "Deterministic stand-in, no live model". Read both aloud.
- [ ] Two browser sessions are ready: Rhea Reviewer (approves) and Ari Analyst (prepared, cannot approve).
- [ ] The PDF export opens, and section 2 reads "Independent validation: Not performed."
- [ ] The execution evidence JSON downloads.

**Before you speak**
- [ ] Nothing claims production readiness, independent validation, or a live model that was not used.

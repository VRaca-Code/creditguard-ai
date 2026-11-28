# Contributing to CreditGuard AI

This is a private, proprietary repository. Contributions come from the core team and from coding agents that
work under the same rules (see `AGENTS.md`).

## Workflow

1. Pick an item from `docs/GITHUB_DEVELOPMENT_BACKLOG.md`, or open an issue with the *Development task*
   template.
2. Branch from `main`: `feat/<backlog-id>-short-name`, `fix/<backlog-id>-...` or `docs/...`.
3. Keep each change small and focused. Do not redesign the architecture in a feature branch.
4. Open a pull request with the template. Fill in every section, including what was **not** verified.
5. CI must pass. A reviewer other than the author approves before merging.
6. Update `CHANGELOG.md` under an *Unreleased* heading. Update the backlog item's status.

## Local setup

See `docs/INSTALLATION.md`. In short:

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt               # add requirements-langgraph.txt for the LangGraph stack
make test
```

## Standards

- **Tests:**
  - Every behaviour change has a test.
  - Do not weaken an assertion to make a test pass.
  - Do not hide a skip. Skips state their reason (`pytest -rs`), and `CREDITGUARD_REQUIRE_*` turns them into
    failures in CI.
- **Verification claims:** only claim what ran. If a framework, service or key was unavailable, say so in the
  pull request and leave the backlog item open.
- **Financial calculations:**
  - They stay in deterministic Python (`creditguard/finance/`, Decimal).
  - Language models choose and explain; they never compute figures.
- **Validation:**
  - `VALIDATOR_MODE=not_performed` stays the default.
  - Do not add mock validation or anything that looks like independent validation.
- **Security:** see `SECURITY.md`. No secrets, no real financial documents, no binding lending decisions.
- **Style:**
  - Python 3.11+, type hints, and the existing module layout.
  - `ruff check --select E9,F63,F7,F82` must be clean.
  - Frontend code is TypeScript strict.
- **Commits:** imperative subject line (at most 72 characters), and a body explaining why. Reference the
  backlog ID.

## Releases

Tag `vX.Y.Z` on `main` after updating `CHANGELOG.md`. Version 1.0 is reserved for the first release in which
the integrated stack and a live LLM underwriting run have executed (backlog milestone M1).

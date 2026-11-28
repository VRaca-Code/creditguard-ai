# Uploading to GitHub and continuing development

These steps start from `creditguard-ai-github-ready.zip`, or from the repository folder with its git history.
The repository is proprietary: create it **private** and do not add a licence.

## 1. Create the private repository

On github.com, choose *New repository*:
- **Name:** `creditguard-ai`
- **Owner:** your account or organisation
- **Visibility:** Private
- **Initialise:** leave unticked (no README, no .gitignore, no licence)

## 2. Push the code

**Option A: with full history.** Use this if you have the repository folder with its `.git` directory. It keeps
every commit and the `v0.9.0` tag.

```sh
cd creditguard-ai
git remote add origin git@github.com:<owner>/creditguard-ai.git
git push -u origin main
git push origin v0.9.0
```

**Option B: from the zip.** The zip is a `git archive` snapshot of the `v0.9.0` tag, so it has no history.

```sh
unzip creditguard-ai-github-ready.zip && cd creditguard-ai
git init -b main
git add -A
git status --short | grep -E '\.env$|\.pem$|\.sqlite3$' && echo "STOP: secret or database file staged"
git commit -m "CreditGuard AI v0.9.0 baseline"
git tag -a v0.9.0 -m "v0.9.0 pre-release baseline (not production ready)"
git remote add origin git@github.com:<owner>/creditguard-ai.git
git push -u origin main --tags
```

Before the first push, run a last secret check:

```sh
git grep -IEn 'sk-[A-Za-z0-9_-]{20,}|BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}' || echo "no secrets found"
```

The only expected matches are the fake keys in `tests/unit/test_observability.py` and
`tests/unit/test_llm_configuration.py`, if the pattern is widened.

## 3. Repository settings

| Setting | Value |
| --- | --- |
| *Settings → General* | disable Wikis if unused; enable "Automatically delete head branches" |
| *Settings → Branches* → rule for `main` | require a pull request, at least 1 approval, and status checks to pass (add the CI jobs after their first run); no force pushes |
| *Settings → Code security* | enable secret scanning and push protection; enable Dependabot alerts; enable private vulnerability reporting |
| *Settings → Actions → General* | allow GitHub Actions; workflow permissions: read repository contents |
| *Settings → Secrets and variables → Actions*, **secrets** | `OPENAI_API_KEY`; optionally `ANTHROPIC_API_KEY` and `LANGSMITH_API_KEY`. Never commit these |
| *Settings → Secrets and variables → Actions*, **variables** (optional) | `LLM_PROVIDER` (default `langchain_openai`), `LLM_MODEL` (default `gpt-6.2-sol`), `LIVE_LLM_PROVIDERS`, `LIVE_OPENAI_MODEL`, `LIVE_ANTHROPIC_MODEL` |
| *Issues → Labels* | create `bug`, `task`, `P0`, `P1`, `P2`, `environmental`, `defect` |

## 4. Make CI green (milestone M0)

The `locked` CI job **fails on the first push by design**, because the hashed lockfiles do not exist yet.

1. Open *Actions → ci*. The `lockfiles` job runs anyway and uploads an artifact named `lockfiles`.
2. Download that artifact, or run `sh scripts/lock.sh` on a machine with registry access.
3. Commit the four files on a branch and open a pull request:
   ```sh
   git checkout -b chore/ENV-01-lockfiles
   git add requirements.lock requirements-langgraph.lock web/package-lock.json frontend/package-lock.json
   git commit -m "ENV-01: add hash-pinned lockfiles"
   git push -u origin chore/ENV-01-lockfiles
   ```
4. Every job now runs. Defects in framework code that has never executed may appear here (backlog ENV-02).
   Record each one as a backlog item and fix it in its own pull request.

## 5. Track the backlog as issues

Create one issue per item in `docs/GITHUB_DEVELOPMENT_BACKLOG.md` using the *Development task* template. With the
GitHub CLI:

```sh
gh issue create --title "[task] ENV-01 Generate and commit hashed lockfiles" --label task,P0,environmental \
  --body "See docs/GITHUB_DEVELOPMENT_BACKLOG.md#env-01-generate-and-commit-hashed-lockfiles"
```

A GitHub Project board with columns *Backlog → In progress → Review → Done* and milestones M0, M1 and M2
mirrors the backlog.

## 6. Continue development

- **Work on one backlog item per branch and per pull request.** Follow `CONTRIBUTING.md`, and give coding agents
  `AGENTS.md`.
- **Suggested order:**
  1. ENV-01, ENV-02
  2. DB-01, VEC-01, API-01, LG-01, LG-02
  3. WEB-01, DOCK-01
  4. LLM-01, LLM-02
- **The first live run** (LLM-01, LLM-02):
  1. Add `OPENAI_API_KEY` as a repository secret.
  2. Run *Actions → live → Run workflow*.
  3. Review the uploaded evidence artifact before committing any of it.
- **Tag v1.0.0** only after milestone M1 is complete: the integrated stack has executed and one live LLM
  underwriting run is recorded. Until then use `0.9.x` and `0.10.x`.
- **UAAS** stays deferred. Keep `VALIDATOR_MODE=not_performed` and do not add mock validation.

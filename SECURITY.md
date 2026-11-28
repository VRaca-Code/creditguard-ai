# Security policy

CreditGuard AI is proprietary and kept in a private repository. It is **not production ready** and must not
process real customer data until the items in `docs/PRODUCTION_READINESS.md` are closed.

## Reporting a vulnerability

Do not open a public issue, and do not post details in pull requests. Report privately to the repository owner,
either by direct message or with GitHub's *Security → Report a vulnerability* (private advisory) if it is
enabled. Include the affected file or route, how to reproduce it, and the impact.

## Rules for this repository

- **Credentials:** never commit them. Keys and passwords come only from environment variables or a secret store.
  `.env` and `*.pem` are git-ignored, and `.env.example` holds placeholders only. Keep the three credential
  families separate:
  - LLM provider keys
  - CreditGuard application and identity credentials
  - UAAS credentials
- **Documents and data:** use only synthetic documents, marked `DEMO DATA` or `SYNTHETIC`. Never commit real
  financial statements or personal data.
- **Untrusted inputs:**
  - Uploaded documents are untrusted data. Instructions found in them are never executed.
  - Fault injection is refused in production.
- **Decisions and validation:**
  - No autonomous binding lending decisions. Reports are decision support for a human reviewer.
  - Do not represent deterministic or scripted output as live LLM execution.
  - Do not represent mock validation as independent UAAS validation.
- **If a secret is committed:** rotate it first, then remove it from history (`git filter-repo`), and record
  the incident.

## Where the controls are documented

- `docs/SECURITY.md`: the implemented controls
- `docs/THREAT_MODEL.md`: the threat model
- `docs/SECURITY_AND_CLEANUP_REPORT.md`: the v0.9.0 scan and review

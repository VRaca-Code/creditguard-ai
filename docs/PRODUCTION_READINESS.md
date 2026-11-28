# Production readiness

**Not production ready** (v0.9.0). Open engineering items: `docs/GITHUB_DEVELOPMENT_BACKLOG.md`. Engineering completion is separate from legal, regulatory, security and institutional
approval.

## Engineering controls

| Control | Status |
| --- | --- |
| Authentication (OIDC), RBAC, organisation isolation, separation of duties | implemented and tested |
| Independent validation enforcement, mandatory coverage, release re-check | implemented and tested (mock); real UAAS DEFERRED BY DESIGN |
| Standalone operation (validation not performed), standalone review lifecycle, execution evidence export | implemented and tested |
| Report integrity, immutable released reports, versioning, audit trail | implemented and tested |
| Concurrency | tested on SQLite and on a real PostgreSQL 16 server (multi-process) |
| Durable, multi-node persistence (PostgreSQL) | implemented and tested on PostgreSQL 16; SQLAlchemy, Alembic and pgvector not executed (DB-01, VEC-01) |
| Durable workflow stages and recovery | implemented and tested; LangGraph checkpoints not executed (LG-02) |
| Live LLM execution | configured (OpenAI primary, Anthropic alternative); not executed (LLM-01, LLM-02) |
| Secure document storage outside the database, encryption at rest | not implemented (use encrypted volumes) |
| Monitoring, metrics, structured logs, correlation | implemented |
| Backup, restore, rollback, incident documentation | documented |
| Data retention controls | not implemented |
| Versioned financial methodology | implemented (formula versions) |
| Human oversight; no autonomous lending decision | enforced (release needs an authenticated reviewer; output is non-binding) |
| Dependency scanning | defined in CI, not yet run |

## External approvals required before real customer data

- Independent security review and penetration test.
- Financial model validation (model risk management) of the methodology, thresholds and stress assumptions.
- **Regulatory assessment**, including:
  - GDPR (lawful basis, DPIA, processor agreements for the LLM and UAAS)
  - the EU AI Act: creditworthiness assessment of *natural persons* is high-risk; this system is limited to
    corporate underwriting and refuses personal credit requests, and that scope must be confirmed
  - DORA (ICT risk, third-party providers including the LLM vendor and UAAS hosting)
  - operational resilience and the institution's information security standards
- Institutional approval of the use case and of human-oversight procedures.

No compliance or certification is claimed. Protected characteristics and their proxies are not used. Corporate
underwriting is kept separate from natural-person creditworthiness.

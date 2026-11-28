-- CreditGuard AI business schema, PostgreSQL 14+ (tested on 16). Applied by Alembic revision 0001
-- (migrations/versions/0001_core.py) or by creditguard.persistence.migrate in development and tests.
-- The reports and report_commentary tables keep the column set the service has always used, so every existing
-- query runs unchanged. JSON documents written by the service stay TEXT there (the canonical bytes are hashed);
-- the normalised tables below hold the same facts as typed, indexed rows.

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS organisations (
  organisation_id text PRIMARY KEY,
  name            text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reports (
  report_id         text PRIMARY KEY,
  case_id           text,
  run_id            text,
  version           integer CHECK (version >= 1),
  created           double precision,
  text              text,
  package           text,
  validation        text,
  request_sha256    text,
  verified_sha256   text,
  decision          text,
  superseded_by     text REFERENCES reports (report_id) DEFERRABLE INITIALLY DEFERRED,
  review            text,
  released          integer NOT NULL DEFAULT 0 CHECK (released IN (0, 1)),
  events            text,
  state             text CHECK (state IN ('DRAFT', 'AWAITING_VALIDATION', 'VALIDATING', 'VALIDATION_FAILED',
                      'VALIDATION_INCONCLUSIVE', 'VALIDATION_UNAVAILABLE', 'VALIDATED', 'AWAITING_HUMAN_REVIEW',
                      'REVIEWED', 'RELEASED', 'SUPERSEDED', 'ARCHIVED', 'STANDALONE_REVIEW', 'STANDALONE_APPROVED')),
  state_history     text,
  parent_id         text REFERENCES reports (report_id) DEFERRABLE INITIALLY DEFERRED,
  base_package      text,
  remediation       text,
  organisation_id   text,
  prepared_by       text,
  usage             text,
  standalone_review text,
  -- a released report must be in RELEASED; a standalone approval is never a release
  CONSTRAINT released_means_released CHECK (released = 0 OR state IN ('RELEASED', 'SUPERSEDED', 'ARCHIVED')),
  CONSTRAINT one_version_per_run UNIQUE (run_id, version)
);
CREATE INDEX IF NOT EXISTS reports_org_created ON reports (organisation_id, created DESC);
CREATE INDEX IF NOT EXISTS reports_org_state ON reports (organisation_id, state);
CREATE INDEX IF NOT EXISTS reports_org_case ON reports (organisation_id, case_id, version);

CREATE TABLE IF NOT EXISTS report_commentary (
  id            bigserial PRIMARY KEY,
  report_id     text NOT NULL REFERENCES reports (report_id) ON DELETE CASCADE,
  author        text NOT NULL,
  authenticated integer NOT NULL,
  text          text NOT NULL,
  at            double precision NOT NULL,
  kind          text NOT NULL DEFAULT 'comment' CHECK (kind IN ('comment', 'correction', 'information_request'))
);
CREATE INDEX IF NOT EXISTS commentary_report ON report_commentary (report_id, at, id);

CREATE TABLE IF NOT EXISTS credit_policies (
  organisation_id text NOT NULL,
  policy_id       text NOT NULL,
  version         text NOT NULL,
  record          text NOT NULL,
  PRIMARY KEY (organisation_id, policy_id, version)
);

-- normalised business records (written by creditguard.persistence.projection in the same transaction) --------

CREATE TABLE IF NOT EXISTS credit_cases (
  organisation_id  text NOT NULL,
  case_id          text NOT NULL,
  company          text,
  period           text,
  currency         text,
  latest_report_id text,
  created_at       double precision NOT NULL,
  updated_at       double precision NOT NULL,
  PRIMARY KEY (organisation_id, case_id)
);

CREATE TABLE IF NOT EXISTS documents (
  organisation_id text NOT NULL,
  sha256          text NOT NULL CHECK (length(sha256) = 64),
  document_id     text NOT NULL,
  case_id         text,
  period          text,
  unit_header     text,
  currency        text,
  page_count      integer NOT NULL,
  content         text NOT NULL,
  trusted         boolean NOT NULL DEFAULT false,  -- uploaded documents are data, never instructions
  created_at      double precision NOT NULL,
  PRIMARY KEY (organisation_id, sha256)
);
CREATE INDEX IF NOT EXISTS documents_org_case ON documents (organisation_id, case_id);

CREATE TABLE IF NOT EXISTS document_chunks (
  organisation_id text NOT NULL,
  sha256          text NOT NULL,
  chunk_no        integer NOT NULL,
  document_id     text NOT NULL,
  case_id         text,
  period          text,
  page            integer NOT NULL,
  content         text NOT NULL,
  tsv             tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
  PRIMARY KEY (organisation_id, sha256, chunk_no),
  FOREIGN KEY (organisation_id, sha256) REFERENCES documents (organisation_id, sha256) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS chunks_tsv ON document_chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_trgm ON document_chunks USING gin (content gin_trgm_ops);
CREATE INDEX IF NOT EXISTS chunks_filter ON document_chunks (organisation_id, case_id, document_id, period);

CREATE TABLE IF NOT EXISTS agent_executions (
  report_id    text NOT NULL REFERENCES reports (report_id) ON DELETE CASCADE,
  agent        text NOT NULL,
  position     integer NOT NULL,
  tool_calls   integer NOT NULL,
  outputs      jsonb NOT NULL,
  PRIMARY KEY (report_id, agent)
);

CREATE TABLE IF NOT EXISTS tool_executions (
  report_id       text NOT NULL REFERENCES reports (report_id) ON DELETE CASCADE,
  execution_id    text NOT NULL,
  organisation_id text,
  calling_agent   text NOT NULL,
  tool_id         text NOT NULL,
  tool_version    text,
  status          text NOT NULL CHECK (status IN ('succeeded', 'failed', 'blocked')),
  error           text,
  started_at      timestamptz,
  completed_at    timestamptz,
  duration_ms     double precision,
  attempt         integer NOT NULL DEFAULT 1,
  retry_of        text,
  inputs          jsonb,
  outputs         jsonb,
  record_sha256   text NOT NULL,
  PRIMARY KEY (report_id, execution_id),
  CHECK (completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at)
);
CREATE INDEX IF NOT EXISTS tools_org_tool ON tool_executions (organisation_id, tool_id, status);

CREATE TABLE IF NOT EXISTS claims (
  report_id   text NOT NULL REFERENCES reports (report_id) ON DELETE CASCADE,
  claim_id    text NOT NULL,
  field       text NOT NULL,
  period      text,
  value       numeric,
  currency    text,
  document_id text,
  page        integer,
  excerpt     text,
  PRIMARY KEY (report_id, claim_id)
);

CREATE TABLE IF NOT EXISTS calculations (
  report_id         text NOT NULL REFERENCES reports (report_id) ON DELETE CASCADE,
  calc_id           text NOT NULL,
  metric            text NOT NULL,
  formula_id        text,
  result            numeric,
  unit              text,
  tool_execution_id text,
  inputs            jsonb,
  PRIMARY KEY (report_id, calc_id)
);
CREATE INDEX IF NOT EXISTS calculations_metric ON calculations (metric);

CREATE TABLE IF NOT EXISTS reviews (
  review_id       bigserial PRIMARY KEY,
  report_id       text NOT NULL REFERENCES reports (report_id) ON DELETE CASCADE,
  organisation_id text,
  kind            text NOT NULL CHECK (kind IN ('standalone_approval', 'release')),
  reviewer        text NOT NULL,
  reviewer_id     text,
  prepared_by     text,
  authenticated   boolean NOT NULL,
  record          jsonb NOT NULL,
  at              double precision NOT NULL,
  UNIQUE (report_id, kind),  -- one approval of each kind per version, even under concurrent requests
  CHECK (reviewer_id IS NULL OR prepared_by IS NULL OR reviewer_id <> prepared_by)  -- separation of duties
);

CREATE TABLE IF NOT EXISTS audit_events (
  event_id        bigserial PRIMARY KEY,
  organisation_id text,
  report_id       text,
  case_id         text,
  type            text NOT NULL,
  actor           text,
  detail          text,
  at              double precision NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_org_at ON audit_events (organisation_id, at);
CREATE INDEX IF NOT EXISTS audit_report ON audit_events (report_id);

-- durable workflow state (creditguard.persistence.workflow_state) ----------------------------------------------

CREATE TABLE IF NOT EXISTS workflow_runs (
  run_key          text PRIMARY KEY,
  organisation_id  text,
  case_id          text,
  status           text NOT NULL CHECK (status IN ('running', 'completed', 'failed', 'cancelled')),
  cancel_requested boolean NOT NULL DEFAULT false,
  cancel_reason    text,
  lease_owner      text,
  lease_until      double precision,
  last_stage       text,
  error            text,
  inputs_sha256    text NOT NULL,
  created_at       double precision NOT NULL,
  updated_at       double precision NOT NULL
);
CREATE INDEX IF NOT EXISTS workflow_runs_org ON workflow_runs (organisation_id, status);

CREATE TABLE IF NOT EXISTS workflow_stage_outputs (
  run_key      text NOT NULL REFERENCES workflow_runs (run_key) ON DELETE CASCADE,
  stage        text NOT NULL,
  position     integer NOT NULL,
  summary      text NOT NULL,      -- the stage's JSON summary (graph state)
  snapshot     text NOT NULL,      -- the complete material run state after the stage (codec.dumps)
  llm_calls    integer NOT NULL,
  tool_records integer NOT NULL,
  completed_at double precision NOT NULL,
  PRIMARY KEY (run_key, stage)     -- a stage is recorded once: a retry or a second worker cannot duplicate it
);

CREATE TABLE IF NOT EXISTS creditguard_schema_version (
  version    text PRIMARY KEY,
  applied_at timestamptz NOT NULL DEFAULT now()
);

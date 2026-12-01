"""Underwriting service: run, validate (stage 7), enforce (stage 8), review, release.

Every report version is a row with its Interface B package, the raw validator response, the payload hash, the
enforcement decision and an explicit lifecycle state (spec 6.5):

    DRAFT -> AWAITING_VALIDATION -> VALIDATING -> VALIDATED -> AWAITING_HUMAN_REVIEW -> REVIEWED -> RELEASED
                                              \\-> VALIDATION_FAILED | VALIDATION_INCONCLUSIVE | VALIDATION_UNAVAILABLE
    any open state -> SUPERSEDED (a newer version exists);  RELEASED | SUPERSEDED -> ARCHIVED

Standalone operation (independent validation NOT_PERFORMED, the default until UAAS is connected) has its own,
separate track that never reaches VALIDATED, REVIEWED or RELEASED:

    DRAFT -> STANDALONE_REVIEW -> STANDALONE_APPROVED   (human-reviewed decision support, not independently validated)
             STANDALONE_REVIEW -> VALIDATING            (later, once a validator is configured)

Transitions are compare-and-swap updates inside database transactions, so concurrent edits and releases cannot
produce a report that is both released and changed. Released and superseded versions are never modified: an edit
always creates a new DRAFT version, which must be reconciled (spec 6.1) and validated before it can be released.
"""
from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager

from .config import Settings
from .documents import DocumentStore
from .enforcement import Decision, decide
from .faults import FaultInjector
from .tools import RunContext, ToolBlocked, _utc_now
from .trace import TraceRecorder
from .db import open_database
from .validation.adapter import ValidationAdapter
from .validation.package import DECISION_LANGUAGE, build_package, payload_sha256, reconcile_text, with_manifest
from .workflow import REGISTRY, run_case

SYSTEM_ID = "creditguard-ai"
SCHEMA = """
CREATE TABLE IF NOT EXISTS report_commentary (
  id INTEGER PRIMARY KEY AUTOINCREMENT, report_id TEXT NOT NULL, author TEXT NOT NULL,
  authenticated INTEGER NOT NULL, text TEXT NOT NULL, at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
  report_id TEXT PRIMARY KEY, case_id TEXT, run_id TEXT, version INTEGER, created REAL,
  text TEXT, package TEXT, validation TEXT, request_sha256 TEXT, verified_sha256 TEXT,
  decision TEXT, superseded_by TEXT, review TEXT, released INTEGER DEFAULT 0, events TEXT
);
"""
NEW_COLUMNS = {"state": "TEXT", "state_history": "TEXT", "parent_id": "TEXT", "base_package": "TEXT",
               "remediation": "TEXT",
               # Phase 4: organisation isolation and separation of duties (who prepared the assessment)
               "organisation_id": "TEXT", "prepared_by": "TEXT",
               # standalone completion: execution usage per version and the standalone human review record
               "usage": "TEXT", "standalone_review": "TEXT"}

STATES = ("DRAFT", "AWAITING_VALIDATION", "VALIDATING", "VALIDATION_FAILED", "VALIDATION_INCONCLUSIVE",
          "VALIDATION_UNAVAILABLE", "VALIDATED", "AWAITING_HUMAN_REVIEW", "REVIEWED", "RELEASED", "SUPERSEDED",
          "ARCHIVED", "STANDALONE_REVIEW", "STANDALONE_APPROVED")
TRANSITIONS = {
    "DRAFT": {"AWAITING_VALIDATION", "SUPERSEDED"},
    "AWAITING_VALIDATION": {"VALIDATING", "SUPERSEDED"},
    "VALIDATING": {"VALIDATED", "VALIDATION_FAILED", "VALIDATION_INCONCLUSIVE", "VALIDATION_UNAVAILABLE",
                   "STANDALONE_REVIEW"},
    "VALIDATED": {"AWAITING_HUMAN_REVIEW"},
    "VALIDATION_FAILED": {"SUPERSEDED"},
    "VALIDATION_INCONCLUSIVE": {"SUPERSEDED"},
    "VALIDATION_UNAVAILABLE": {"VALIDATING", "SUPERSEDED"},
    "AWAITING_HUMAN_REVIEW": {"REVIEWED", "SUPERSEDED", "VALIDATING"},  # VALIDATING: fresh validation needed
    "REVIEWED": {"RELEASED"},
    "RELEASED": {"ARCHIVED"},
    "SUPERSEDED": {"ARCHIVED"},
    "ARCHIVED": set(),
    # standalone track: a human approval here is never a release and never a verified designation
    "STANDALONE_REVIEW": {"STANDALONE_APPROVED", "SUPERSEDED", "VALIDATING"},
    "STANDALONE_APPROVED": {"SUPERSEDED", "ARCHIVED"},
}
EDITABLE = {"DRAFT", "VALIDATION_FAILED", "VALIDATION_INCONCLUSIVE", "VALIDATION_UNAVAILABLE",
            "AWAITING_HUMAN_REVIEW", "STANDALONE_REVIEW"}
OUTCOME_STATE = {"continue_to_review": "VALIDATED", "remediate": "VALIDATION_FAILED", "escalate": "VALIDATION_FAILED",
                 "investigate": "VALIDATION_INCONCLUSIVE", "hold": "VALIDATION_UNAVAILABLE",
                 "standalone_review": "STANDALONE_REVIEW"}
STANDALONE_DESIGNATION = "HUMAN_REVIEWED_NOT_INDEPENDENTLY_VALIDATED"
STANDALONE_LABEL = ("Human-reviewed decision support. Independent validation: Not performed. "
                    "This is not an independently validated report and not a lending decision.")
COMMENT_KINDS = ("comment", "correction", "information_request")


class ReviewError(Exception):
    pass


def not_validated(mode: str, why: str) -> tuple[dict, Decision]:
    """The record for a version that was not (or not yet) submitted to the validator. Never a validator result."""
    return ({"mode": mode, "available": False, "raw": None, "error": why},
            Decision(None, "UNAVAILABLE", "hold", False, reasons=[why], validator_mode=mode))


class UnderwritingService:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.adapter = ValidationAdapter(settings)
        # one connection per thread, WAL, serialised writers (Phase 2.2, 3.3)
        self.db = open_database(settings.db_path)
        self.db.ensure_schema(SCHEMA)  # SQLite: the DDL above; PostgreSQL: the applied migrations
        if self.db.dialect == "sqlite":
            from .persistence.projection import SQLITE_DDL

            self.db.executescript(SQLITE_DDL)
            with self.db.tx():
                self._migrate()

    def _migrate(self) -> None:
        """Add lifecycle columns to databases created before Phase 2, deriving states from the old flags."""
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(reports)")}
        for col, typ in NEW_COLUMNS.items():
            if col not in have:
                self.db.execute(f"ALTER TABLE reports ADD COLUMN {col} {typ}")
        if "kind" not in {r["name"] for r in self.db.execute("PRAGMA table_info(report_commentary)")}:
            self.db.execute("ALTER TABLE report_commentary ADD COLUMN kind TEXT DEFAULT 'comment'")
        for r in self.db.execute("SELECT report_id, released, superseded_by, decision FROM reports "
                                 "WHERE state IS NULL").fetchall():
            dec = json.loads(r["decision"] or "{}")
            state = ("RELEASED" if r["released"] else "SUPERSEDED" if r["superseded_by"] else
                     "AWAITING_HUMAN_REVIEW" if dec.get("action") == "continue_to_review" else
                     OUTCOME_STATE.get(dec.get("action"), "VALIDATION_UNAVAILABLE"))
            self.db.execute("UPDATE reports SET state=?, state_history=? WHERE report_id=?",
                            (state, json.dumps([{"state": state, "at": time.time(), "by": "migration"}]),
                             r["report_id"]))

    @contextmanager
    def _tx(self):
        with self.db.tx():
            yield

    def _state(self, rid: str) -> str | None:
        row = self.db.execute("SELECT state FROM reports WHERE report_id=?", (rid,)).fetchone()
        return row["state"] if row else None

    def _transition(self, rid: str, to: str, by: str, **cols) -> None:
        """Compare-and-swap: move ``rid`` to ``to`` only if its current state allows it. Call inside _tx()."""
        current = self._state(rid)
        if current is None:
            raise KeyError(rid)
        if to not in TRANSITIONS[current]:
            raise ReviewError(f"a report in state {current} cannot move to {to}")
        hist = json.loads(self.db.execute("SELECT state_history FROM reports WHERE report_id=?",
                                          (rid,)).fetchone()["state_history"] or "[]")
        hist.append({"state": to, "at": time.time(), "by": by})
        sets = ", ".join([f"{k} = ?" for k in cols] + ["state = ?", "state_history = ?"])
        cur = self.db.execute(f"UPDATE reports SET {sets} WHERE report_id = ? AND state = ?",
                              (*cols.values(), to, json.dumps(hist), rid, current))
        if cur.rowcount != 1:
            raise ReviewError("the report changed state concurrently; reload and try again")
        from .persistence.projection import audit, record_review

        meta = self.db.execute("SELECT organisation_id, case_id FROM reports WHERE report_id=?", (rid,)).fetchone()
        org = meta["organisation_id"] if meta else None
        audit(self.db, type="report.state", organisation_id=org, report_id=rid, case_id=meta["case_id"] if meta else None,
              actor=by, detail=f"{current} -> {to}")
        if to == "STANDALONE_APPROVED" and cols.get("standalone_review"):
            record_review(self.db, rid, "standalone_approval", json.loads(cols["standalone_review"]), organisation_id=org)
        elif to == "RELEASED" and cols.get("review"):
            record_review(self.db, rid, "release", json.loads(cols["review"]), organisation_id=org)

    # -- stages 1-8 -----------------------------------------------------------------
    def assess(self, task: str, documents: list[dict], *, demo_fault: dict | None = None,
               seed: int | None = None, organisation_id: str | None = None, prepared_by: str | None = None) -> dict:
        from .security.portfolio import enforce_portfolio_inputs

        enforce_portfolio_inputs(self.s, task, documents, seed=seed)
        if demo_fault is not None and not self.s.fault_injection_allowed:
            raise PermissionError("fault injection is disabled in this environment")
        run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
        history, prev_id, retries, usage = [], None, 0, []
        version, context = 1, None
        persistent = bool(isinstance(demo_fault, dict) and demo_fault.get("persistent"))
        while True:
            fault = FaultInjector.from_demo(demo_fault, seed) if (demo_fault and (version == 1 or persistent)) \
                else None
            remediator = None
            if context is not None:
                from .remediation import Remediator

                remediator = Remediator(context)
            started_at, t0 = _utc_now(), time.perf_counter()
            from .observability import correlate

            with correlate(run_id=run_id, report_version=version, organisation_id=organisation_id):
                result = run_case(self.s, task, documents, seed=seed, fault=fault, remediation=remediator)
            result.usage = {**result.usage, "started_at": started_at, "completed_at": _utc_now(),
                            "duration_ms": round((time.perf_counter() - t0) * 1000, 3), "attempt": version}
            if result.model is None:  # refusal: nothing to validate or release
                return {"run_id": run_id, "refused": True, "output": result.output, "versions": []}
            package = build_package(result, system_id=SYSTEM_ID, run_id=run_id, version=version)
            v0 = time.perf_counter()
            outcome = self.adapter.validate(package)
            result.usage["validation_call"] = {
                "mode": outcome.mode, "call_made": outcome.mode != "not_performed",
                "duration_ms": round((time.perf_counter() - v0) * 1000, 3),
                "error": None if outcome.mode == "not_performed" else outcome.error}
            decision = self.enforce(outcome, package, retries)
            rid = self.record_version(run_id, version, result.output, package, outcome, decision, result.events,
                                      prev_id=prev_id, organisation_id=organisation_id, prepared_by=prepared_by,
                                      usage=result.usage,
                                      remediation=None if remediator is None else {
                                          "context": remediator.ctx.model_dump(mode="json"),
                                          "corrections": remediator.corrections})
            history.append(rid)
            usage.append({"report_id": rid, **result.usage})
            if decision.action != "remediate":
                break
            from .remediation import build_context

            context = build_context(package, outcome.raw or {}, report_id=rid, retry_count=retries + 1,
                                    retry_limit=self.s.max_agent_retries)
            retries += 1
            version += 1
            prev_id = rid
        return {"run_id": run_id, "refused": False, "versions": history, "report": self.get(history[-1]),
                "usage": usage}

    def enforce(self, outcome, package: dict, retries_used: int) -> Decision:
        """The deterministic enforcement gateway for one validated version."""
        return decide(outcome, retries_used=retries_used, max_retries=self.s.max_agent_retries,
                      manifest=package["validation_manifest"])

    def record_version(self, run_id: str, version: int, text: str, package: dict, outcome, decision: Decision,
                       events: list, *, prev_id: str | None = None, report_id: str | None = None,
                       remediation: dict | None = None, organisation_id: str | None = None,
                       prepared_by: str | None = None, usage: dict | None = None) -> str:
        """Store one validated version and supersede the previous one, in one transaction.

        With ``report_id`` the call is idempotent: a LangGraph node that is re-executed after recovery finds the
        row it already wrote and does not insert a second version."""
        validation = {"mode": outcome.mode, "available": outcome.available, "raw": outcome.raw,
                      "error": outcome.error}
        with self._tx():
            if report_id and self._state(report_id) is not None:
                return report_id
            rid = self._insert(run_id, package["case_id"], version, text, package, package, validation,
                               outcome.request_sha256,
                               outcome.raw.get("payload_sha256") if isinstance(outcome.raw, dict) else None,
                               decision, events, parent_id=prev_id, report_id=report_id,
                               path=(["DRAFT", "STANDALONE_REVIEW"] if decision.action == "standalone_review" else
                                     ["DRAFT", "AWAITING_VALIDATION", "VALIDATING", OUTCOME_STATE[decision.action]]
                                     + (["AWAITING_HUMAN_REVIEW"] if decision.action == "continue_to_review"
                                        else [])))
            if usage is not None:
                self.db.execute("UPDATE reports SET usage=? WHERE report_id=?", (json.dumps(usage), rid))
            if remediation is not None:
                self.db.execute("UPDATE reports SET remediation=? WHERE report_id=?", (json.dumps(remediation), rid))
            self.db.execute("UPDATE reports SET organisation_id=?, prepared_by=? WHERE report_id=?",
                            (organisation_id or self.s.organisation_id, prepared_by, rid))
            from .persistence.projection import project_version

            from .persistence.embeddings import build_embedder

            project_version(self.db, rid, package, organisation_id=organisation_id or self.s.organisation_id,
                            prepared_by=prepared_by, usage=usage, embedder=build_embedder(self.s.embedding_provider))
            if prev_id and self._state(prev_id) != "SUPERSEDED":
                self._transition(prev_id, "SUPERSEDED", "agent retry", superseded_by=rid)
        return rid

    def _insert(self, run_id, case_id, version, text, package, base_package, validation, request_sha, verified_sha,
                decision: Decision, events, *, parent_id=None, path=("DRAFT",), report_id=None) -> str:
        rid = report_id or f"rpt_{uuid.uuid4().hex[:12]}"
        now = time.time()
        self.db.execute(
            "INSERT INTO reports (report_id, case_id, run_id, version, created, text, package, validation, "
            "request_sha256, verified_sha256, decision, events, state, state_history, parent_id, base_package) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, case_id, run_id, version, now, text, json.dumps(package), json.dumps(validation), request_sha,
             verified_sha, json.dumps(decision.to_dict()), json.dumps(events), path[-1],
             json.dumps([{"state": s, "at": now, "by": "creditguard"} for s in path]), parent_id,
             json.dumps(base_package)))
        return rid

    # -- reads ------------------------------------------------------------------------
    def get(self, rid: str, org: str | None = None) -> dict | None:
        """One report. With ``org`` a report of another organisation is reported as absent (no existence leak)."""
        with self.db.read():  # the report and its commentary from one snapshot
            d = self._get(rid)
        if d is not None and org is not None and d.get("organisation_id") != org:
            return None
        return d

    def _get(self, rid: str) -> dict | None:
        row = self.db.execute("SELECT * FROM reports WHERE report_id = ?", (rid,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        for k in ("package", "validation", "decision", "review", "events", "state_history", "base_package",
                  "remediation", "usage", "standalone_review"):
            d[k] = json.loads(d[k]) if d[k] else None
        d["verification_valid"] = self._verification_valid(d)
        d.pop("base_package", None)
        d["commentary"] = [dict(c) for c in self.db.execute(
            "SELECT author, authenticated, text, at, COALESCE(kind, 'comment') AS kind FROM report_commentary "
            "WHERE report_id=? ORDER BY at, id",
            (rid,)).fetchall()]
        for c in d["commentary"]:
            c["authenticated"] = bool(c["authenticated"])
            c["validated"] = False  # commentary is never independently validated
        return d

    def run_versions(self, run_id: str) -> list[dict]:
        with self.db.read():
            rows = self.db.execute("SELECT report_id FROM reports WHERE run_id = ? ORDER BY version",
                                   (run_id,)).fetchall()
            return [self._get(r["report_id"]) for r in rows]

    def list(self, limit: int = 100, org: str | None = None, offset: int = 0, state: str | None = None,
             case_id: str | None = None) -> list[dict]:
        where, args = [], []
        for col, val in (("organisation_id", org), ("state", state), ("case_id", case_id)):
            if val is not None:
                where.append(f"{col} = ?")  # column names are fixed above; values are bound parameters
                args.append(val)
        sql = "SELECT report_id FROM reports" + (" WHERE " + " AND ".join(where) if where else "") + \
              " ORDER BY created DESC LIMIT ? OFFSET ?"
        with self.db.read():
            rows = self.db.execute(sql, (*args, int(limit), int(offset))).fetchall()
            return [self._get(r["report_id"]) for r in rows]

    @staticmethod
    def _verification_valid(d: dict) -> bool:
        """A verification holds only for the exact text that was validated and bound to the validator's hash."""
        if not d.get("verified_sha256") or not d.get("package"):
            return False
        if d["package"]["report"]["text"] != d["text"]:
            return False
        return payload_sha256(d["package"]) == d["verified_sha256"]

    # -- revisions ------------------------------------------------------------------------
    def edit_text(self, rid: str, new_text: str, by: str = "reviewer") -> dict:
        """Editing the report text is disabled (Phase 2.1, defect 1).

        The report is rendered from the structured, evidence-backed model, and free text cannot be verified claim by
        claim yet. Reviewers add commentary, which is stored separately and never enters validated content; to
        change financial content, the assessment is run again.
        """
        if self.get(rid) is None:
            raise KeyError(rid)
        raise ReviewError("Editing the validated report text is disabled. Add reviewer commentary, or run the "
                          "assessment again to change its financial content.")

    def add_commentary(self, rid: str, author: str, text: str, authenticated: bool, kind: str = "comment") -> dict:
        """Reviewer commentary: kept apart from the validated report, never hashed into it, labelled unverified.

        ``kind`` is comment, correction (a reviewer's stated correction of the agent's analysis) or
        information_request (additional information the reviewer needs). None of them changes the report content:
        a correction to financial content means running the assessment again on corrected documents."""
        if self.get(rid) is None:
            raise KeyError(rid)
        if kind not in COMMENT_KINDS:
            raise ReviewError(f"kind must be one of {', '.join(COMMENT_KINDS)}")
        text = (text or "").strip()
        if not text or len(text) > 4000:
            raise ReviewError("Commentary must be between 1 and 4000 characters.")
        if not author.strip():
            raise ReviewError("Commentary needs an author.")
        if DECISION_LANGUAGE.search(text):
            raise ReviewError("Commentary cannot state a lending decision; CreditGuard reports are policy "
                              "observations and the decision is made outside this system.")
        with self._tx():
            self.db.execute("INSERT INTO report_commentary (report_id, author, authenticated, text, at, kind) "
                            "VALUES (?,?,?,?,?,?)", (rid, author.strip(), int(authenticated), text, time.time(),
                                                     kind))
        return self.get(rid)

    def revalidate(self, rid: str, by: str = "reviewer") -> dict:
        """Reconcile a DRAFT's text into claims, then validate exactly that text (spec 6.1). A human edit is never
        auto-remediated by the agents. A draft that does not reconcile is not sent to the validator."""
        with self._tx():
            row = self.db.execute("SELECT * FROM reports WHERE report_id=?", (rid,)).fetchone()
            if row is None:
                raise KeyError(rid)
            if row["state"] == "DRAFT":
                self._transition(rid, "AWAITING_VALIDATION", by)
                self._transition(rid, "VALIDATING", by)
            elif row["state"] == "VALIDATION_UNAVAILABLE" and not row["verified_sha256"]:
                self._transition(rid, "VALIDATING", by)
            elif row["state"] == "STANDALONE_REVIEW" and self.adapter.mode != "not_performed":
                # a validator has been configured since: submit the same content for validation
                self._transition(rid, "VALIDATING", by)
            elif row["state"] == "AWAITING_HUMAN_REVIEW" and \
                    json.loads(row["validation"] or "{}").get("mode") != self.adapter.mode:
                # validated by a different validator than the one configured now: validate again, same content
                self._transition(rid, "VALIDATING", by)
            else:
                raise ReviewError(f"only a draft can be validated; this report is {row['state']}")
            text, version = row["text"], row["version"]
            base = json.loads(row["base_package"] or row["package"])
        base = {**base, "report": {**base["report"], "version": version}}
        pkg, problems = reconcile_text(text, base)
        pkg = with_manifest(pkg)
        if problems:
            validation = {"mode": self.adapter.mode, "available": False, "raw": None,
                          "error": "not submitted to the validator: the edited report failed reconciliation"}
            decision = Decision(None, "FAIL", "escalate", False, validator_mode=self.adapter.mode,
                                reasons=["CreditGuard reconciliation: " + p for p in problems])
            request_sha = verified = None
        else:
            outcome = self.adapter.validate(pkg)
            decision = decide(outcome, retries_used=self.s.max_agent_retries, max_retries=self.s.max_agent_retries,
                              manifest=pkg["validation_manifest"])
            decision.reasons = [x for x in decision.reasons if not x.startswith("retry limit")]
            if decision.action == "escalate" and decision.uaas_status != "BLOCK":
                decision.reasons.append("a reviewer edited the report, so the agents do not retry; correct the "
                                        "text and validate again")
            validation = {"mode": outcome.mode, "available": outcome.available, "raw": outcome.raw,
                          "error": outcome.error}
            request_sha = outcome.request_sha256
            verified = outcome.raw.get("payload_sha256") if outcome.raw else None
        with self._tx():
            target = OUTCOME_STATE[decision.action]
            self._transition(rid, target, "validator", package=json.dumps(pkg), validation=json.dumps(validation),
                             decision=json.dumps(decision.to_dict()), request_sha256=request_sha,
                             verified_sha256=verified)
            if target == "VALIDATED":
                self._transition(rid, "AWAITING_HUMAN_REVIEW", "enforcement gateway")
        return self.get(rid)

    # -- human review -------------------------------------------------------------------
    def release_gate(self, d: dict) -> list[str]:
        """Everything a release needs, re-checked from the stored record at release time (Phase 2.1, defect 5).

        A stored decision is never trusted on its own: the validator result is re-reconciled under the current
        rules, so records validated by the mock, by another validator configuration, before a rule change, or
        for another report version cannot be released.
        """
        from .enforcement import decide
        from .validation.adapter import ValidationOutcome
        from .validation.mock import MOCK_NAME, MOCK_VERSION

        problems = []
        v, pkg = d.get("validation") or {}, d.get("package") or {}
        raw = v.get("raw")
        if d["state"] != "AWAITING_HUMAN_REVIEW":
            problems.append(f"only a report awaiting human review can be released; this one is {d['state']}")
        if not raw or not isinstance(raw, dict):
            return problems + ["there is no usable validator result for this report"]
        mode = v.get("mode")
        if mode != self.adapter.mode:
            problems.append(f"this report was validated by the {mode} validator, but CreditGuard now uses the "
                            f"{self.adapter.mode} validator: validate it again")
        validator = raw.get("validator") if isinstance(raw.get("validator"), dict) else {}
        if self.s.is_production or self.adapter.mode == "real":
            if mode != "real" or validator.get("mode") != "real":
                problems.append("release in this configuration requires real UAAS validation; mock results never count")
            if validator.get("name") not in self.s.trusted_validator_names:
                problems.append(f"validator {validator.get('name')!r} is not a trusted validator")
            if validator.get("version") not in self.s.supported_validator_versions:
                problems.append(f"validator version {validator.get('version')!r} is not a supported version")
        elif (validator.get("name"), validator.get("version")) != (MOCK_NAME, MOCK_VERSION):
            problems.append("the mock validator's identity does not match this build")
        if (pkg.get("report") or {}).get("version") != d["version"]:
            problems.append("the validation is bound to a different report version")
        if not d["verification_valid"]:
            problems.append("the report does not match what was validated")
        if not pkg.get("validation_manifest"):
            problems.append("the validation request has no mandatory-check manifest")
        fresh = decide(ValidationOutcome(mode, bool(v.get("available")), raw, payload_sha256(pkg)),
                       retries_used=self.s.max_agent_retries, max_retries=self.s.max_agent_retries,
                       manifest=pkg.get("validation_manifest"))
        d["_fresh_decision"] = fresh
        if not fresh.releasable:
            problems.append(f"under the current enforcement rules the result is {fresh.internal_status} "
                            f"({fresh.action}): " + "; ".join(fresh.reasons[:3]))
        dec = d.get("decision") or {}
        if dec.get("internal_status") not in ("PASS", "WARNING") or dec.get("action") != "continue_to_review":
            problems.append(f"verified release is blocked: status {dec.get('internal_status')}, "
                            f"action {dec.get('action')}")
        return problems

    def approve_and_release(self, rid: str, reviewer: str, acknowledged: list[str], authenticated: bool = False,
                            reviewer_id: str | None = None, org: str | None = None) -> dict:
        """``reviewer_id`` is the verified identity (token subject); it must differ from whoever prepared the
        assessment (separation of duties). ``org`` limits the release to the reviewer's own organisation."""
        if (self.s.is_production or self.s.reviewer_tokens or self.s.auth_mode != "legacy") and not authenticated:
            raise ReviewError("release needs an authenticated reviewer")
        with self._tx():
            d = self.get(rid, org=org)
            if d is None:
                raise KeyError(rid)
            if self.s.auth_mode != "legacy" and not reviewer_id:
                raise ReviewError("release needs the reviewer's verified identity")
            if reviewer_id and d.get("prepared_by") and reviewer_id == d["prepared_by"]:
                raise ReviewError("separation of duties: the person who prepared this assessment cannot approve it")
            problems = self.release_gate(d)
            if problems:
                raise ReviewError("release refused: " + "; ".join(problems))
            # warnings come from the re-reconciled decision, whose finding ids the strict model guarantees
            fresh = d["_fresh_decision"]
            acknowledged = [a for a in acknowledged or [] if isinstance(a, str)]
            missing = sorted(set(fresh.warnings_to_acknowledge) - set(acknowledged))
            if missing:
                raise ReviewError(f"acknowledge each warning first: {', '.join(missing)}")
            self._transition(rid, "REVIEWED", reviewer)
            # Release goes through the tool registry with approval present, so it is traced like any tool call.
            trace = TraceRecorder(with_timestamps=True)
            ctx = RunContext(case_id=d["case_id"], store=DocumentStore([]), trace=trace, approval_present=True)
            trace.emit("human.approve", "human", target="release_report")
            try:
                REGISTRY.call(ctx, "orchestrator", "release_report", case_id=d["case_id"])
            except ToolBlocked as exc:
                raise ReviewError(str(exc)) from exc
            review = {"reviewer": reviewer, "reviewer_id": reviewer_id, "authenticated": authenticated,
                      "acknowledged": acknowledged, "prepared_by": d.get("prepared_by"),
                      "at": time.time(), "events": trace.events,
                      "validator": d["validation"]["raw"].get("validator"),
                      "payload_sha256": d["verified_sha256"]}
            self._transition(rid, "RELEASED", reviewer, released=1, review=json.dumps(review))
        return self.get(rid)

    # -- standalone human review (independent validation NOT_PERFORMED) -----------------------------------
    def standalone_gate(self, d: dict) -> list[str]:
        """What a standalone approval needs. Deliberately separate from ``release_gate``: it never produces a
        release or a verified designation, and the verified release gate is not relaxed to allow it."""
        problems = []
        v, dec, pkg = d.get("validation") or {}, d.get("decision") or {}, d.get("package") or {}
        if d["state"] != "STANDALONE_REVIEW":
            problems.append(f"only a report in standalone review can be approved as standalone decision support; "
                            f"this one is {d['state']}")
        if v.get("mode") != "not_performed" or v.get("raw") is not None:
            problems.append("this report has a validator record, so it follows the validated lifecycle instead")
        if dec.get("internal_status") != "NOT_PERFORMED" or dec.get("action") != "standalone_review":
            problems.append("the stored decision is not a standalone (not performed) decision")
        if (pkg.get("report") or {}).get("text") != d["text"]:
            problems.append("the report text does not match the evidence package it was built from")
        elif d.get("request_sha256") and payload_sha256(pkg) != d["request_sha256"]:
            problems.append("the evidence package changed after the assessment was recorded")
        return problems

    def approve_standalone(self, rid: str, reviewer: str, *, acknowledge_not_validated: bool,
                           authenticated: bool = False, reviewer_id: str | None = None, org: str | None = None,
                           note: str = "") -> dict:
        """Approve a report as human-reviewed decision support that has NOT been independently validated.

        Same identity and separation-of-duties rules as a verified release. The reviewer must explicitly
        acknowledge that independent validation was not performed. The result is STANDALONE_APPROVED: never
        RELEASED, never VALIDATED, never labelled as verified."""
        if (self.s.is_production or self.s.reviewer_tokens or self.s.auth_mode != "legacy") and not authenticated:
            raise ReviewError("standalone approval needs an authenticated reviewer")
        if acknowledge_not_validated is not True:
            raise ReviewError("acknowledge that independent validation has not been performed before approving")
        note = (note or "").strip()
        if len(note) > 4000:
            raise ReviewError("the approval note must be at most 4000 characters")
        if note and DECISION_LANGUAGE.search(note):
            raise ReviewError("the approval note cannot state a lending decision")
        with self._tx():
            d = self.get(rid, org=org)
            if d is None:
                raise KeyError(rid)
            if self.s.auth_mode != "legacy" and not reviewer_id:
                raise ReviewError("standalone approval needs the reviewer's verified identity")
            if reviewer_id and d.get("prepared_by") and reviewer_id == d["prepared_by"]:
                raise ReviewError("separation of duties: the person who prepared this assessment cannot approve it")
            problems = self.standalone_gate(d)
            if problems:
                raise ReviewError("standalone approval refused: " + "; ".join(problems))
            record = {"designation": STANDALONE_DESIGNATION, "label": STANDALONE_LABEL,
                      "independent_validation": "NOT_PERFORMED", "reviewer": reviewer, "reviewer_id": reviewer_id,
                      "authenticated": authenticated, "prepared_by": d.get("prepared_by"),
                      "acknowledged_not_validated": True, "note": note, "at": time.time(),
                      "payload_sha256": d.get("request_sha256")}
            self._transition(rid, "STANDALONE_APPROVED", reviewer, standalone_review=json.dumps(record))
        return self.get(rid)

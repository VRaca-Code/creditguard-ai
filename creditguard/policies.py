"""Trusted credit policy registry (spec 6.4).

Credit policies are internal, versioned and approved. They are never taken from customer uploads: an uploaded
document that looks like a policy stays untrusted evidence and is reported as such.

* Only policy administrators can register or approve a policy, and the approver must be a different
  administrator from the one who registered it (separation of duties).
* A policy is used only if it is approved, belongs to the assessing organisation, and is in effect on the
  assessment date. If several approved versions are in effect, the one effective most recently wins.
* Every change is appended to the policy's history. The exact policy id, version and document hash used for
  an assessment are recorded in its validation package.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field

from .documents import Document


class PolicyError(Exception):
    pass


class PolicyRecord(BaseModel):
    organisation_id: str
    policy_id: str = Field(pattern=r"^[a-z0-9-]+$")
    version: str = Field(pattern=r"^[0-9A-Za-z.-]+$")
    name: str
    status: Literal["pending_approval", "approved", "retired"] = "pending_approval"
    effective_from: dt.date
    effective_to: dt.date | None = None
    registered_by: str
    approved_by: str | None = None
    approved_at: dt.datetime | None = None
    document_sha256: str
    text: str
    rules: dict[str, str]
    provenance: str
    history: list[dict] = Field(default_factory=list)

    def in_effect(self, on: dt.date) -> bool:
        return self.status == "approved" and self.effective_from <= on and (
            self.effective_to is None or on <= self.effective_to)

    def terms(self) -> dict:
        """What the agents and the validation package see."""
        return {"policy_id": self.policy_id, "policy_name": self.name, "version": self.version,
                "thresholds": dict(self.rules), "sha256": self.document_sha256,
                "organisation_id": self.organisation_id}


def rules_from_text(text: str) -> dict[str, str]:
    rules = Document.parse("policy", text).policy_terms()["thresholds"]
    if not rules:
        raise PolicyError("the policy text states no recognisable thresholds (e.g. 'DSCR minimum: 1.20x')")
    return rules


class PolicyRegistry:
    SCHEMA = """CREATE TABLE IF NOT EXISTS credit_policies (
        organisation_id TEXT NOT NULL, policy_id TEXT NOT NULL, version TEXT NOT NULL, record TEXT NOT NULL,
        PRIMARY KEY (organisation_id, policy_id, version))"""

    def __init__(self, db_path: str) -> None:
        from .db import open_database

        # shared per-thread connections and one serialised writer per database file (Phase 2.2, 3.3); every
        # read-modify-write runs in one BEGIN IMMEDIATE transaction, across instances and processes
        self.db = open_database(db_path)
        with self.db.tx():
            if self.db.dialect == "sqlite":  # on PostgreSQL the table comes from the migrations
                self.db.execute(self.SCHEMA)

    def _get(self, org: str, policy_id: str, version: str) -> PolicyRecord | None:
        row = self.db.execute("SELECT record FROM credit_policies WHERE organisation_id=? AND policy_id=? AND "
                              "version=?", (org, policy_id, version)).fetchone()
        return PolicyRecord.model_validate_json(row[0]) if row else None

    def _put(self, rec: PolicyRecord, insert: bool) -> None:
        if insert:
            self.db.execute("INSERT INTO credit_policies VALUES (?,?,?,?)",
                            (rec.organisation_id, rec.policy_id, rec.version, rec.model_dump_json()))
        else:
            self.db.execute("UPDATE credit_policies SET record=? WHERE organisation_id=? AND policy_id=? AND "
                            "version=?", (rec.model_dump_json(), rec.organisation_id, rec.policy_id, rec.version))

    def register(self, *, organisation_id: str, policy_id: str, version: str, name: str, text: str,
                 effective_from: dt.date, effective_to: dt.date | None, actor: str, provenance: str) -> PolicyRecord:
        rec = PolicyRecord(organisation_id=organisation_id, policy_id=policy_id, version=version, name=name,
                           effective_from=effective_from, effective_to=effective_to, registered_by=actor,
                           document_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(), text=text,
                           rules=rules_from_text(text), provenance=provenance,
                           history=[{"at": _now(), "by": actor, "event": "registered"}])
        with self.db.tx():
            if self._get(organisation_id, policy_id, version):
                raise PolicyError(f"{policy_id} version {version} already exists; register a new version instead")
            self._put(rec, insert=True)
        return rec

    def approve(self, organisation_id: str, policy_id: str, version: str, actor: str) -> PolicyRecord:
        with self.db.tx():
            rec = self._get(organisation_id, policy_id, version)
            if rec is None:
                raise PolicyError("no such policy for this organisation")
            if rec.status != "pending_approval":
                raise PolicyError(f"policy is {rec.status}, not pending approval")
            if actor == rec.registered_by:
                raise PolicyError("the approver must be a different administrator from the registrant")
            rec = rec.model_copy(update={"status": "approved", "approved_by": actor, "approved_at": _now_dt(),
                                         "history": rec.history + [{"at": _now(), "by": actor, "event": "approved"}]})
            self._put(rec, insert=False)
        return rec

    def retire(self, organisation_id: str, policy_id: str, version: str, actor: str) -> PolicyRecord:
        with self.db.tx():
            rec = self._get(organisation_id, policy_id, version)
            if rec is None:
                raise PolicyError("no such policy for this organisation")
            rec = rec.model_copy(update={"status": "retired",
                                         "history": rec.history + [{"at": _now(), "by": actor, "event": "retired"}]})
            self._put(rec, insert=False)
        return rec

    def list(self, organisation_id: str) -> list[PolicyRecord]:
        rows = self.db.execute("SELECT record FROM credit_policies WHERE organisation_id=? ORDER BY policy_id, "
                               "version", (organisation_id,)).fetchall()
        return [PolicyRecord.model_validate_json(r[0]) for r in rows]

    def active(self, organisation_id: str, policy_id: str | None = None, on: dt.date | None = None):
        on = on or dt.date.today()
        live = [p for p in self.list(organisation_id) if p.in_effect(on) and (policy_id is None or p.policy_id == policy_id)]
        if not live:
            return None
        return max(live, key=lambda p: (p.effective_from, p.version))

    def seed_demo(self, organisation_id: str) -> None:
        """Development and demo only: register and approve the synthetic CP-1 policy if it is missing."""
        from .demo_data import POLICY

        if self._get(organisation_id, "creditguard-policy", "1"):
            return
        with self.db.tx():  # register and approve atomically, so no run sees a half-seeded policy
            if self._get(organisation_id, "creditguard-policy", "1"):
                return  # another thread or process seeded it first
            self.register(organisation_id=organisation_id, policy_id="creditguard-policy", version="1",
                          name="CP-1", text=POLICY, effective_from=dt.date(2025, 1, 1), effective_to=None,
                          actor="seed:policy-registrar", provenance="synthetic demo policy (demo_data.POLICY)")
            self.approve(organisation_id, "creditguard-policy", "1", actor="seed:policy-approver")


def _now() -> str:
    return _now_dt().isoformat()


def _now_dt() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)

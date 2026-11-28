import React from "react";
import type { InternalStatus, ValidatorMode } from "../api";
import type { Tick } from "../lineChecks";

// The configured validator, for the header. Configuration alone never means a report was validated.
export function ModeBadge({ mode }: { mode: ValidatorMode | undefined }) {
  if (!mode) return null;
  if (mode === "not_performed")
    return <span className="mode mode-none" title="No validator is configured. UAAS validation is deferred until it is connected.">Independent validation: not performed</span>;
  return mode === "real" ? (
    <span className="mode mode-plain" title="Reports are sent to the UAAS validation service">Validator: UAAS</span>
  ) : (
    <span className="mode mode-mock" title="Reports are checked by CreditGuard's built-in stand-in, not by UAAS">
      Mock validation, not UAAS (development only)
    </span>
  );
}

// How the agents ran: never lets a stand-in or a test double pass for a live model.
export function ExecutionBadge({ mode, orchestrator }: { mode?: string; orchestrator?: string }) {
  if (!mode) return null;
  const words: Record<string, string> = {
    deterministic: "Deterministic stand-in, no live model",
    scripted: "Scripted test model, not a live model",
    live: "Live language model",
  };
  return (
    <span className={mode === "live" ? "mode mode-plain" : "mode mode-mock"}
          title={`Orchestration: ${orchestrator === "langgraph" ? "LangGraph" : "built-in graph"}`}>
      {words[mode] ?? mode}{orchestrator ? ` (${orchestrator === "langgraph" ? "LangGraph" : "built-in graph"})` : ""}
    </span>
  );
}

// What actually happened to one report version (spec section 12).
export function ValidationBadge({ mode, available, hasResult, bound }:
  { mode: ValidatorMode; available: boolean; hasResult: boolean; bound: boolean }) {
  if (mode === "not_performed") return <span className="mode mode-none">Independent validation: not performed</span>;
  if (!hasResult) {
    return available || mode === "mock" && !hasResult
      ? <span className="mode mode-none">Validation not performed</span>
      : <span className="mode mode-none">Validator unavailable</span>;
  }
  if (mode === "mock") return <span className="mode mode-mock">Mock validation</span>;
  return bound
    ? <span className="mode mode-real" title="A UAAS response bound to this exact report">Live UAAS validation</span>
    : <span className="mode mode-none">UAAS result not bound to this text</span>;
}

const STATE_WORDS: Record<string, string> = {
  DRAFT: "Draft", AWAITING_VALIDATION: "Awaiting validation", VALIDATING: "Validating",
  VALIDATION_FAILED: "Validation failed", VALIDATION_INCONCLUSIVE: "Inconclusive", VALIDATION_UNAVAILABLE: "Held",
  VALIDATED: "Validated", AWAITING_HUMAN_REVIEW: "Awaiting review", REVIEWED: "Reviewed", RELEASED: "Released",
  SUPERSEDED: "Superseded", ARCHIVED: "Archived",
  STANDALONE_REVIEW: "Awaiting human review (not validated)",
  STANDALONE_APPROVED: "Human-reviewed, not independently validated",
};
export const stateWords = (s: string | undefined) => (s ? STATE_WORDS[s] ?? s : "");

const STATUS_WORDS: Record<InternalStatus, string> = {
  PASS: "Passed",
  WARNING: "Passed with warnings",
  FAIL: "Failed",
  INCONCLUSIVE: "Inconclusive",
  UNAVAILABLE: "Not validated",
  NOT_PERFORMED: "Validation not performed",
};
export function StatusPill({ status }: { status: InternalStatus }) {
  return <span className={`pill pill-${status}`}>{STATUS_WORDS[status]}</span>;
}

export function TickMark({ tick, size = 16 }: { tick: Tick; size?: number }) {
  const label = {
    verified: "Verified",
    failed: "Failed a check",
    warning: "Warning",
    unclear: "Not conclusive",
    unchecked: "Not checked by the validator",
  }[tick];
  const s = size;
  return (
    <svg className={`tick tick-${tick}`} width={s} height={s} viewBox="0 0 16 16" role="img" aria-label={label}>
      <title>{label}</title>
      {tick === "verified" && <path d="M2.5 8.5 L6.2 12 L13.5 3.5" fill="none" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />}
      {tick === "failed" && <path d="M3.5 3.5 L12.5 12.5 M12.5 3.5 L3.5 12.5" fill="none" strokeWidth="2.2" strokeLinecap="round" />}
      {tick === "warning" && <path d="M8 2.5 V9.5 M8 12.6 V13" fill="none" strokeWidth="2.4" strokeLinecap="round" />}
      {tick === "unclear" && <path d="M3 8 H13" fill="none" strokeWidth="2.2" strokeLinecap="round" />}
      {tick === "unchecked" && <circle cx="8" cy="8" r="4.5" fill="none" strokeWidth="1.4" />}
    </svg>
  );
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p className="error" role="alert">
      {error}
    </p>
  );
}

export const ACTION_WORDS: Record<string, string> = {
  // what happens next, in plain words
  continue_to_review: "Ready for human review.",
  remediate: "Sent back to the agents for a corrected version.",
  escalate: "Release is blocked and the report is escalated.",
  investigate: "Evidence was too thin to decide. Investigate before release.",
  hold: "The validator could not check this report, so it is held.",
  standalone_review: "Ready for human review as decision support. Independent validation has not been performed.",
};

export function when(ts: number) {
  return new Date(ts * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

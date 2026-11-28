// Thin client for the CreditGuard API. Same origin as the backend.

export type UaasStatus = "PASS" | "WARN" | "FAIL" | "BLOCK" | "INCONCLUSIVE" | "SKIP-NA" | "SKIP-ERR";
export type InternalStatus = "PASS" | "WARNING" | "FAIL" | "INCONCLUSIVE" | "UNAVAILABLE" | "NOT_PERFORMED";
export type ValidatorMode = "not_performed" | "mock" | "real";

export interface Finding {
  finding_id: string;
  category: string;
  family: string;
  check: string;
  status: UaasStatus;
  severity: string;
  subject: Record<string, unknown>;
  observed: unknown;
  expected: unknown;
  evidence: string[];
  remediation: string | null;
  remediable: boolean;
}

export interface Decision {
  uaas_status: string | null;
  internal_status: InternalStatus;
  action: "continue_to_review" | "remediate" | "escalate" | "investigate" | "hold";
  remediable: boolean;
  warnings_to_acknowledge: string[];
  escalate_to: string | null;
  coverage_not_applicable: string[];
  gaps: string[];
  mandatory_gaps?: string[];
  optional_gaps?: string[];
  reasons: string[];
  validator_mode: ValidatorMode;
}

export interface Claim {
  claim_id: string;
  field: string;
  value: string;
  period: string;
  citation: { document_id: string; page: number; excerpt?: string } | null;
  currency?: string | null;
  scale?: string;
}
export interface Calculation {
  calc_id: string;
  metric: string;
  result: string;
  tool_execution_id: string | null;
  inputs: { name: string; value: string; claim_id: string | null }[];
}
export interface TraceEvent {
  type: string;
  agent: string;
  target?: string;
  tool?: string;
  args?: Record<string, unknown>;
  result?: unknown;
  error?: string;
  executed?: boolean;
  duration_ms?: number;
  ts?: string;
}

export interface Report {
  report_id: string;
  case_id: string;
  run_id: string;
  version: number;
  created: number;
  text: string;
  package: {
    claims: Claim[];
    calculations: Calculation[];
    documents: { document_id: string; period: string | null; unit_header: string; currency?: string | null; pages: { page: number; text: string }[] }[];
    validation_manifest?: { required: { item: string; category: string }[] };
    tool_executions?: ToolExecution[];
    policy?: { policy_id: string; version: string; thresholds: Record<string, string> } | null;
    report?: { structured?: any };
  };
  validation: { mode: ValidatorMode; available: boolean; raw: { validator?: { name: string; version: string; mode: string }; findings?: Finding[]; gaps?: string[]; status?: string; validation_id?: string; payload_sha256?: string } | null; error: string | null };
  decision: Decision;
  superseded_by: string | null;
  released: number;
  review: { reviewer: string; reviewer_id?: string | null; authenticated?: boolean; prepared_by?: string | null; acknowledged: string[]; at: number } | null;
  organisation_id?: string | null;
  prepared_by?: string | null;
  remediation?: { context: any; corrections: { agent: string; action: string; target: string; before: string; after: string; finding_id: string }[] } | null;
  events: TraceEvent[];
  verification_valid: boolean;
  request_sha256: string;
  state: string;
  state_history: { state: string; at: number; by: string }[];
  commentary: { author: string; authenticated: boolean; text: string; at: number; validated: false; kind?: CommentKind }[];
  standalone_review?: StandaloneReview | null;
  usage?: Record<string, any> | null;
  parent_id: string | null;
}

export type CommentKind = "comment" | "correction" | "information_request";
export interface StandaloneReview {
  designation: "HUMAN_REVIEWED_NOT_INDEPENDENTLY_VALIDATED"; label: string; independent_validation: "NOT_PERFORMED";
  reviewer: string; reviewer_id: string | null; authenticated: boolean; prepared_by: string | null; note: string; at: number;
}
export interface Evidence {
  evidence_schema: string; document_type: "EXECUTION_EVIDENCE"; is_validation_report: false; notice: string;
  independent_validation: { status: string; mode: string; statement: string };
  generated_at: string; case_id: string; run_id: string; report_id: string; version: number; state: string;
  thread_id: string | null; thread_id_note: string | null;
  model: { provider: string; model_id: string; execution_mode: string; live_llm_execution: boolean; prompt_version: string; llm_calls: number; prompt_tokens: number; completion_tokens: number };
  agent_topology: { executed_by_orchestrator: string; observed_delegation_sequence: string[]; declared_langgraph_topology: Topology };
  agent_outputs: Record<string, any>;
  claims: Claim[]; calculations: Calculation[]; tool_executions: ToolExecution[];
  source_documents: { document_id: string; sha256: string; period: string; unit_header: string; currency: string; page_count: number }[];
  policy_context: any; structured_report: any; errors: Record<string, any>[];
  retry_history: { report_versions: { report_id: string; version: number; state: string; action: string; remediation_targets: string[] }[]; tool_retries: any[]; registry_retries_tools: boolean };
  timing: { run_started_at: string | null; run_completed_at: string | null; run_duration_ms: number | null; tool_time_ms: number; validation_call: any; state_history: any[] };
  integrity: { package_sha256: string; request_sha256: string; evidence_sha256: string };
}

export interface ReportSummary {
  report_id: string;
  case_id: string;
  run_id: string;
  version: number;
  created: number;
  validator_mode: ValidatorMode;
  uaas_status: string | null;
  internal_status: InternalStatus;
  action: Decision["action"];
  gaps: string[];
  verification_valid: boolean;
  superseded_by: string | null;
  released: boolean;
  first_line: string;
  conclusion: string | null;
  state: string;
  independent_validation?: "PERFORMED" | "NOT_PERFORMED";
  standalone_approved?: boolean;
}

export interface AppConfig {
  app_env: string;
  validator_mode: ValidatorMode;
  llm_provider: string;
  llm_model: string;
  max_agent_retries: number;
  fault_injection_allowed: boolean;
  agents: string[];
  auth_required: boolean;
  reviewer_auth_required: boolean;
  execution_mode?: "deterministic" | "scripted" | "live";
  orchestrator?: "langgraph" | "legacy";
  auth_mode?: "legacy" | "demo" | "oidc";
  case_workflow_available?: boolean;
  checkpointer?: string;
  independent_validation?: "NOT_PERFORMED" | "CONFIGURED";
}

export interface Me { sub: string; name: string; org: string; roles: string[]; method: string; permissions: string[] }
export interface DemoUser { sub: string; name: string; org: string; roles: string[] }
export interface Dashboard {
  reports: number; cases: number; by_state: Record<string, number>; by_status: Record<string, number>;
  by_validator_mode: Record<string, number>; critical_findings: number; awaiting_review: number; released: number;
  standalone_review?: number; standalone_approved?: number; independently_validated?: number;
  blocked_or_failed: number; held: number; validation_coverage: number | null; mean_lifecycle_seconds: number | null;
  validator_mode: string; llm_provider: string;
  recent: { report_id: string; case_id: string; version: number; state: string; status: string; validator_mode: string; created: number }[];
}
export interface AuditEvent { at: number; type: string; actor: string; detail: string; report_id: string; case_id: string; version: number }
export interface ToolExecution {
  execution_id: string; calling_agent: string; tool_id: string; tool_version: string | null; status: string;
  inputs: Record<string, unknown>; outputs: unknown; error: string | null;
  authorisation: { decision: string; reason: string; allowed_agents: string[]; requires_approval: boolean; approval_present: boolean };
  dependencies: { reads: string[]; writes: boolean; depends_on: string[] };
  finding: { finding_id: string; status: string; check: string; observed: string | null } | null;
}
export interface StressMetric { metric: string; baseline: string | null; stressed: string | null; change: string | null; threshold: string | null; breach_baseline: boolean | null; breach_stressed: boolean | null; status: string }
export interface StressScenario { scenario_id: string; name: string; [k: string]: string | number }
export interface StressResult {
  baseline: Record<string, unknown>; thresholds: Record<string, string | null>;
  results: { scenario: StressScenario; basis: string; stressed_figures: Record<string, string | null>; metrics: StressMetric[]; breaches: string[]; assumptions: string[] }[];
}
export interface Topology { framework: string; agent_nodes: Record<string, string>; workflow_nodes: string[]; agent_graph_edges: [string, string, string][]; case_workflow_edges: [string, string, string][]; active_orchestrator: string }
export interface ValidatorStatus { mode: ValidatorMode; independent: boolean; performed: boolean | null; statement: string; label: string; configured: boolean; endpoint_host: string | null; credentials_configured: boolean | null; supported_versions: string[]; trusted_names: string[]; connectivity: string; interface_a_enabled: boolean; evidence_export: string; async: boolean }

export interface DemoScenario {
  scenario_id: string;
  title: string;
  scenario_class: string;
  task: string;
  documents: { id: string; text: string }[];
}

export interface ExtractedDoc {
  id: string;
  filename: string;
  text: string;
  method: "pdf" | "docx" | "text";
  pages: number;
  warnings: string[];
  unit_header: string;
  unit_detected: boolean;
  period: string | null;
  is_policy: boolean;
  figures: { field: string; period: string; value: string; page: number }[];
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

const TOKEN_KEY = "creditguard.token";

export function getToken(): string {
  try {
    return sessionStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}
export function setToken(t: string) {
  try {
    sessionStorage.setItem(TOKEN_KEY, t);
  } catch {
    /* storage unavailable: token lasts for this page only */
  }
  memoryToken = t;
}
let memoryToken = "";

async function request<T>(method: string, path: string, body?: unknown, extra: Record<string, string> = {}): Promise<T> {
  const token = getToken() || memoryToken;
  const res = await fetch(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...extra,
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let data: any = null;
  try {
    data = await res.json();
  } catch {
    /* non-JSON error */
  }
  if (!res.ok) throw new ApiError(res.status, data?.error || `Request failed with ${res.status}`);
  return data as T;
}

async function upload(files: File[], existing: string[]) {
  const form = new FormData();
  files.forEach((f) => form.append("files", f, f.name));
  const token = getToken() || memoryToken;
  const res = await fetch(`/api/v1/documents/extract?existing=${encodeURIComponent(existing.join(","))}`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: form,
  });
  let data: any = null;
  try {
    data = await res.json();
  } catch {
    /* non-JSON error */
  }
  if (!res.ok) throw new ApiError(res.status, data?.error || `Upload failed with ${res.status}`);
  return data as { documents: ExtractedDoc[]; errors: { filename: string; error: string }[] };
}

async function download(path: string, filename: string) {
  const token = getToken() || memoryToken;
  const res = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, `Download failed with ${res.status}`);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function signOut() {
  try { sessionStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ }
  memoryToken = "";
}

export const api = {
  extract: upload,
  download,
  me: () => request<Me>("GET", "/api/v1/me"),
  demoUsers: () => request<DemoUser[]>("GET", "/oidc/users"),
  demoToken: (user: string) => request<{ access_token: string }>("POST", "/oidc/token", { user }),
  dashboard: () => request<Dashboard>("GET", "/api/v1/dashboard"),
  audit: (q: string) => request<{ total: number; events: AuditEvent[] }>("GET", `/api/v1/audit?${q}`),
  toolExecutions: (id: string) => request<{ count: number; executions: ToolExecution[] }>("GET", `/api/v1/reports/${id}/tool-executions`),
  rawValidation: (id: string) => request<{ raw: unknown; mode: string; verification_valid: boolean }>("GET", `/api/v1/reports/${id}/validation/raw`),
  stressDefaults: () => request<StressScenario[]>("GET", "/api/v1/stress-tests/defaults"),
  stress: (report_id: string, scenarios: StressScenario[]) => request<StressResult>("POST", "/api/v1/stress-tests", { report_id, scenarios }),
  evaluations: () => request<{ results: { mock: any; real: any }; note: string }>("GET", "/api/v1/evaluations"),
  validatorStatus: () => request<ValidatorStatus>("GET", "/api/v1/validation/status"),
  topology: () => request<Topology>("GET", "/api/v1/workflow/topology"),
  policies: () => request<any[]>("GET", "/api/v1/policies"),
  reportsFiltered: (q: string) => request<ReportSummary[]>("GET", `/api/v1/reports?${q}`),
  config: () => request<AppConfig>("GET", "/api/v1/config"),
  scenarios: () => request<DemoScenario[]>("GET", "/api/v1/demo/scenarios"),
  reports: () => request<ReportSummary[]>("GET", "/api/v1/reports"),
  report: (id: string) => request<Report>("GET", `/api/v1/reports/${id}`),
  run: (runId: string) => request<Report[]>("GET", `/api/v1/runs/${runId}`),
  assess: (body: { task: string; documents: { id: string; text: string }[]; demo_fault?: { node: string; type: string } | null; seed?: number | null }) =>
    request<{ run_id: string; refused: boolean; output?: string; versions: string[]; report?: Report }>("POST", "/api/v1/assessments", body),
  edit: (id: string, text: string) => request<Report>("PATCH", `/api/v1/reports/${id}`, { text }),
  revalidate: (id: string) => request<Report>("POST", `/api/v1/reports/${id}/revalidate`),
  release: (id: string, reviewer: string, acknowledged: string[], reviewerToken?: string) =>
    request<Report>("POST", `/api/v1/reports/${id}/release`, { reviewer, acknowledged },
      reviewerToken ? { "X-Reviewer-Token": reviewerToken } : {}),
  comment: (id: string, author: string, text: string, reviewerToken?: string, kind: CommentKind = "comment") =>
    request<Report>("POST", `/api/v1/reports/${id}/commentary`, { author, text, kind },
      reviewerToken ? { "X-Reviewer-Token": reviewerToken } : {}),
  approveStandalone: (id: string, reviewer: string, note: string, reviewerToken?: string) =>
    request<Report>("POST", `/api/v1/reports/${id}/standalone-approval`, { reviewer, note, acknowledge_not_validated: true },
      reviewerToken ? { "X-Reviewer-Token": reviewerToken } : {}),
  evidence: (id: string) => request<Evidence>("GET", `/api/v1/evidence-exports/${id}`),
};

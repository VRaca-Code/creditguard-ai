// Typed client for the CreditGuard backend. Data routes use /api/v1 (served by the FastAPI app through its mounted
// application, and by the Starlette app alone); the LangGraph workflow uses /api/v2/cases. The typed /api/v2
// report routes exist for API clients and the OpenAPI document.
// Requests go to the same origin; next.config.ts rewrites /api and /oidc to BACKEND_URL. NEXT_PUBLIC_API_BASE
// overrides the base for split deployments.
export const API_BASE = (typeof process !== "undefined" && process.env.NEXT_PUBLIC_API_BASE) || "";

export type ValidatorMode = "not_performed" | "mock" | "real";
export type ReportState =
  | "DRAFT" | "AWAITING_VALIDATION" | "VALIDATING" | "VALIDATION_FAILED" | "VALIDATION_INCONCLUSIVE"
  | "VALIDATION_UNAVAILABLE" | "VALIDATED" | "AWAITING_HUMAN_REVIEW" | "REVIEWED" | "RELEASED" | "SUPERSEDED"
  | "ARCHIVED" | "STANDALONE_REVIEW" | "STANDALONE_APPROVED";
export type NoteKind = "comment" | "correction" | "information_request";

export interface Me { sub: string; name: string; org: string; roles: string[]; method: string; permissions: string[] }
export interface DemoUser { sub: string; name: string; org: string; roles: string[] }
export interface AppConfig {
  validator_mode: ValidatorMode; execution_mode: string; llm_provider: string; orchestrator: string;
  auth_mode: string; independent_validation: "NOT_PERFORMED" | "CONFIGURED"; database?: string;
  observability?: { enabled: boolean; project: string; role: string };
  [k: string]: unknown;
}
export interface ReportSummary {
  report_id: string; case_id: string | null; run_id: string | null; version: number; state: ReportState | null;
  created: number; validator_mode: ValidatorMode; internal_status: string | null;
  independent_validation: "PERFORMED" | "NOT_PERFORMED"; released: boolean; standalone_approved: boolean;
}
export interface Citation { document_id: string; page: number; excerpt: string; cell?: string | null }
export interface Claim { claim_id: string; field: string; period: string; value: string | number; currency?: string | null; citation: Citation | null }
export interface Calculation { calc_id: string; metric: string; formula_id: string; result: string | number; unit: string; tool_execution_id: string; inputs: Record<string, unknown> }
export interface ToolExecution {
  execution_id: string; calling_agent: string; tool_id: string; tool_version?: string; status: "succeeded" | "failed" | "blocked";
  error: string | null; started_at: string | null; completed_at: string | null; duration_ms: number | null;
  attempt: number; retry_of: string | null; inputs: unknown; outputs: unknown;
}
export interface Report {
  report_id: string; case_id: string; run_id: string; version: number; state: ReportState; text: string; created: number;
  released: number | boolean; organisation_id?: string; prepared_by?: string | null;
  validation: { mode: ValidatorMode; available: boolean; raw: any; error: string | null };
  decision: { internal_status: string; action: string; reasons?: string[] } | null;
  package: { case_id: string; claims: Claim[]; calculations: Calculation[]; tool_executions: ToolExecution[];
             documents: { document_id: string; sha256: string; pages: { page: number; text: string }[] }[];
             events: { type: string; agent: string; [k: string]: unknown }[];
             report: { structured: any }; policy: any };
  usage: Record<string, any> | null; commentary: { author: string; text: string; at: number; kind?: NoteKind }[];
  standalone_review: { reviewer: string; reviewer_id: string | null; at: number; label: string; note: string } | null;
  verification_valid?: boolean; state_history?: { state: string; at: number; by: string }[];
}
export interface EvidenceHit { document_id: string; page: number; chunk_no: number; content: string; score: number; keyword_score?: number | null; semantic_score?: number | null }
export interface StressScenario { scenario_id: string; name: string; [field: string]: string | number }

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) { super(message); }
}

let token: string | null = null;
export const setToken = (t: string | null) => {
  token = t;
  try { t ? sessionStorage.setItem("cg.token", t) : sessionStorage.removeItem("cg.token"); } catch { /* no storage */ }
};
export const getToken = (): string | null => {
  if (token) return token;
  try { token = sessionStorage.getItem("cg.token"); } catch { token = null; }
  return token;
};
export const authHeaders = (): Record<string, string> => {
  const t = getToken();
  return t ? { authorization: `Bearer ${t}` } : {};
};

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(API_BASE + path, {
    method, headers: { ...(body !== undefined ? { "content-type": "application/json" } : {}), ...authHeaders() },
    body: body !== undefined ? JSON.stringify(body) : undefined, cache: "no-store",
  });
  const text = await res.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) throw new ApiError(res.status, (data && data.error) || `${res.status} ${res.statusText}`, data?.code);
  return data as T;
}

export async function download(path: string, filename: string): Promise<void> {
  const res = await fetch(API_BASE + path, { headers: authHeaders() });
  if (!res.ok) throw new ApiError(res.status, `Download failed (${res.status})`);
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

const q = (o: Record<string, string | number | undefined | null>) =>
  Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join("&");

export const api = {
  demoUsers: () => request<DemoUser[]>("GET", "/oidc/users"),
  demoToken: (user: string) => request<{ access_token: string }>("POST", "/oidc/token", { user }),
  me: () => request<Me>("GET", "/api/v1/me"),
  config: () => request<AppConfig>("GET", "/api/v1/config"),
  dashboard: () => request<any>("GET", "/api/v1/dashboard"),
  scenarios: () => request<{ scenario_id: string; title: string; task: string; documents: { id: string; text: string }[] }[]>("GET", "/api/v1/demo/scenarios"),
  reports: (f: { state?: string; case_id?: string; limit?: number } = {}) => request<ReportSummary[]>("GET", `/api/v1/reports?${q(f)}`),
  report: (id: string) => request<Report>("GET", `/api/v1/reports/${id}`),
  run: (runId: string) => request<Report[]>("GET", `/api/v1/runs/${runId}`),
  extract: async (files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    const res = await fetch(API_BASE + "/api/v1/documents/extract", { method: "POST", body: fd, headers: authHeaders() });
    const data = await res.json();
    if (!res.ok) throw new ApiError(res.status, data.error ?? "Extraction failed");
    return data as { documents: { id: string; text: string; filename?: string }[] };
  },
  note: (id: string, text: string, kind: NoteKind) => request<Report>("POST", `/api/v1/reports/${id}/commentary`, { text, kind }),
  approveStandalone: (id: string, note: string) =>
    request<Report>("POST", `/api/v1/reports/${id}/standalone-approval`, { acknowledge_not_validated: true, note }),
  evidence: (id: string) => request<any>("GET", `/api/v1/evidence-exports/${id}`),
  searchEvidence: (body: { query: string; mode?: "keyword" | "semantic" | "hybrid"; case_id?: string; document_id?: string; period?: string; k?: number }) =>
    request<{ query: string; mode: string; methods: Record<string, string>; hits: EvidenceHit[] }>("GET", `/api/v1/evidence/search?${q(body)}`),
  stressDefaults: () => request<StressScenario[]>("GET", "/api/v1/stress-tests/defaults"),
  stress: (report_id: string, scenarios: StressScenario[]) => request<any>("POST", "/api/v1/stress-tests", { report_id, scenarios }),
  audit: (f: { type?: string; case_id?: string; limit?: number; offset?: number }) => request<{ total: number; events: any[] }>("GET", `/api/v1/audit?${q(f)}`),
  validatorStatus: () => request<any>("GET", "/api/v1/validation/status"),
  topology: () => request<{ nodes: any[]; edges: any[] }>("GET", "/api/v1/workflow/topology"),
  policies: () => request<any[]>("GET", "/api/v1/policies"),
  // LangGraph case workflows (v2)
  caseStatus: (tid: string) => request<any>("GET", `/api/v2/cases/${tid}`),
  caseHistory: (tid: string) => request<any[]>("GET", `/api/v2/cases/${tid}/history`),
  caseReview: (tid: string, body: { action: "approve" | "return"; acknowledge_not_validated?: boolean; reason?: string; acknowledged?: string[] }) =>
    request<any>("POST", `/api/v2/cases/${tid}/review`, body),
  caseCancel: (tid: string) => request<any>("POST", `/api/v2/cases/${tid}/cancel`),
  caseRecover: (tid: string) => request<any>("POST", `/api/v2/cases/${tid}/recover`),
};

export const queryString = q;

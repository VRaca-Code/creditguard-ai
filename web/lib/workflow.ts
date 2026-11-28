// Live workflow state from the LangGraph event stream. Nothing here is simulated: a node is "running" only after
// the server reported its start event and "completed" only after its end event.
export type NodeStatus = "pending" | "running" | "completed" | "failed" | "awaiting review" | "cancelled" | "not performed";

export interface TopologyNode { id: string; label?: string; agent?: string | null }
export interface TopologyEdge { source: string; target: string; label?: string | null; conditional?: boolean }
export interface Topology { nodes: TopologyNode[]; edges: TopologyEdge[] }

export interface LiveState {
  threadId: string | null;
  nodes: Record<string, NodeStatus>;
  timings: Record<string, { start?: number; end?: number }>;
  log: { at: number; text: string; kind: "node" | "status" | "error" | "update" }[];
  status: string | null;
  interrupt: Record<string, unknown> | null;
  reportId: string | null;
  error: string | null;
}

export const initialLive = (): LiveState => ({
  threadId: null, nodes: {}, timings: {}, log: [], status: null, interrupt: null, reportId: null, error: null,
});

type Ev = { event: string; data: any };

/** Pure reducer: the next live state after one server event. */
export function reduceEvent(s: LiveState, { event, data }: Ev, now = Date.now()): LiveState {
  const next: LiveState = { ...s, nodes: { ...s.nodes }, timings: { ...s.timings }, log: [...s.log] };
  if (event === "started") {
    next.threadId = data.thread_id ?? null;
    next.log.push({ at: now, text: `Workflow ${data.thread_id} started`, kind: "status" });
  } else if (event === "node" && data.node) {
    const t = { ...(next.timings[data.node] ?? {}) };
    if (data.phase === "start") {
      next.nodes[data.node] = "running";
      t.start = typeof data.at === "number" ? data.at * 1000 : now;
    } else if (data.phase === "end") {
      next.nodes[data.node] = data.node === "call_uaas" && data.validation === "not_performed"
        ? "not performed" : "completed";
      t.end = typeof data.at === "number" ? data.at * 1000 : now;
    }
    next.timings[data.node] = t;
    next.log.push({ at: now, text: `${data.node} ${data.phase}`, kind: "node" });
  } else if (event === "interrupt") {
    next.interrupt = data;
    next.nodes["human_review"] = "awaiting review";
    next.log.push({ at: now, text: "Waiting for human review", kind: "status" });
  } else if (event === "status") {
    next.status = data.status ?? null;
    next.reportId = data.report_id ?? next.reportId;
    if (data.interrupt) {
      next.interrupt = data.interrupt;
      next.nodes["human_review"] = "awaiting review";
    }
    if (data.status === "cancelled") {
      for (const [k, v] of Object.entries(next.nodes)) if (v === "running") next.nodes[k] = "cancelled";
    }
    next.log.push({ at: now, text: `Status: ${data.status}`, kind: "status" });
  } else if (event === "error") {
    next.error = data.message ?? data.error ?? "workflow error";
    for (const [k, v] of Object.entries(next.nodes)) if (v === "running") next.nodes[k] = "failed";
    next.log.push({ at: now, text: `Error: ${next.error}`, kind: "error" });
  } else {
    next.log.push({ at: now, text: summarise(data), kind: "update" });
  }
  return next;
}

function summarise(data: any): string {
  if (data && typeof data === "object") {
    const keys = Object.keys(data).filter((k) => k !== "type");
    return `update: ${keys.slice(0, 4).join(", ")}${keys.length > 4 ? "…" : ""}`;
  }
  return String(data);
}

export function durationMs(t?: { start?: number; end?: number }): number | null {
  return t?.start != null && t?.end != null ? Math.max(0, t.end - t.start) : null;
}

/** Layered layout for React Flow: breadth-first depth from __start__, rows within a depth. */
export function layout(topo: Topology, colW = 210, rowH = 96): Record<string, { x: number; y: number }> {
  const depth: Record<string, number> = { __start__: 0 };
  const queue = ["__start__"];
  while (queue.length) {
    const n = queue.shift()!;
    for (const e of topo.edges) {
      if (e.source === n && depth[e.target] === undefined) {
        depth[e.target] = depth[n] + 1;
        queue.push(e.target);
      }
    }
  }
  const rows: Record<number, number> = {};
  const pos: Record<string, { x: number; y: number }> = {};
  for (const node of topo.nodes) {
    const d = depth[node.id] ?? Object.keys(rows).length;
    const r = rows[d] ?? 0;
    rows[d] = r + 1;
    pos[node.id] = { x: d * colW, y: r * rowH };
  }
  return pos;
}

/** GET /api/v1/workflow/topology returns edge triples [source, target, label]; nodes are their endpoints. */
export function toTopology(raw: { case_workflow_edges: [string, string, string][];
                                  agent_nodes?: Record<string, string> | string[] }): Topology {
  const ids: string[] = [];
  for (const [a, b] of raw.case_workflow_edges) for (const n of [a, b]) if (!ids.includes(n)) ids.push(n);
  // agent_nodes maps a workflow node to the UAAS agent id it runs as (older servers sent a list of node ids)
  const agents: Record<string, string> = Array.isArray(raw.agent_nodes)
    ? Object.fromEntries(raw.agent_nodes.map((n) => [n, n])) : (raw.agent_nodes ?? {});
  return {
    nodes: ids.map((id) => ({ id, agent: agents[id] ?? null })),
    edges: raw.case_workflow_edges.map(([source, target, label]) => ({
      source, target, label: label === "always" ? null : label, conditional: label !== "always",
    })),
  };
}

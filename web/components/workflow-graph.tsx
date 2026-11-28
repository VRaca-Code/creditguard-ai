"use client";
// The actual LangGraph topology (GET /api/v1/workflow/topology), laid out with React Flow. Node colours come only
// from server events (lib/workflow.ts): nothing is animated or advanced on a timer.
import { Background, Controls, MarkerType, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMemo } from "react";
import { layout, type NodeStatus, type Topology } from "@/lib/workflow";
import { words } from "@/lib/format";

const STYLE: Record<NodeStatus | "idle", string> = {
  idle: "#ffffff", pending: "#ffffff", running: "#e8f0fa", completed: "#eef1f5", failed: "#fbecea",
  "awaiting review": "#fff1d6", cancelled: "#f3f4f6", "not performed": "#ffffff",
};
const BORDER: Record<NodeStatus | "idle", string> = {
  idle: "#d3d9e0", pending: "#d3d9e0", running: "#1d4e89", completed: "#566272", failed: "#b3261e",
  "awaiting review": "#a15c00", cancelled: "#8592a3", "not performed": "#8592a3",
};

export function WorkflowGraph({ topology, status, onSelect, selected }: {
  topology: Topology; status: Record<string, NodeStatus>; onSelect?: (id: string) => void; selected?: string | null;
}) {
  const { nodes, edges } = useMemo(() => {
    const pos = layout(topology);
    const nodes: Node[] = topology.nodes.map((n) => {
      const st = (status[n.id] ?? "idle") as NodeStatus | "idle";
      const label = n.id === "call_uaas" ? "independent validation" : n.id === "__start__" ? "start" : n.id === "__end__" ? "end" : words(n.id);
      return {
        id: n.id, position: pos[n.id] ?? { x: 0, y: 0 },
        data: { label: `${label}${st !== "idle" ? `\n${st}` : ""}` },
        style: { background: STYLE[st], border: `${n.id === selected ? 2 : 1}px ${st === "not performed" ? "dashed" : "solid"} ${BORDER[st]}`,
                 borderRadius: 6, fontSize: 12, width: 170, whiteSpace: "pre-line", color: "#1f2a37" },
        ariaLabel: `${label}: ${st}`,
      };
    });
    const edges: Edge[] = topology.edges.map((e, i) => ({
      id: `${e.source}-${e.target}-${i}`, source: e.source, target: e.target, label: e.label ?? undefined,
      animated: status[e.source] === "running", markerEnd: { type: MarkerType.ArrowClosed },
      style: { stroke: e.conditional ? "#8592a3" : "#566272", strokeDasharray: e.conditional ? "4 3" : undefined },
      labelStyle: { fontSize: 10, fill: "#566272" },
    }));
    return { nodes, edges };
  }, [topology, status, selected]);
  return (
    <div className="h-[460px] rounded-[var(--radius-card)] border border-rule bg-sheet" aria-label="Workflow graph">
      <ReactFlow nodes={nodes} edges={edges} fitView nodesDraggable={false} nodesConnectable={false}
        onNodeClick={(_, n) => onSelect?.(n.id)} proOptions={{ hideAttribution: true }}>
        <Background gap={16} color="#e7ebef" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}

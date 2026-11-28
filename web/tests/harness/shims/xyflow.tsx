export const MarkerType = { ArrowClosed: "arrowclosed" };
export const Background = () => null;
export const Controls = () => null;
export function ReactFlow({ nodes, edges, onNodeClick }: any) {
  return (
    <div data-testid="flow" data-edges={edges.length}>
      {nodes.map((n: any) => (
        <button key={n.id} data-node={n.id} aria-label={n.ariaLabel} onClick={(e) => onNodeClick?.(e, n)}>{n.data.label}</button>
      ))}
    </div>
  );
}

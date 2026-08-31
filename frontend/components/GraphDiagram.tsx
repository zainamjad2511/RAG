import type { NodeEvent } from "@/lib/types";

// Mirrors app/graph/build_graph.py's build_graph() exactly - every node
// and every conditional edge that function registers. This is the *only*
// place that topology is duplicated outside Python; if build_graph.py's
// routing ever changes, this needs a matching edit.
const NODES = [
  { id: "query_rewriter", label: "Query Rewriter", x: 60, y: 20, w: 180, h: 44 },
  { id: "orchestrator", label: "Orchestrator", x: 60, y: 110, w: 180, h: 44 },
  { id: "retrieve", label: "Retrieve", x: 60, y: 220, w: 180, h: 44 },
  { id: "rerank", label: "Rerank", x: 60, y: 300, w: 180, h: 44 },
  { id: "evaluator", label: "Evaluator", x: 60, y: 380, w: 180, h: 44 },
  { id: "increment_retry", label: "Increment Retry", x: 460, y: 220, w: 180, h: 44 },
  { id: "generator", label: "Generator", x: 460, y: 380, w: 180, h: 44 },
  { id: "fallback", label: "Fallback", x: 460, y: 460, w: 180, h: 44 },
] as const;

interface StaticEdge {
  from: string;
  to: string;
  label: string;
  path: string;
  labelPos: [number, number];
}

const EDGES: StaticEdge[] = [
  { from: "query_rewriter", to: "orchestrator", label: "first pass", path: "M150,64 L150,110", labelPos: [158, 90] },
  {
    from: "query_rewriter",
    to: "retrieve",
    label: "retrying",
    path: "M60,42 C20,42 20,242 60,242",
    labelPos: [8, 142],
  },
  { from: "orchestrator", to: "retrieve", label: "needs docs", path: "M150,154 L150,220", labelPos: [158, 190] },
  {
    from: "orchestrator",
    to: "generator",
    label: "conversational (skip retrieval)",
    path: "M240,132 C380,132 340,402 460,402",
    labelPos: [330, 160],
  },
  { from: "retrieve", to: "rerank", label: "", path: "M150,264 L150,300", labelPos: [0, 0] },
  { from: "rerank", to: "evaluator", label: "", path: "M150,344 L150,380", labelPos: [0, 0] },
  {
    from: "evaluator",
    to: "generator",
    label: "sufficient",
    path: "M240,402 L460,402",
    labelPos: [305, 393],
  },
  {
    from: "evaluator",
    to: "increment_retry",
    label: "insufficient, retries left",
    path: "M240,390 C350,390 350,264 460,264",
    labelPos: [345, 320],
  },
  {
    from: "increment_retry",
    to: "query_rewriter",
    label: "loop back",
    path: "M550,220 C650,220 650,42 240,42",
    labelPos: [620, 130],
  },
  {
    from: "evaluator",
    to: "fallback",
    label: "insufficient, no retries left",
    path: "M240,414 C350,414 350,482 460,482",
    labelPos: [345, 450],
  },
];

// Virtual - both generator and fallback terminate the graph (edge to END
// in build_graph.py); drawn as a short arrow rather than a real node.
const TERMINALS: { from: "generator" | "fallback"; path: string }[] = [
  { from: "generator", path: "M550,424 L550,460" },
  { from: "fallback", path: "M550,504 L550,532" },
];

function edgeKey(from: string, to: string) {
  return `${from}->${to}`;
}

export function GraphDiagram({ events }: { events: NodeEvent[] }) {
  const sequence = events.map((e) => e.node);
  const executedOrders = new Map<string, number[]>();
  sequence.forEach((node, i) => {
    const list = executedOrders.get(node) ?? [];
    list.push(i + 1);
    executedOrders.set(node, list);
  });

  const takenEdges = new Set<string>();
  for (let i = 0; i < sequence.length - 1; i++) {
    takenEdges.add(edgeKey(sequence[i], sequence[i + 1]));
  }
  const lastNode = sequence[sequence.length - 1];
  const terminalTaken = lastNode === "generator" || lastNode === "fallback" ? lastNode : null;

  return (
    <div className="graph-diagram">
      <svg viewBox="0 0 700 560" fill="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <marker id="arrow-on" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 Z" fill="var(--accent)" />
          </marker>
          <marker id="arrow-off" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 Z" fill="var(--border-strong)" />
          </marker>
        </defs>

        {EDGES.map((edge) => {
          const on = takenEdges.has(edgeKey(edge.from, edge.to));
          return (
            <g key={edge.from + edge.to}>
              <path
                d={edge.path}
                stroke={on ? "var(--accent)" : "var(--border-strong)"}
                strokeWidth={on ? 2.5 : 1.5}
                strokeDasharray={on ? undefined : "4 4"}
                opacity={on ? 1 : 0.55}
                markerEnd={`url(#${on ? "arrow-on" : "arrow-off"})`}
              />
              {edge.label && (
                <text
                  x={edge.labelPos[0]}
                  y={edge.labelPos[1]}
                  fontSize="10.5"
                  fill={on ? "var(--accent)" : "var(--text-faint)"}
                  fontFamily="var(--font-jbmono)"
                >
                  {edge.label}
                </text>
              )}
            </g>
          );
        })}

        {TERMINALS.map((t) => {
          const on = terminalTaken === t.from;
          return (
            <path
              key={t.from}
              d={t.path}
              stroke={on ? "var(--accent)" : "var(--border-strong)"}
              strokeWidth={on ? 2.5 : 1.5}
              strokeDasharray={on ? undefined : "4 4"}
              opacity={on ? 1 : 0.55}
              markerEnd={`url(#${on ? "arrow-on" : "arrow-off"})`}
            />
          );
        })}
        <text x="530" y="480" fontSize="10.5" fill="var(--text-faint)" fontFamily="var(--font-jbmono)">END</text>
        <text x="530" y="552" fontSize="10.5" fill="var(--text-faint)" fontFamily="var(--font-jbmono)">END</text>

        {NODES.map((n) => {
          const orders = executedOrders.get(n.id);
          const ran = !!orders;
          return (
            <g key={n.id}>
              <rect
                x={n.x}
                y={n.y}
                width={n.w}
                height={n.h}
                rx={10}
                fill={ran ? "var(--accent-soft)" : "var(--surface)"}
                stroke={ran ? "var(--accent)" : "var(--border-strong)"}
                strokeWidth={ran ? 2 : 1.5}
              />
              <text
                x={n.x + n.w / 2}
                y={n.y + n.h / 2 + 5}
                textAnchor="middle"
                fontSize="13"
                fontWeight={ran ? 600 : 400}
                fill={ran ? "var(--text)" : "var(--text-faint)"}
                fontFamily="var(--font-outfit)"
              >
                {n.label}
              </text>
              {ran && (
                <>
                  <circle cx={n.x + n.w - 4} cy={n.y - 4} r={11} fill="var(--accent)" />
                  <text
                    x={n.x + n.w - 4}
                    y={n.y - 4 + 4}
                    textAnchor="middle"
                    fontSize="10"
                    fontWeight={600}
                    fill="var(--accent-on)"
                    fontFamily="var(--font-jbmono)"
                  >
                    {orders!.join(",")}
                  </text>
                </>
              )}
            </g>
          );
        })}
      </svg>

      <div className="graph-diagram-legend">
        <span><span className="legend-swatch on" /> executed (number = step order)</span>
        <span><span className="legend-swatch" /> possible, not taken this run</span>
      </div>
    </div>
  );
}

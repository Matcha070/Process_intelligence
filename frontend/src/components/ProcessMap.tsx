import dagre from "@dagrejs/dagre";
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMemo, useState } from "react";
import { formatHours, formatNumber } from "../lib/format";
import type { AnalysisResult, Dfg, DfgEdge } from "../types";

const START = "__start__";
const END = "__end__";
const NODE_W = 210;
const NODE_H = 64;

type Metric = "frequency" | "wait";

type ActivityData = {
  name: string;
  label: string | null;
  frequency: number;
  caseCount: number;
  duration: number | null;
  selfLoops: number;
  intensity: number; // 0..1 relative frequency
  kind: "activity" | "start" | "end";
};

function ActivityNode({ data }: NodeProps<Node<ActivityData>>) {
  if (data.kind !== "activity") {
    return (
      <div className={`pm-terminal pm-${data.kind}`} title={data.name}>
        <Handle type="target" position={Position.Top} />
        {data.kind === "start" ? "▶" : "■"}
        <Handle type="source" position={Position.Bottom} />
      </div>
    );
  }
  const bg = `rgba(37, 99, 235, ${0.08 + data.intensity * 0.55})`;
  return (
    <div
      className="pm-node"
      style={{ background: bg, color: data.intensity > 0.6 ? "#fff" : undefined }}
      title={`${data.name}\nเกิด ${data.frequency} ครั้ง ใน ${data.caseCount} เคส${
        data.duration != null ? `\nเวลาทำงาน (median) ${formatHours(data.duration)}` : ""
      }`}
    >
      <Handle type="target" position={Position.Top} />
      <div className="pm-node-name">{data.name}</div>
      {data.label && <div className="pm-node-label">{data.label}</div>}
      <div className="pm-node-stats">
        {formatNumber(data.frequency)}
        {data.selfLoops > 0 && <span title="ทำซ้ำต่อเนื่อง (self-loop)"> · ↻ {data.selfLoops}</span>}
      </div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}

const nodeTypes = { activity: ActivityNode };

// Fixed-size arrow heads; the default scales with the stroke width.
const arrow = (color: string) => ({
  type: MarkerType.ArrowClosed,
  color,
  width: 16,
  height: 16,
  markerUnits: "userSpaceOnUse",
});

function layout(nodes: Node<ActivityData>[], edges: Edge[]): Node<ActivityData>[] {
  const g = new dagre.graphlib.Graph();
  g.setGraph({ rankdir: "TB", nodesep: 50, ranksep: 70 });
  g.setDefaultEdgeLabel(() => ({}));
  for (const n of nodes) {
    const terminal = n.data.kind !== "activity";
    g.setNode(n.id, { width: terminal ? 36 : NODE_W, height: terminal ? 36 : NODE_H });
  }
  for (const e of edges) g.setEdge(e.source, e.target);
  dagre.layout(g);
  return nodes.map((n) => {
    const p = g.node(n.id);
    return { ...n, position: { x: p.x - p.width / 2, y: p.y - p.height / 2 } };
  });
}

interface Props {
  result: AnalysisResult<Dfg>;
  labels: Record<string, string | null>;
}

export function ProcessMap({ result, labels }: Props) {
  const dfg = result.value;
  const [metric, setMetric] = useState<Metric>("frequency");
  // Show paths whose frequency is at least this share of the most frequent path.
  const [pathPct, setPathPct] = useState(5);

  const { nodes, edges, shownEdges } = useMemo(() => {
    const realEdges = dfg.edges.filter((e) => e.source !== e.target);
    const maxEdge = Math.max(1, ...realEdges.map((e) => e.frequency));
    const minFreq = Math.ceil((pathPct / 100) * maxEdge);
    const kept = realEdges.filter((e) => e.frequency >= minFreq);
    const active = new Set(kept.flatMap((e) => [e.source, e.target]));
    const maxNode = Math.max(1, ...dfg.nodes.map((n) => n.frequency));
    const visible = dfg.nodes.filter(
      (n) => active.has(n.activity) || n.frequency >= minFreq,
    );
    const selfLoops = new Map(
      dfg.edges.filter((e) => e.source === e.target).map((e) => [e.source, e.frequency]),
    );
    const maxWait = Math.max(0.001, ...kept.map((e) => e.median_wait_hours ?? 0));

    const flowNodes: Node<ActivityData>[] = visible.map((n) => ({
      id: n.activity,
      type: "activity",
      position: { x: 0, y: 0 },
      data: {
        name: n.activity,
        label: labels[n.activity] ?? null,
        frequency: n.frequency,
        caseCount: n.case_count,
        duration: n.median_duration_hours,
        selfLoops: selfLoops.get(n.activity) ?? 0,
        intensity: n.frequency / maxNode,
        kind: "activity",
      },
    }));
    const terminal = (id: string, kind: "start" | "end"): Node<ActivityData> => ({
      id,
      type: "activity",
      position: { x: 0, y: 0 },
      data: {
        name: kind === "start" ? "เริ่มต้น" : "สิ้นสุด",
        label: null,
        frequency: 0,
        caseCount: 0,
        duration: null,
        selfLoops: 0,
        intensity: 0,
        kind,
      },
    });
    flowNodes.push(terminal(START, "start"), terminal(END, "end"));

    const width = (f: number) => 1 + 6 * Math.sqrt(f / maxEdge);
    const edgeStyle = (e: DfgEdge) => {
      if (metric === "wait") {
        const t = (e.median_wait_hours ?? 0) / maxWait;
        return { stroke: `rgb(${Math.round(120 + 135 * t)}, ${Math.round(120 - 80 * t)}, ${Math.round(140 - 100 * t)})`, strokeWidth: 1.5 + 5 * t };
      }
      return { stroke: "#475569", strokeWidth: width(e.frequency) };
    };
    const flowEdges: Edge[] = kept.map((e) => ({
      id: `${e.source}->${e.target}`,
      source: e.source,
      target: e.target,
      label:
        metric === "frequency"
          ? formatNumber(e.frequency)
          : formatHours(e.median_wait_hours),
      style: edgeStyle(e),
      markerEnd: arrow(edgeStyle(e).stroke),
      labelBgPadding: [4, 2],
      labelBgBorderRadius: 4,
      labelStyle: { fontSize: 11 },
    }));
    const visibleIds = new Set(visible.map((n) => n.activity));
    for (const n of dfg.nodes) {
      if (!visibleIds.has(n.activity)) continue;
      if (n.start_count >= minFreq || (n.start_count > 0 && pathPct === 0)) {
        flowEdges.push({
          id: `${START}->${n.activity}`,
          source: START,
          target: n.activity,
          label: formatNumber(n.start_count),
          style: { stroke: "#16a34a", strokeDasharray: "4 3", strokeWidth: width(n.start_count) },
          markerEnd: arrow("#16a34a"),
        });
      }
      if (n.end_count >= minFreq || (n.end_count > 0 && pathPct === 0)) {
        flowEdges.push({
          id: `${n.activity}->${END}`,
          source: n.activity,
          target: END,
          label: formatNumber(n.end_count),
          style: { stroke: "#b91c1c", strokeDasharray: "4 3", strokeWidth: width(n.end_count) },
          markerEnd: arrow("#b91c1c"),
        });
      }
    }
    return { nodes: layout(flowNodes, flowEdges), edges: flowEdges, shownEdges: kept.length };
  }, [dfg, labels, metric, pathPct]);

  return (
    <div className="pm-wrap">
      <div className="pm-toolbar">
        <label>
          แสดงเส้นทางที่มีความถี่ ≥ {pathPct}% ของเส้นทางหลัก
          <input
            type="range"
            min={0}
            max={100}
            step={1}
            value={pathPct}
            onChange={(e) => setPathPct(Number(e.target.value))}
          />
        </label>
        <div className="pm-metric">
          <button
            className={metric === "frequency" ? "active" : ""}
            onClick={() => setMetric("frequency")}
          >
            ความถี่
          </button>
          <button className={metric === "wait" ? "active" : ""} onClick={() => setMetric("wait")}>
            เวลารอ (median)
          </button>
        </div>
        <span className="muted">
          {shownEdges} / {dfg.edges.filter((e) => e.source !== e.target).length} เส้นทาง ·{" "}
          {formatNumber(result.n_cases)} เคส
        </span>
      </div>
      <div className="pm-canvas">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          minZoom={0.1}
          nodesConnectable={false}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={24} />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
    </div>
  );
}

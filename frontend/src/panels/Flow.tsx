// "Cómo fluye la información (EN VIVO)": the data sources, the layers they feed, the
// data engine and the path of one decision, each node with what it last did.
import "@xyflow/react/dist/style.css";
import { Background, Handle, Position as Side, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { useMemo, useState } from "react";
import type { Flow } from "../api";
import * as f from "../format";
import { Button, Panel } from "../components/ui";

interface NodeData extends Record<string, unknown> {
  label: string;
  status: string;
  detail: string;
  kind: "source" | "layer" | "engine" | "step";
  raw: unknown;
}
type FlowNode = Node<NodeData, "box">;

const STATUS: Record<string, { dot: string; text: string }> = {
  ok: { dot: "bg-gain", text: "funcionando" },
  NORMAL: { dot: "bg-gain", text: "funcionando" },
  slow: { dot: "bg-warn", text: "lenta" },
  stale: { dot: "bg-loss", text: "datos viejos" },
  error: { dot: "bg-loss", text: "con error" },
  PRECAUCION: { dot: "bg-warn", text: "precaución" },
  not_configured: { dot: "bg-muted", text: "sin configurar" },
  unknown: { dot: "bg-muted", text: "sin consultas todavía" },
  step: { dot: "bg-accent", text: "" },
};
const RECENT_MS = 20 * 60 * 1000;
const W = 196;
const ROW = 62;

function Box({ data }: NodeProps<FlowNode>) {
  const status = STATUS[data.status] ?? STATUS.unknown;
  return (
    <div
      className={`w-[188px] cursor-pointer rounded-lg border px-2.5 py-1.5 text-left shadow-sm ${data.kind === "step" ? "border-accent/50 bg-accent-soft/60" : data.kind === "engine" ? "border-accent/60 bg-raised" : "border-line bg-panel"}`}
    >
      <Handle type="target" position={Side.Left} className="!size-1.5 !border-0 !bg-line" />
      <Handle type="target" id="top" position={Side.Top} className="!size-1.5 !border-0 !bg-line" />
      <div className="flex items-center gap-1.5">
        <span className={`inline-block size-2 shrink-0 rounded-full ${status.dot}`} />
        <span className="truncate text-[13px] font-semibold text-text">{data.label}</span>
      </div>
      <div className="num truncate text-[11px] text-soft">{data.detail}</div>
      <Handle type="source" position={Side.Right} className="!size-1.5 !border-0 !bg-line" />
      <Handle type="source" id="bottom" position={Side.Bottom} className="!size-1.5 !border-0 !bg-line" />
    </div>
  );
}

const nodeTypes = { box: Box };

function sourceDetail(latency: number | null, updated: string | null, status: string): string {
  const parts = [];
  if (latency != null) parts.push(`${latency} ms`);
  parts.push(updated ? f.agoLabel(updated) : (STATUS[status] ?? STATUS.unknown).text);
  return parts.join(" · ");
}

function recent(iso: string | null | undefined): boolean {
  return !!iso && Date.now() - new Date(iso).getTime() < RECENT_MS;
}

function build(flow: Flow, market: string): { nodes: FlowNode[]; edges: Edge[] } {
  const nodes: FlowNode[] = [];
  const edges: Edge[] = [];
  const sourceY = (index: number) => index * ROW + (7 - flow.sources.length) * (ROW / 2);
  flow.sources.forEach((source, index) => {
    nodes.push({
      id: `s-${source.id}`,
      type: "box",
      position: { x: 0, y: sourceY(index) },
      data: { label: source.label, status: source.status, detail: sourceDetail(source.latency_ms, source.updated_at, source.status), kind: "source", raw: source },
    });
  });
  flow.layers.forEach((layer, index) => {
    nodes.push({
      id: `l-${layer.id}`,
      type: "box",
      position: { x: W + 50, y: index * ROW },
      data: { label: layer.label, status: layer.status, detail: sourceDetail(layer.latency_ms, layer.updated_at, layer.status), kind: "layer", raw: layer },
    });
    for (const source of layer.sources) {
      const origin = flow.sources.find((item) => item.id === source);
      if (!origin) continue;
      edges.push({ id: `e-${source}-${layer.id}`, source: `s-${source}`, target: `l-${layer.id}`, animated: recent(origin.updated_at), style: { stroke: "#2c4068" } });
    }
    edges.push({ id: `e-${layer.id}-motor`, source: `l-${layer.id}`, target: "motor", animated: recent(layer.updated_at), style: { stroke: "#2c4068" } });
  });
  nodes.push({
    id: "motor",
    type: "box",
    position: { x: 2 * (W + 50), y: 3 * ROW },
    data: { label: flow.engine.label, status: flow.engine.status, detail: "normaliza y descarta datos viejos", kind: "engine", raw: flow.engine },
  });
  const pipelineY = 7 * ROW + 40;
  const live = market === "open" || recent(flow.plan_published_at);
  flow.pipeline.forEach((step, index) => {
    nodes.push({
      id: `p-${step.id}`,
      type: "box",
      position: { x: index * (W + 14) - 110, y: pipelineY },
      data: { label: step.label, status: "step", detail: step.detail, kind: "step", raw: step },
    });
    if (index === 0) {
      edges.push({ id: "e-motor-pipeline", source: "motor", sourceHandle: "bottom", target: `p-${step.id}`, targetHandle: "top", animated: live, style: { stroke: "#2c4068" } });
    } else {
      edges.push({ id: `e-p-${index}`, source: `p-${flow.pipeline[index - 1].id}`, target: `p-${step.id}`, animated: live, style: { stroke: "#2c4068" } });
    }
  });
  return { nodes, edges };
}

export default function FlowPanel({ flow, market }: { flow: Flow; market: string }) {
  const { nodes, edges } = useMemo(() => build(flow, market), [flow, market]);
  const [selected, setSelected] = useState<NodeData | null>(null);
  return (
    <Panel
      id="flujo"
      title="Cómo fluye la información"
      hint="Fuentes → capas → motor de datos → recorrido de una decisión. Las líneas se animan cuando pasan datos. Toca un nodo para ver su detalle."
      aside={<span className="flex items-center gap-1.5"><span className="inline-block size-2 rounded-full bg-gain" /> EN VIVO</span>}
    >
      <div className="relative">
        <div className="h-[360px] overflow-hidden rounded-xl border border-line-soft bg-deep/70 sm:h-[460px]">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            colorMode="dark"
            fitView
            fitViewOptions={{ padding: 0.08 }}
            nodesDraggable={false}
            nodesConnectable={false}
            panOnDrag={false}
            zoomOnScroll={false}
            zoomOnPinch={false}
            zoomOnDoubleClick={false}
            preventScrolling={false}
            proOptions={{ hideAttribution: true }}
            onNodeClick={(_, node) => setSelected((node as FlowNode).data)}
          >
            <Background color="#1a2742" gap={22} />
          </ReactFlow>
        </div>
        {selected ? (
          <aside className="absolute inset-y-0 right-0 z-10 w-full max-w-sm overflow-y-auto rounded-xl border border-line bg-panel p-4 shadow-2xl sm:w-96" aria-label={`Detalle de ${selected.label}`}>
            <div className="flex items-center justify-between">
              <h3 className="text-[15px] font-semibold">{selected.label}</h3>
              <Button variant="quiet" onClick={() => setSelected(null)}>
                Cerrar
              </Button>
            </div>
            <table className="mt-2 w-full text-[13px]">
              <tbody>
                {Object.entries(selected.raw as Record<string, unknown>).map(([key, value]) =>
                  typeof value === "object" && value !== null ? null : (
                    <tr key={key} className="border-b border-line-soft">
                      <th className="py-1 pr-3 text-left font-normal text-muted">{key}</th>
                      <td className="num py-1 text-text">{value == null ? "—" : String(value)}</td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
            <details className="mt-3">
              <summary className="cursor-pointer text-[13px] text-soft">JSON crudo</summary>
              <pre className="num mt-2 max-h-64 overflow-auto rounded-lg bg-deep p-2 text-[11px] text-soft">{JSON.stringify(selected.raw, null, 2)}</pre>
            </details>
          </aside>
        ) : null}
      </div>
    </Panel>
  );
}

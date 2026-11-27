import { useEffect, useMemo, useRef, useState } from "react";
import {
  Background, BaseEdge, Controls, Handle, MarkerType, MiniMap, PanOnScrollMode, Position, ReactFlow,
  getSmoothStepPath, useEdgesState, useNodesState, useReactFlow,
  type Edge, type EdgeProps, type Node, type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { api } from "../api";
import type { Graph, RepoRef, ServiceDetail } from "../types";
import { NeedRepo } from "./NeedRepo";

const TYPES = ["frontend", "web", "internal_api", "external_api", "backend", "database", "integration", "api_gateway", "queue", "repository"];

function ServiceNode({ data, selected }: NodeProps) {
  const item = data as { name: string; kind: string; stack: string; health: string };
  return (
    <div className={`node kind-${item.kind}${selected ? " is-selected" : ""}`}>
      <Handle type="target" position={Position.Left} />
      <strong>{item.name}</strong>
      <small>{item.kind.replaceAll("_", " ")}</small>
      {item.stack ? <small>{item.stack}</small> : null}
      {item.health !== "unknown" ? <small className={`health-${item.health}`}>{item.health}</small> : null}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

function FlowEdge({
  id, sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition,
  data, label, labelStyle, labelBgStyle, labelBgPadding, labelBgBorderRadius, style, markerEnd,
}: EdgeProps) {
  const lane = Number((data as { lane?: number } | undefined)?.lane ?? 0);
  const shift = lane * 12;
  const [path, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY: sourceY + shift,
    sourcePosition,
    targetX,
    targetY: targetY + shift,
    targetPosition,
    borderRadius: 16,
    offset: 22 + Math.abs(lane) * 10,
  });
  return (
    <BaseEdge
      id={id}
      path={path}
      labelX={labelX}
      labelY={labelY}
      label={label}
      labelStyle={labelStyle}
      labelBgStyle={labelBgStyle}
      labelBgPadding={labelBgPadding}
      labelBgBorderRadius={labelBgBorderRadius}
      style={style}
      markerEnd={markerEnd}
      interactionWidth={22}
    />
  );
}

const nodeTypes = { service: ServiceNode };
const edgeTypes = { flow: FlowEdge };

function useColorMode(): "light" | "dark" {
  const [mode, setMode] = useState<"light" | "dark">(document.documentElement.dataset.theme === "light" ? "light" : "dark");
  useEffect(() => {
    const root = document.documentElement;
    const observer = new MutationObserver(() => setMode(root.dataset.theme === "light" ? "light" : "dark"));
    observer.observe(root, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);
  return mode;
}

const KIND_COLOR: Record<string, string> = {
  frontend: "#38bdf8",
  web: "#38bdf8",
  backend: "#14b8a6",
  internal_api: "#14b8a6",
  api_gateway: "#14b8a6",
  database: "#f4a261",
  integration: "#7c5cff",
  external_api: "#f472b6",
  repository: "#e879f9",
  queue: "#f5c542",
};

const LEGEND: [string, string][] = [
  ["frontend", "Frontend"],
  ["backend", "Backend / API"],
  ["database", "Databases"],
  ["integration", "Webhooks"],
  ["repository", "Repository"],
  ["external_api", "External"],
  ["queue", "Queues"],
];

function nodeColor(kind: string) {
  return KIND_COLOR[kind] || "#9aabba";
}

const CLIENTS = new Set(["frontend", "web"]);
const SERVICES = new Set(["backend", "internal_api", "external_api", "api_gateway"]);

function flowName(sourceKind: string, targetKind: string) {
  const sourceService = SERVICES.has(sourceKind);
  const targetService = SERVICES.has(targetKind);
  if (targetKind === "database") return "read";
  if (targetKind === "queue" || targetKind === "integration") return "send";
  if (sourceKind === "queue" || sourceKind === "integration") return "receive";
  if (CLIENTS.has(sourceKind) && targetService) return "request";
  if (sourceService && CLIENTS.has(targetKind)) return "response";
  if (targetKind === "external_api") return "request";
  return "call";
}

function place(index: number, count: number) {
  const columns = Math.max(4, Math.ceil(Math.sqrt(count * 1.8)));
  return { x: (index % columns) * 190, y: Math.floor(index / columns) * 96 };
}

function Fit({ token }: { token: string }) {
  const { fitView } = useReactFlow();
  useEffect(() => {
    const frame = requestAnimationFrame(() => fitView({ padding: 0.08, duration: 180 }));
    return () => cancelAnimationFrame(frame);
  }, [token, fitView]);
  return null;
}

export function Architecture({ repository }: { repository: RepoRef | null }) {
  const [graph, setGraph] = useState<Graph | null>(null);
  const [query, setQuery] = useState("");
  const [types, setTypes] = useState<string[]>([]);
  const [selected, setSelected] = useState<ServiceDetail | null>(null);
  const [error, setError] = useState("");
  const colorMode = useColorMode();
  const pick = useRef(0);

  useEffect(() => {
    setSelected(null);
    setGraph(null);
    setError("");
    if (!repository) return;
    api.architecture(repository.id).then(setGraph).catch((err: Error) => setError(err.message));
  }, [repository]);

  const laidOut: Node[] = useMemo(() => {
    if (!graph) return [];
    const needle = query.trim().toLowerCase();
    const shown = graph.nodes
      .filter((node) => types.length === 0 || types.includes(node.service_type))
      .filter((node) => !needle || node.name.toLowerCase().includes(needle));
    return shown.map((node, index) => ({
      id: node.id,
      type: "service",
      position: place(index, shown.length),
      data: { name: node.name, kind: node.service_type, stack: node.tech_stack, health: node.health_status },
    }));
  }, [graph, query, types]);

  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const visible = new Set(laidOut.map((node) => node.id));
  const kindById = new Map((graph?.nodes || []).map((node) => [node.id, node.service_type]));
  const fitToken = useMemo(() => laidOut.map((node) => node.id).join("|"), [laidOut]);
  const drawn: Edge[] = useMemo(() => {
    const filtered = (graph?.edges || []).filter((edge) => visible.has(edge.source) && visible.has(edge.target));
    const rowOf = new Map(laidOut.map((node) => [node.id, Math.round(node.position.y / 48)]));
    const buckets = new Map<number, string[]>();
    for (const edge of filtered) {
      const row = rowOf.get(edge.source) ?? 0;
      const bucket = buckets.get(row) || [];
      bucket.push(edge.id);
      buckets.set(row, bucket);
    }
    const laneOf = new Map<string, number>();
    for (const ids of buckets.values()) {
      ids.forEach((id, index) => laneOf.set(id, index - (ids.length - 1) / 2));
    }
    return filtered.map((edge) => {
      const stroke = nodeColor(kindById.get(edge.target) || "");
      const name = flowName(kindById.get(edge.source) || "", kindById.get(edge.target) || "");
      return {
        id: edge.id,
        source: edge.source,
        target: edge.target,
        label: name,
        type: "flow",
        zIndex: 1,
        data: { lane: laneOf.get(edge.id) || 0 },
        style: { stroke, strokeWidth: 2.5 },
        labelStyle: { fill: stroke, fontSize: 11, fontWeight: 700 },
        labelBgStyle: { fill: colorMode === "dark" ? "#12181f" : "#ffffff", fillOpacity: 0.94 },
        labelBgPadding: [6, 3] as [number, number],
        labelBgBorderRadius: 6,
        markerEnd: { type: MarkerType.ArrowClosed, color: stroke, width: 18, height: 18 },
      };
    });
  }, [graph, colorMode, laidOut]);

  useEffect(() => { setNodes(laidOut); }, [laidOut, setNodes]);
  useEffect(() => { setEdges(drawn); }, [drawn, setEdges]);

  if (!repository) return <NeedRepo />;
  if (error) return <p className="banner">{error}</p>;
  if (!graph) return <p className="note">Loading the map.</p>;
  if (!graph.connected) return <section className="card"><h1>Production is not connected</h1><p>The map stays empty until a read-only production source is configured.</p></section>;

  const byId = new Map(graph.nodes.map((node) => [node.id, node.name]));

  function openService(node: Node) {
    const item = node.data as { name: string; kind: string; stack: string; health: string };
    const ticket = ++pick.current;
    setSelected({
      id: node.id,
      name: item.name,
      description: "",
      service_type: item.kind,
      environment_id: "",
      technical_owner: "",
      base_url: "",
      tech_stack: item.stack,
      version: "",
      health_status: item.health,
      health_source: "",
      ownership_source: "",
      sample: false,
      team: null,
      repository: graph?.repository ? { id: graph.repository.id, name: graph.repository.name, url: graph.repository.url } : null,
      endpoints: [],
      health_checks: [],
      upstream: [],
      downstream: [],
      deployments: [],
      incidents: [],
    });
    api.service(node.id).then((detail) => {
      if (ticket === pick.current) setSelected(detail);
    }).catch((err: Error) => {
      if (ticket === pick.current) setError(err.message);
    });
  }

  return (
    <section>
      <div className="row">
        <h1>Architecture</h1>
        <input placeholder="Search components" value={query} onChange={(event) => setQuery(event.target.value)} />
      </div>
      {graph.repository ? <p className="sample">Architecture read from {graph.repository.name}. Health stays unchecked until a live probe runs.</p> : null}
      <ul className="legend">
        {LEGEND.map(([kind, label]) => (
          <li key={kind}><i className={`swatch kind-${kind}`} />{label}</li>
        ))}
      </ul>
      <div className="filters">
        {TYPES.map((kind) => (
          <button key={kind} type="button" className={`kind-${kind}${types.includes(kind) ? " on" : ""}`} onClick={() => setTypes((current) => current.includes(kind) ? current.filter((item) => item !== kind) : [...current, kind])}>{kind.replaceAll("_", " ")}</button>
        ))}
      </div>
      <div className="split">
        <div className="canvas">
          <ReactFlow
            colorMode={colorMode}
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            fitView
            minZoom={0.05}
            maxZoom={1.6}
            nodesDraggable
            nodesConnectable={false}
            elementsSelectable
            panOnDrag
            panOnScroll
            panOnScrollMode={PanOnScrollMode.Free}
            zoomOnScroll
            zoomOnPinch
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            elevateEdgesOnSelect
            onNodeClick={(_, node) => openService(node)}
          >
            <Fit token={fitToken} />
            <Background />
            <Controls position="bottom-left" showInteractive={false} />
            <MiniMap
              position="bottom-right"
              pannable
              zoomable
              style={{ width: 168, height: 112 }}
              bgColor={colorMode === "dark" ? "#1a2129" : "#ffffff"}
              maskColor={colorMode === "dark" ? "rgba(8, 12, 16, 0.55)" : "rgba(244, 246, 248, 0.65)"}
              nodeColor={(node) => nodeColor(String((node.data as { kind?: string }).kind || ""))}
            />
          </ReactFlow>
        </div>
        <Detail service={selected} typeOf={(id) => kindById.get(id) || ""} />
      </div>
      <div className="card">
        <h2>Connections</h2>
        <ul className="links">
          {graph.edges.map((edge) => (
            <li key={edge.id}><span>{byId.get(edge.source)}</span> → <span>{byId.get(edge.target)}</span> <em>{flowName(kindById.get(edge.source) || "", kindById.get(edge.target) || "")}</em></li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function Detail({ service, typeOf }: { service: ServiceDetail | null; typeOf: (id: string) => string }) {
  if (!service) return <aside className="drawer"><h2>Component</h2><p className="note">Click a box, then drag it. The panel shows that service.</p></aside>;
  const type = service.service_type.replaceAll("_", " ");
  const calls = service.downstream.map((item) => `${flowName(service.service_type, typeOf(item.id))} ${item.name}`);
  const called = service.upstream.map((item) => `${flowName(typeOf(item.id), service.service_type)} from ${item.name}`);
  const own = `${service.name} is a ${type} using ${service.tech_stack || "a stack that was not recorded"}. Outgoing: ${calls.length ? calls.join(", ") : "none on this map"}. Incoming: ${called.length ? called.join(", ") : "none on this map"}.`;
  const shared = service.description && !service.description.startsWith(service.name);
  return (
    <aside className="drawer">
      <h2>{service.name}</h2>
      <p className={`pill kind-${service.service_type}`}>{type}</p>
      <p>{own}</p>
      <p>Stack: {service.tech_stack || "not recorded"}</p>
      <p>Owner: {service.technical_owner || "not recorded"} {service.team ? `· ${service.team.name}` : ""}</p>
      {service.health_status === "unknown"
        ? <p className="note">Health has not been checked.</p>
        : <p className={`health-${service.health_status}`}>Health {service.health_status}</p>}
      <h3>Incoming</h3>
      <List items={service.upstream} flow={(item) => flowName(typeOf(item.id), service.service_type)} />
      <h3>Outgoing</h3>
      <List items={service.downstream} flow={(item) => flowName(service.service_type, typeOf(item.id))} />
      <h3>APIs</h3>
      {service.endpoints.length === 0 ? <p className="note">No endpoints catalogued on this service.</p> : service.endpoints.map((endpoint) => <p key={endpoint.id}>{endpoint.method} {endpoint.path}</p>)}
      {service.repository ? <p>Repository: {service.repository.url ? <a href={service.repository.url}>{service.repository.name}</a> : service.repository.name}</p> : null}
      {shared ? <p className="note">{service.description}</p> : null}
    </aside>
  );
}

function List({ items, flow }: { items: { id: string; name: string; kind: string }[]; flow: (item: { id: string }) => string }) {
  if (items.length === 0) return <p className="note">None on this map.</p>;
  return items.map((item) => <p key={item.id}>{flow(item)} · {item.name}</p>);
}

import { useEffect, useMemo, useState } from "react";
import {
  Background, Controls, Handle, MarkerType, MiniMap, Position, ReactFlow,
  type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { api } from "../api";
import type { Graph, RepoRef, ServiceDetail } from "../types";
import { NeedRepo } from "./NeedRepo";

const TYPES = ["frontend", "web", "internal_api", "external_api", "backend", "database", "integration", "api_gateway", "queue"];

function ServiceNode({ data }: NodeProps) {
  const item = data as { name: string; kind: string; stack: string; health: string };
  return (
    <div className={`node kind-${item.kind}`}>
      <Handle type="target" position={Position.Left} />
      <strong>{item.name}</strong>
      <small>{item.kind.replaceAll("_", " ")}</small>
      {item.stack ? <small>{item.stack}</small> : null}
      {item.health !== "unknown" ? <small className={`health-${item.health}`}>{item.health}</small> : null}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = { service: ServiceNode };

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

function nodeColor(kind: string) {
  if (kind === "frontend" || kind === "web") return "#3d7eff";
  if (kind === "database") return "#e6b450";
  if (kind === "queue") return "#e6b450";
  if (kind === "internal_api" || kind === "external_api" || kind === "api_gateway") return "#3dbeb8";
  return "#c084fc";
}

export function Architecture({ repository }: { repository: RepoRef | null }) {
  const [graph, setGraph] = useState<Graph | null>(null);
  const [query, setQuery] = useState("");
  const [types, setTypes] = useState<string[]>([]);
  const [selected, setSelected] = useState<ServiceDetail | null>(null);
  const [error, setError] = useState("");
  const colorMode = useColorMode();

  useEffect(() => {
    setSelected(null);
    setGraph(null);
    setError("");
    if (!repository) return;
    api.architecture(repository.id).then(setGraph).catch((err: Error) => setError(err.message));
  }, [repository]);

  const nodes: Node[] = useMemo(() => {
    if (!graph) return [];
    const needle = query.trim().toLowerCase();
    return graph.nodes
      .filter((node) => types.length === 0 || types.includes(node.service_type))
      .filter((node) => !needle || node.name.toLowerCase().includes(needle))
      .map((node) => ({
        id: node.id,
        type: "service",
        position: { x: node.x, y: node.y },
        data: { name: node.name, kind: node.service_type, stack: node.tech_stack, health: node.health_status },
      }));
  }, [graph, query, types]);

  const visible = new Set(nodes.map((node) => node.id));
  const edges: Edge[] = (graph?.edges || [])
    .filter((edge) => visible.has(edge.source) && visible.has(edge.target))
    .map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      label: edge.kind.replaceAll("_", " "),
      type: "smoothstep",
      animated: true,
      style: { stroke: "#3dbeb8", strokeWidth: 2 },
      labelStyle: { fill: "#d7e4ea", fontSize: 11 },
      labelBgStyle: { fill: "#1a2129" },
      markerEnd: { type: MarkerType.ArrowClosed, color: "#3dbeb8", width: 18, height: 18 },
    }));

  if (!repository) return <NeedRepo />;
  if (error) return <p className="banner">{error}</p>;
  if (!graph) return <p className="note">Loading the map.</p>;
  if (!graph.connected) return <section className="card"><h1>Production is not connected</h1><p>The map stays empty until a read-only production source is configured.</p></section>;

  const byId = new Map(graph.nodes.map((node) => [node.id, node.name]));

  return (
    <section>
      <div className="row">
        <h1>Architecture</h1>
        <input placeholder="Search components" value={query} onChange={(event) => setQuery(event.target.value)} />
      </div>
      {graph.repository ? <p className="sample">Architecture read from {graph.repository.name}. Health stays unchecked until a live probe runs.</p> : null}
      <div className="filters">
        {TYPES.map((kind) => (
          <button key={kind} type="button" className={types.includes(kind) ? "on" : ""} onClick={() => setTypes((current) => current.includes(kind) ? current.filter((item) => item !== kind) : [...current, kind])}>{kind.replaceAll("_", " ")}</button>
        ))}
      </div>
      <div className="split">
        <div className="canvas">
          <ReactFlow colorMode={colorMode} nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView minZoom={0.4} onNodeClick={(_, node) => { api.service(node.id).then(setSelected).catch((err: Error) => setError(err.message)); }}>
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
        <Detail service={selected} />
      </div>
      <div className="card">
        <h2>Connections</h2>
        <ul className="links">
          {graph.edges.map((edge) => (
            <li key={edge.id}><span>{byId.get(edge.source)}</span> → <span>{byId.get(edge.target)}</span> <em>{edge.kind.replaceAll("_", " ")}</em></li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function Detail({ service }: { service: ServiceDetail | null }) {
  if (!service) return <aside className="drawer"><h2>Component</h2><p className="note">Select a box to see who calls it and which API it calls.</p></aside>;
  return (
    <aside className="drawer">
      <h2>{service.name}</h2>
      <p>{service.description}</p>
      <p className="meta">{service.service_type.replaceAll("_", " ")} · {service.tech_stack || "stack not recorded"}</p>
      <p>Owner: {service.technical_owner || "not recorded"} {service.team ? `· ${service.team.name}` : ""}</p>
      <p>Repository: {service.repository ? (service.repository.url ? <a href={service.repository.url}>{service.repository.name}</a> : service.repository.name) : "none"}</p>
      {service.health_status === "unknown"
        ? <p className="note">Health has not been checked.</p>
        : <p className={`health-${service.health_status}`}>Health {service.health_status}</p>}
      <h3>Called by</h3>
      <List items={service.upstream} />
      <h3>Calls</h3>
      <List items={service.downstream} />
      <h3>APIs</h3>
      {service.endpoints.length === 0 ? <p className="note">No endpoints catalogued on this component.</p> : service.endpoints.map((endpoint) => <p key={endpoint.id}>{endpoint.method} {endpoint.path}</p>)}
    </aside>
  );
}

function List({ items }: { items: { id: string; name: string; kind: string }[] }) {
  if (items.length === 0) return <p className="note">None registered.</p>;
  return items.map((item) => <p key={item.id}>{item.kind.replaceAll("_", " ")} · {item.name}</p>);
}

import { useEffect, useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api";
import type { RepoRef, ServiceCard } from "../types";
import { NeedRepo } from "./NeedRepo";

const STATUS = [
  ["401", "Authentication or token validation. The status alone does not prove which service rejected the call."],
  ["403", "Permission or authorization. Confirm the caller, the resource, and the policy that decided."],
  ["404", "Resource or route missing. Check the path, the gateway, and whether the service is the one that owns that route."],
  ["429", "Rate limiting. Identify which tier applied the limit."],
  ["500", "The service failed while handling the request. Look at its logs and the latest verified deploy."],
  ["502", "A gateway received an invalid response from an upstream."],
  ["503", "A service or dependency was unavailable."],
  ["504", "A gateway timed out waiting for an upstream."],
];

export function Sections({ repository }: { repository: RepoRef | null }) {
  const { section = "" } = useParams();
  if (section === "apis") return <Apis repository={repository} />;
  if (section === "flows") return <Flows repository={repository} />;
  if (section === "health") return <Health repository={repository} />;
  if (section === "errors") return <Errors />;
  if (section === "ownership") return <Ownership repository={repository} />;
  if (section === "changes") return <Later title="MR & change impact" body="Change impact starts once a repository is searched and a merged change can be tied to a verified commit SHA. A merge is not a deployment." />;
  if (section === "deployments") return <Deployments />;
  if (section === "settings") return <Settings />;
  return <Later title="Not found" body="That section is not part of the dashboard." />;
}

function Apis({ repository }: { repository: RepoRef | null }) {
  const [rows, setRows] = useState<Record<string, unknown>[]>([]);
  useEffect(() => { if (repository) api.endpoints(repository.id).then(setRows); }, [repository]);
  if (!repository) return <NeedRepo />;
  return (
    <section>
      <h1>API catalogue</h1>
      <p className="note">Paths declared in {repository.name}. Rows appear when the repository contains an OpenAPI file.</p>
      <div className="table">
        <table>
          <thead><tr><th>Method</th><th>Path</th><th>Service</th><th>Auth</th><th>Repository</th></tr></thead>
          <tbody>
            {rows.map((row) => {
              const service = row.service as { name: string };
              const repo = row.repository as { name: string; url: string } | null;
              return <tr key={String(row.id)}><td>{String(row.method)}</td><td>{String(row.path)}<div className="meta">{String(row.description)}</div></td><td>{service.name}</td><td>{String(row.auth)}</td><td>{repo?.url ? <a href={repo.url}>{repo.name}</a> : repo?.name || "—"}</td></tr>;
            })}
          </tbody>
        </table>
        {rows.length === 0 ? <p className="note">No OpenAPI paths were found in this repository.</p> : null}
      </div>
    </section>
  );
}

function Flows({ repository }: { repository: RepoRef | null }) {
  const [services, setServices] = useState<ServiceCard[]>([]);
  const [flow, setFlow] = useState<Record<string, unknown> | null>(null);
  useEffect(() => { if (repository) api.services(repository.id).then(setServices); }, [repository]);
  if (!repository) return <NeedRepo />;
  return (
    <section>
      <h1>Data flow</h1>
      <p className="note">Pick a service to walk the links registered downstream of it. This is the inventory, not a captured request trace.</p>
      <select onChange={(event) => { if (event.target.value) api.flow(event.target.value).then(setFlow); }}>
        <option value="">Select a service</option>
        {services.map((service) => <option key={service.id} value={service.id}>{service.name}</option>)}
      </select>
      {flow ? (
        <div className="flow">
          {(flow.steps as { id: string; name: string; service_type: string }[]).map((step, index) => (
            <div key={step.id} className="flow-step">
              {index > 0 ? <span className="arrow">→</span> : null}
              <div className={`node kind-${step.service_type}`}>
                <strong>{step.name}</strong>
                <small>{step.service_type.replaceAll("_", " ")}</small>
              </div>
            </div>
          ))}
        </div>
      ) : null}
      {flow ? <p className="note">{String(flow.note)}</p> : null}
    </section>
  );
}

function Health({ repository }: { repository: RepoRef | null }) {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [address, setAddress] = useState("");
  const [running, setRunning] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => { if (repository) api.checks(repository.id).then(setData); }, [repository]);
  if (!repository) return <NeedRepo />;
  const current = repository;
  const checks = (data?.checks as Record<string, unknown>[]) || [];

  async function run(event: FormEvent) {
    event.preventDefault();
    setRunning(true);
    setMessage("");
    try {
      setData(await api.runChecks(current.id, address.trim()));
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "The check did not run");
    } finally {
      setRunning(false);
    }
  }

  return (
    <section>
      <h1>Health monitoring</h1>
      <p className="banner">{String(data?.note || "Loading checks.")}</p>
      <p className="note">Pass: the address returned a success status. Warning: the server is up, but the path redirected or was rejected. Fail: the address did not answer, or the server returned an error.</p>
      <form onSubmit={run}>
        <h2>Run a check</h2>
        <input value={address} placeholder="http://127.0.0.1:8020/api/health" onChange={(event) => setAddress(event.target.value)} />
        <button type="submit" disabled={running || !address.trim()}>{running ? "Checking…" : "Run check"}</button>
      </form>
      {message ? <p className="banner">{message}</p> : null}
      <div className="table">
        <table>
          <thead><tr><th>Check</th><th>Target</th><th>Service</th><th>Last result</th></tr></thead>
          <tbody>
            {checks.map((check) => {
              const service = check.service as { name: string };
              const last = check.last_result as { status: string; http_status: number | null; response_ms: number | null; detail: string } | null;
              const result = last
                ? `${last.status}${last.http_status ? ` · ${last.http_status}` : ""}${last.response_ms != null ? ` · ${last.response_ms} ms` : ""}${last.detail ? ` · ${last.detail}` : ""}`
                : "not run";
              return <tr key={String(check.id)}><td>{String(check.name)}</td><td>{String(check.target)}</td><td>{service.name}</td><td className={last ? `health-${last.status}` : ""}>{result}</td></tr>;
            })}
          </tbody>
        </table>
        {checks.length === 0 ? <p className="note">No check has been run for this repository.</p> : null}
      </div>
    </section>
  );
}

function Errors() {
  return (
    <section>
      <h1>Error intelligence</h1>
      <p>A status code is a clue, not a root cause. No incidents are stored yet, so nothing below is an attribution.</p>
      <div className="table">
        <table>
          <thead><tr><th>Status</th><th>What to verify</th></tr></thead>
          <tbody>{STATUS.map(([code, text]) => <tr key={code}><td>{code}</td><td>{text}</td></tr>)}</tbody>
        </table>
      </div>
      <p className="note">Confirmed ownership and AI-suggested ownership stay separate. There is no suggestion until logs, traces, or a verified deploy are attached.</p>
    </section>
  );
}

function Ownership({ repository }: { repository: RepoRef | null }) {
  const [rows, setRows] = useState<ServiceCard[]>([]);
  useEffect(() => { if (repository) api.services(repository.id).then(setRows); }, [repository]);
  if (!repository) return <NeedRepo />;
  return (
    <section>
      <h1>Repository ownership</h1>
      <p className="note">Owner recorded from {repository.name} when the repository was read.</p>
      <div className="table">
        <table>
          <thead><tr><th>Service</th><th>Repository</th><th>Team</th><th>Source</th></tr></thead>
          <tbody>
            {rows.map((row) => <tr key={row.id}><td>{row.name}</td><td>{row.repository?.name || "—"}</td><td>{row.team?.name || "—"}</td><td>{row.sample ? "sample" : row.ownership_source}</td></tr>)}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Deployments() {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  useEffect(() => { api.deployments("staging").then(setData); }, []);
  const rows = (data?.deployments as unknown[]) || [];
  return (
    <section>
      <h1>Deployment history</h1>
      <p className="banner">{String(data?.note || "Loading.")}</p>
      {rows.length === 0 ? <p className="note">No verified deployment SHAs.</p> : null}
    </section>
  );
}

function Settings() {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  useEffect(() => { api.settings().then(setData); }, []);
  const integrations = (data?.integrations as Record<string, boolean>) || {};
  return (
    <section>
      <h1>Settings</h1>
      <p className="note">{String(data?.note || "")}</p>
      <ul>
        <li>GitHub token: {integrations.github ? "configured" : "not configured"}</li>
        <li>GitLab: {integrations.gitlab ? "configured" : "not configured"}</li>
        <li>Datadog: {integrations.datadog ? "configured" : "not configured"}</li>
        <li>API token: {integrations.api_token_required ? "required" : "open on this machine"}</li>
      </ul>
      <p className="note">Set GITHUB_TOKEN or GITLAB_TOKEN for a private repository. Datadog uses DATADOG_API_KEY and DATADOG_APP_KEY. The values are not shown here.</p>
    </section>
  );
}

function Later({ title, body }: { title: string; body: string }) {
  return <section className="card"><h1>{title}</h1><p>{body}</p></section>;
}

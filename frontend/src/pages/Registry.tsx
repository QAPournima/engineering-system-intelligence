import { useEffect, useState } from "react";
import { api } from "../api";
import type { RepoRef, ServiceCard } from "../types";
import { NeedRepo } from "./NeedRepo";

export function Registry({ repository }: { repository: RepoRef | null }) {
  const [rows, setRows] = useState<ServiceCard[]>([]);
  const [query, setQuery] = useState("");
  const [message, setMessage] = useState("");

  function load(q = query) {
    if (!repository) return;
    api.services(repository.id, q).then(setRows).catch((err: Error) => setMessage(err.message));
  }

  useEffect(() => { load(""); }, [repository]);

  if (!repository) return <NeedRepo />;

  return (
    <section>
      <div className="row">
        <h1>Service registry</h1>
        <input placeholder="Search name or description" value={query} onChange={(event) => { setQuery(event.target.value); load(event.target.value); }} />
      </div>
      <p className="note">Services read from {repository.name}. Health has not been checked.</p>
      {message ? <p className="banner">{message}</p> : null}
      <div className="table">
        <table>
          <thead><tr><th>Service</th><th>Type</th><th>Team</th><th>Repository</th><th>Health</th><th>Record</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td><strong>{row.name}</strong><div className="meta">{row.description}</div></td>
                <td>{row.service_type}</td>
                <td>{row.team?.name || "—"}</td>
                <td>{row.repository ? (row.repository.url ? <a href={row.repository.url}>{row.repository.name}</a> : row.repository.name) : "—"}</td>
                <td className={`health-${row.health_status}`}>{row.health_status === "unknown" ? "not checked" : row.health_status}</td>
                <td>{row.sample ? "sample" : row.ownership_source}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 ? <p className="note">No services were found in this repository.</p> : null}
      </div>
    </section>
  );
}

import { useEffect, useState } from "react";
import { api } from "../api";
import type { RepoRef } from "../types";
import { NeedRepo } from "./NeedRepo";

export function Overview({ repository }: { repository: RepoRef | null }) {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!repository) return;
    setData(null);
    api.overview(repository.id).then(setData).catch((err: Error) => setError(err.message));
  }, [repository]);

  if (!repository) return <NeedRepo />;
  if (error) return <p className="banner">{error}</p>;
  if (!data) return <p className="note">Loading the registry.</p>;
  const counts = data.counts as Record<string, number>;
  const health = data.health as Record<string, number>;
  const repo = data.repository as { name: string; url: string } | null;
  return (
    <section>
      <div className="row">
        <h1>{repo?.name || repository.name}</h1>
      </div>
      <div className="grid">
        <article className="card"><span>Registered services</span><strong>{counts.services}</strong></article>
        <article className="card"><span>Registered links</span><strong>{counts.links}</strong></article>
        <article className="card"><span>Catalogued endpoints</span><strong>{counts.endpoints}</strong></article>
        <article className="card"><span>Verified deployments</span><strong>{counts.verified_deployments}</strong></article>
      </div>
      <article className="card">
        <h2>Health</h2>
        <p className="note">{health.unknown} services have not been checked. Pass, fail, and warning stay at zero until a live check runs.</p>
      </article>
    </section>
  );
}

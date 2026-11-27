import { useState, type FormEvent, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import type { RepoRef } from "../types";

const NAV = [
  ["overview", "Overview"],
  ["architecture", "Architecture Explorer"],
  ["registry", "Service Registry"],
  ["apis", "API Explorer"],
  ["flows", "Data Flow Explorer"],
  ["health", "Health Monitoring"],
  ["errors", "Error Intelligence"],
  ["ownership", "Repository Ownership"],
  ["changes", "MR & Change Impact"],
  ["deployments", "Deployment History"],
  ["settings", "Settings"],
];

export function Shell({ repository, searching, onSearch, onClear, children }: {
  repository: RepoRef | null;
  searching: boolean;
  onSearch: (url: string) => void;
  onClear: () => void;
  children: ReactNode;
}) {
  const [url, setUrl] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const value = url.trim();
    if (!value || searching) return;
    onSearch(value);
  }

  function toggleTheme() {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("esi-theme", next);
  }

  return (
    <div className="shell">
      <aside>
        <p className="mark">Engineering System Intelligence</p>
        <p className="quiet">Understand the system. Trace every request. Identify every failure. Understand every change.</p>
        <form className="repo-search" onSubmit={submit}>
          <label>
            Repository
            <input value={url} placeholder="https://github.com/org/repo" onChange={(event) => setUrl(event.target.value)} />
          </label>
          <div className="repo-actions">
            <button type="submit" disabled={searching || !url.trim()}>{searching ? "Searching…" : "Search repo"}</button>
            <button type="button" className="ghost" onClick={() => { setUrl(""); onClear(); }}>Clear</button>
          </div>
        </form>
        {repository ? <p className="repo-name"><a href={repository.url}>{repository.name}</a></p> : null}
        <nav>
          {NAV.map(([path, label]) => (
            <NavLink key={path} to={`/${path}`}>{label}</NavLink>
          ))}
        </nav>
      </aside>
      <div className="main">
        <header>
          <span>{searching ? "Reading the repository." : repository ? repository.name : "Search a GitHub or GitLab repository."}</span>
          <button type="button" onClick={toggleTheme}>Theme</button>
        </header>
        <div className="page">{children}</div>
      </div>
    </div>
  );
}

import { useRef, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { api } from "./api";
import { Shell } from "./layout/Shell";
import { Architecture } from "./pages/Architecture";
import { Overview } from "./pages/Overview";
import { Registry } from "./pages/Registry";
import { Sections } from "./pages/Sections";
import type { RepoRef } from "./types";

export function App() {
  const [repository, setRepository] = useState<RepoRef | null>(null);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");
  const [session, setSession] = useState(0);
  const requestId = useRef(0);

  function resetView() {
    requestId.current += 1;
    setSession((value) => value + 1);
    setRepository(null);
    setError("");
    setSearching(false);
  }

  async function onSearch(url: string) {
    const id = ++requestId.current;
    setSession((value) => value + 1);
    setRepository(null);
    setError("");
    setSearching(true);
    try {
      const result = await api.searchRepo(url);
      if (id !== requestId.current) return;
      setRepository(result.repository);
    } catch (err) {
      if (id !== requestId.current) return;
      setError(err instanceof Error ? err.message : "Could not read that repository");
    } finally {
      if (id === requestId.current) setSearching(false);
    }
  }

  return (
    <Shell repository={repository} searching={searching} onSearch={onSearch} onClear={resetView}>
      {error ? <p className="banner">{error}</p> : null}
      {searching ? <p className="note">Reading the repository.</p> : (
        <Routes key={session}>
          <Route path="/" element={<Navigate to="/architecture" replace />} />
          <Route path="/overview" element={<Overview repository={repository} />} />
          <Route path="/architecture" element={<Architecture repository={repository} />} />
          <Route path="/registry" element={<Registry repository={repository} />} />
          <Route path="/:section" element={<Sections repository={repository} />} />
        </Routes>
      )}
    </Shell>
  );
}

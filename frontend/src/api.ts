async function get<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) throw new Error(await response.text());
  return response.json() as Promise<T>;
}

export const api = {
  environments: () => get<import("./types").Environment[]>("/api/environments"),
  overview: (repositoryId: string) => get<Record<string, unknown>>(`/api/overview?repository_id=${encodeURIComponent(repositoryId)}`),
  services: (repositoryId: string, q = "") => get<import("./types").ServiceCard[]>(`/api/services?repository_id=${encodeURIComponent(repositoryId)}&q=${encodeURIComponent(q)}`),
  service: (id: string) => get<import("./types").ServiceDetail>(`/api/services/${id}`),
  architecture: (repositoryId: string) => get<import("./types").Graph>(`/api/architecture?repository_id=${encodeURIComponent(repositoryId)}`),
  endpoints: (repositoryId: string) => get<Record<string, unknown>[]>(`/api/endpoints?repository_id=${encodeURIComponent(repositoryId)}`),
  flow: (id: string) => get<Record<string, unknown>>(`/api/flows/${id}`),
  checks: (repositoryId: string) => get<Record<string, unknown>>(`/api/health-checks?repository_id=${encodeURIComponent(repositoryId)}`),
  runChecks: async (repositoryId: string, baseUrl: string) => {
    const response = await fetch("/api/health-checks/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repository_id: repositoryId, base_url: baseUrl }),
    });
    const text = await response.text();
    if (!response.ok) {
      let detail = text;
      try {
        const body = JSON.parse(text) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        detail = text;
      }
      throw new Error(detail);
    }
    return JSON.parse(text) as Record<string, unknown>;
  },
  deployments: (environment: string) => get<Record<string, unknown>>(`/api/deployments?environment=${environment}`),
  settings: () => get<Record<string, unknown>>("/api/settings"),
  createService: async (body: Record<string, string>) => {
    const response = await fetch("/api/services", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  },
  createLink: async (body: Record<string, string>) => {
    const response = await fetch("/api/links", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  },
  searchRepo: async (url: string) => {
    const response = await fetch("/api/repositories/search", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) });
    const text = await response.text();
    if (!response.ok) {
      let detail = text;
      try {
        const body = JSON.parse(text) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        detail = text;
      }
      throw new Error(detail);
    }
    return JSON.parse(text) as { repository: { id: string; name: string; url: string }; service_count: number; note: string };
  },
};

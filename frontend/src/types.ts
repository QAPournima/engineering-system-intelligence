export type Environment = { id: string; name: string; connected: boolean };

export type ServiceCard = {
  id: string;
  name: string;
  description: string;
  service_type: string;
  environment_id: string;
  technical_owner: string;
  base_url: string;
  tech_stack: string;
  version: string;
  health_status: string;
  health_source: string;
  ownership_source: string;
  sample: boolean;
  team: { id: string; name: string } | null;
  repository: { id: string; name: string; url: string } | null;
};

export type LinkEnd = { id: string; name: string; kind: string; link_id: string };

export type ServiceDetail = ServiceCard & {
  endpoints: { id: string; method: string; path: string; description: string; auth: string; sample: boolean }[];
  health_checks: { id: string; name: string; kind: string; target: string }[];
  upstream: LinkEnd[];
  downstream: LinkEnd[];
  deployments: unknown[];
  incidents: unknown[];
};

export type RepoRef = { id: string; name: string; url: string; default_branch?: string };

export type Graph = {
  environment: string;
  connected: boolean;
  sample: boolean;
  repository: RepoRef | null;
  nodes: { id: string; name: string; service_type: string; tech_stack: string; health_status: string; x: number; y: number; sample: boolean }[];
  edges: { id: string; source: string; target: string; kind: string }[];
};

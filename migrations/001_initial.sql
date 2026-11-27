-- Postgres definition of the Phase 1 schema.
-- The app also creates these tables through SQLAlchemy on startup.
-- Alembic replaces that before any production use.

CREATE TABLE IF NOT EXISTS environments (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  connected BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS teams (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS repositories (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  url TEXT NOT NULL DEFAULT '',
  team_id TEXT REFERENCES teams(id),
  default_branch TEXT NOT NULL DEFAULT 'main'
);

CREATE TABLE IF NOT EXISTS services (
  id TEXT PRIMARY KEY,
  environment_id TEXT NOT NULL REFERENCES environments(id),
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  service_type TEXT NOT NULL,
  repository_id TEXT REFERENCES repositories(id),
  team_id TEXT REFERENCES teams(id),
  technical_owner TEXT NOT NULL DEFAULT '',
  base_url TEXT NOT NULL DEFAULT '',
  tech_stack TEXT NOT NULL DEFAULT '',
  version TEXT NOT NULL DEFAULT '',
  health_status TEXT NOT NULL DEFAULT 'unknown',
  health_source TEXT NOT NULL DEFAULT 'not_checked',
  ownership_source TEXT NOT NULL DEFAULT 'manual',
  sample BOOLEAN NOT NULL DEFAULT FALSE,
  position_x DOUBLE PRECISION NOT NULL DEFAULT 0,
  position_y DOUBLE PRECISION NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS service_links (
  id TEXT PRIMARY KEY,
  environment_id TEXT NOT NULL REFERENCES environments(id),
  source_id TEXT NOT NULL REFERENCES services(id) ON DELETE CASCADE,
  target_id TEXT NOT NULL REFERENCES services(id) ON DELETE CASCADE,
  kind TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_endpoints (
  id TEXT PRIMARY KEY,
  service_id TEXT NOT NULL REFERENCES services(id) ON DELETE CASCADE,
  method TEXT NOT NULL,
  path TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  auth TEXT NOT NULL DEFAULT '',
  sample BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS health_definitions (
  id TEXT PRIMARY KEY,
  service_id TEXT NOT NULL REFERENCES services(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  target TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS health_results (
  id TEXT PRIMARY KEY,
  definition_id TEXT NOT NULL REFERENCES health_definitions(id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  http_status INTEGER,
  response_ms INTEGER,
  detail TEXT NOT NULL DEFAULT '',
  checked_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS deployments (
  id TEXT PRIMARY KEY,
  service_id TEXT NOT NULL REFERENCES services(id) ON DELETE CASCADE,
  environment_id TEXT NOT NULL REFERENCES environments(id),
  commit_sha TEXT NOT NULL,
  repository_id TEXT REFERENCES repositories(id),
  deployed_at TIMESTAMPTZ,
  verified BOOLEAN NOT NULL DEFAULT FALSE
);

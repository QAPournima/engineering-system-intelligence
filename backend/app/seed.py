"""Sample staging map of this workspace. It is not a live scan."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ApiEndpoint, Environment, HealthDefinition, Repository, Service, ServiceLink, Team

SAMPLE = True


def seed_if_empty(db: Session) -> None:
    if db.get(Environment, "staging"):
        return
    db.add_all([
        Environment(id="local", name="Local", connected=True),
        Environment(id="staging", name="Staging", connected=True),
        Environment(id="production", name="Production", connected=False),
    ])
    platform = Team(id="team-platform", name="Platform")
    quality = Team(id="team-quality", name="Quality")
    db.add_all([platform, quality])
    repos = {
        "forge": Repository(id="repo-forge", name="forge", url="https://github.com/QAPournima/forge", team_id=platform.id),
        "frontend": Repository(id="repo-frontend-test", name="Frontend_Test", url="", team_id=quality.id),
        "cdo": Repository(id="repo-cdo", name="cdo-agent", url="", team_id=quality.id),
        "backend": Repository(id="repo-backend-test", name="Backend_Test", url="", team_id=quality.id),
    }
    db.add_all(repos.values())

    def svc(sid, name, description, kind, repo, team, stack, x, y, owner=""):
        return Service(
            id=sid, environment_id="staging", name=name, description=description,
            service_type=kind, repository_id=repo, team_id=team, technical_owner=owner,
            tech_stack=stack, health_status="unknown", health_source="not_checked",
            ownership_source="manual", sample=SAMPLE, position_x=x, position_y=y,
        )

    rows = [
        svc("svc-slack", "Slack", "Chat entry for the FORGE commands. No live connection is configured.", "integration", None, quality.id, "Slack API", 40, 40),
        svc("svc-forge", "FORGE", "Slack app that queues QA, development, and specification runs.", "web", "repo-forge", quality.id, "Python, FastAPI", 340, 40, "Quality"),
        svc("svc-canary", "Frontend_Test", "Playwright canary the FORGE runner executes.", "frontend", "repo-frontend-test", quality.id, "Python, Playwright", 640, 160, "Quality"),
        svc("svc-cdo", "CDO agent", "Investigates a bug and drafts a fix. It is not started by this dashboard.", "backend", "repo-cdo", quality.id, "Python", 340, 240, "Quality"),
        svc("svc-backend", "Backend_Test", "API checks and client library. Separate from the canary.", "backend", "repo-backend-test", quality.id, "Python", 640, 360, "Quality"),
        svc("svc-esi", "Engineering System Intelligence", "This dashboard. Staging data on this map is a sample.", "web", "repo-forge", platform.id, "React, FastAPI, PostgreSQL", 40, 240, "Platform"),
        svc("svc-postgres", "Platform database", "PostgreSQL for this dashboard. Not a product database.", "database", None, platform.id, "PostgreSQL", 40, 440),
        svc("svc-gitlab", "GitLab", "Planned source for merge requests and deployed SHAs. Not connected.", "external_api", None, platform.id, "GitLab API", 340, 440),
    ]
    db.add_all(rows)
    links = [
        ("lnk-slack-forge", "svc-slack", "svc-forge", "notifies"),
        ("lnk-forge-canary", "svc-forge", "svc-canary", "runs"),
        ("lnk-forge-cdo", "svc-forge", "svc-cdo", "requests_fix"),
        ("lnk-esi-db", "svc-esi", "svc-postgres", "reads"),
        ("lnk-esi-gitlab", "svc-esi", "svc-gitlab", "discovers"),
    ]
    db.add_all([
        ServiceLink(id=i, environment_id="staging", source_id=a, target_id=b, kind=k)
        for i, a, b, k in links
    ])
    db.add_all([
        ApiEndpoint(id="api-services", service_id="svc-esi", method="GET", path="/api/services", description="List services in one environment.", auth="Optional ESI_API_TOKEN", sample=True),
        ApiEndpoint(id="api-architecture", service_id="svc-esi", method="GET", path="/api/architecture", description="Nodes and links for the architecture map.", auth="Optional ESI_API_TOKEN", sample=True),
        HealthDefinition(id="chk-esi-ready", service_id="svc-esi", name="API ready", kind="http", target="/api/health"),
    ])
    db.commit()
    ensure_sample_flow(db)


def ensure_sample_flow(db: Session) -> None:
    """Add the frontend, API, and backend hops the first seed did not draw."""
    if db.get(Environment, "staging") is None:
        return
    quality = db.get(Team, "team-quality")
    platform = db.get(Team, "team-platform")
    if quality is None or platform is None:
        return

    def add_service(sid, name, description, kind, repo, team_id, stack, x, y):
        row = db.get(Service, sid)
        if row is None:
            db.add(Service(
                id=sid, environment_id="staging", name=name, description=description,
                service_type=kind, repository_id=repo, team_id=team_id, technical_owner="Quality",
                tech_stack=stack, health_status="unknown", health_source="not_checked",
                ownership_source="manual", sample=True, position_x=x, position_y=y,
            ))
        else:
            row.position_x = x
            row.position_y = y
            row.description = description

    positions = {
        "svc-slack": (40, 180),
        "svc-forge": (300, 180),
        "svc-canary": (860, 40),
        "svc-cdo": (860, 200),
        "svc-backend": (860, 360),
        "svc-esi": (300, 460),
        "svc-postgres": (860, 520),
        "svc-gitlab": (860, 680),
    }
    for sid, (x, y) in positions.items():
        row = db.get(Service, sid)
        if row is not None and row.sample:
            row.position_x = x
            row.position_y = y
            if not row.technical_owner:
                row.technical_owner = "Quality"

    add_service("svc-forge-api", "FORGE API", "FastAPI the Slack app calls to queue a run.", "internal_api", "repo-forge", quality.id, "Python, FastAPI", 560, 180)
    add_service("svc-esi-api", "ESI API", "FastAPI behind this dashboard.", "internal_api", "repo-forge", platform.id, "Python, FastAPI", 560, 460)
    add_service("svc-public-api", "Public API", "Backend HTTP API the canary and Backend_Test call.", "external_api", None, quality.id, "HTTP", 1140, 80)
    add_service("svc-graphql", "GraphQL API", "Storefront API used by Backend_Test.", "internal_api", None, quality.id, "GraphQL", 1140, 360)

    esi = db.get(Service, "svc-esi")
    if esi is not None and esi.sample:
        esi.name = "ESI dashboard"
        esi.service_type = "frontend"
        esi.description = "React dashboard. It calls the ESI API."

    links = [
        ("lnk-forge-api", "svc-forge", "svc-forge-api", "calls"),
        ("lnk-api-canary", "svc-forge-api", "svc-canary", "runs"),
        ("lnk-api-cdo", "svc-forge-api", "svc-cdo", "requests_fix"),
        ("lnk-canary-public", "svc-canary", "svc-public-api", "calls"),
        ("lnk-backend-public", "svc-backend", "svc-public-api", "calls"),
        ("lnk-backend-graphql", "svc-backend", "svc-graphql", "calls"),
        ("lnk-esi-api", "svc-esi", "svc-esi-api", "calls"),
        ("lnk-api-db", "svc-esi-api", "svc-postgres", "reads"),
        ("lnk-api-gitlab", "svc-esi-api", "svc-gitlab", "discovers"),
    ]
    for lid, source, target, kind in links:
        if db.get(ServiceLink, lid) is None:
            db.add(ServiceLink(id=lid, environment_id="staging", source_id=source, target_id=target, kind=kind))

    direct = db.get(ServiceLink, "lnk-esi-db")
    if direct is not None:
        db.delete(direct)
    db.commit()


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def upsert_team(db: Session, name: str) -> Team | None:
    if not name.strip():
        return None
    found = db.scalar(select(Team).where(Team.name == name.strip()))
    if found:
        return found
    team = Team(id=new_id("team"), name=name.strip())
    db.add(team)
    db.flush()
    return team


def upsert_repo(db: Session, name: str, url: str, team_id: str | None) -> Repository | None:
    if not name.strip():
        return None
    found = db.scalar(select(Repository).where(Repository.name == name.strip()))
    if found:
        if url:
            found.url = url
        return found
    repo = Repository(id=new_id("repo"), name=name.strip(), url=url.strip(), team_id=team_id)
    db.add(repo)
    db.flush()
    return repo

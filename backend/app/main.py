from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import delete as sql_delete
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import get_db, init_db
from app.discover import discover, save_discovery
from app.health import load_checks, run_http_checks
from app.models import ApiEndpoint, Deployment, Environment, HealthDefinition, HealthResult, Repository, Service, ServiceLink
from app.seed import new_id, upsert_repo, upsert_team
from app.serialize import check_row, endpoint_row, service_card, service_detail

app = FastAPI(title="Engineering System Intelligence", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

TYPES = {
    "web", "frontend", "api_gateway", "backend", "internal_api",
    "external_api", "database", "queue", "integration", "repository",
}


def require_token(authorization: str | None = Header(default=None)) -> None:
    if not settings.api_token:
        return
    expected = f"Bearer {settings.api_token}"
    if authorization != expected:
        raise HTTPException(status_code=401, detail="Missing or invalid ESI_API_TOKEN")


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "engineering-system-intelligence"}


@app.get("/api/settings")
def read_settings(_: None = Depends(require_token)) -> dict:
    return {
        "integrations": settings.integration_status(),
        "note": "Token values are never returned. A connected flag only means both required variables are set.",
    }


@app.get("/api/environments")
def environments(db: Session = Depends(get_db), _: None = Depends(require_token)) -> list[dict]:
    rows = db.scalars(select(Environment).order_by(Environment.name)).all()
    return [{"id": row.id, "name": row.name, "connected": row.connected} for row in rows]


@app.post("/api/repositories/search")
def search_repository(body: dict, db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    found = discover(body.get("url") or "")
    repo = save_discovery(db, found)
    services = db.scalars(select(Service).where(Service.repository_id == repo.id, Service.sample.is_(False))).all()
    return {
        "repository": _repo_row(repo),
        "service_count": len(services),
        "note": "Read from the repository files. Health has not been checked.",
    }


@app.get("/api/overview")
def overview(environment: str = "staging", repository_id: str = "", db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    env = _env(db, environment)
    services = _services_for(db, environment, repository_id)
    service_ids = [row.id for row in services]
    if repository_id:
        link_count = 0 if not service_ids else db.scalar(select(func.count()).select_from(ServiceLink).where(ServiceLink.source_id.in_(service_ids))) or 0
        endpoint_count = 0 if not service_ids else db.scalar(select(func.count()).select_from(ApiEndpoint).where(ApiEndpoint.service_id.in_(service_ids))) or 0
    else:
        link_count = db.scalar(select(func.count()).select_from(ServiceLink).where(ServiceLink.environment_id == environment)) or 0
        endpoint_count = db.scalar(
            select(func.count()).select_from(ApiEndpoint).join(Service).where(Service.environment_id == environment)
        ) or 0
    return {
        "environment": {"id": env.id, "name": env.name, "connected": env.connected},
        "counts": {
            "services": len(services),
            "links": link_count,
            "endpoints": endpoint_count,
            "health_results": db.scalar(select(func.count()).select_from(HealthResult)) or 0,
            "verified_deployments": db.scalar(
                select(func.count()).select_from(Deployment).where(Deployment.environment_id == environment, Deployment.verified.is_(True))
            ) or 0,
        },
        "health": _health_counts(services),
        "sample": any(row.sample for row in services),
        "repository": None if not repository_id else _repo_row(_repo(db, repository_id)),
    }


@app.get("/api/services")
def list_services(environment: str = "staging", q: str = "", repository_id: str = "", db: Session = Depends(get_db), _: None = Depends(require_token)) -> list[dict]:
    _env(db, environment)
    stmt = (
        select(Service)
        .where(Service.environment_id == environment)
        .options(selectinload(Service.team), selectinload(Service.repository))
        .order_by(Service.name)
    )
    if repository_id:
        _repo(db, repository_id)
        stmt = stmt.where(Service.repository_id == repository_id, Service.sample.is_(False))
    rows = db.scalars(stmt).all()
    needle = q.strip().lower()
    if needle:
        rows = [row for row in rows if needle in row.name.lower() or needle in row.description.lower() or needle in row.service_type]
    return [service_card(row) for row in rows]


@app.get("/api/services/{service_id}")
def get_service(service_id: str, db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    service = _service(db, service_id)
    links = db.scalars(
        select(ServiceLink)
        .where((ServiceLink.source_id == service_id) | (ServiceLink.target_id == service_id))
        .options(
            selectinload(ServiceLink.source),
            selectinload(ServiceLink.target),
        )
    ).all()
    return service_detail(service, list(links))


@app.post("/api/services", status_code=201)
def create_service(body: dict, db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    environment = body.get("environment_id") or "staging"
    env = _env(db, environment)
    if not env.connected:
        raise HTTPException(status_code=409, detail="That environment is not connected")
    name = (body.get("name") or "").strip()
    kind = (body.get("service_type") or "").strip()
    if not name or kind not in TYPES:
        raise HTTPException(status_code=422, detail="name and a known service_type are required")
    team = upsert_team(db, body.get("team_name") or "")
    repo = upsert_repo(db, body.get("repository_name") or "", body.get("repository_url") or "", None if team is None else team.id)
    service = Service(
        id=new_id("svc"),
        environment_id=environment,
        name=name,
        description=(body.get("description") or "").strip(),
        service_type=kind,
        repository_id=None if repo is None else repo.id,
        team_id=None if team is None else team.id,
        technical_owner=(body.get("technical_owner") or "").strip(),
        base_url=(body.get("base_url") or "").strip(),
        tech_stack=(body.get("tech_stack") or "").strip(),
        health_status="unknown",
        health_source="not_checked",
        ownership_source="manual",
        sample=False,
        position_x=float(body.get("position_x") or 80),
        position_y=float(body.get("position_y") or 80),
    )
    db.add(service)
    db.commit()
    db.refresh(service)
    return service_card(service)


@app.delete("/api/services/{service_id}", status_code=204)
def delete_service(service_id: str, db: Session = Depends(get_db), _: None = Depends(require_token)) -> None:
    service = db.get(Service, service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found")
    db.execute(sql_delete(ServiceLink).where((ServiceLink.source_id == service_id) | (ServiceLink.target_id == service_id)))
    db.delete(service)
    db.commit()


@app.post("/api/links", status_code=201)
def create_link(body: dict, db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    source = _service(db, body.get("source_id") or "")
    target = _service(db, body.get("target_id") or "")
    if source.environment_id != target.environment_id:
        raise HTTPException(status_code=422, detail="Both services must be in the same environment")
    kind = (body.get("kind") or "calls").strip()
    link = ServiceLink(id=new_id("lnk"), environment_id=source.environment_id, source_id=source.id, target_id=target.id, kind=kind)
    db.add(link)
    db.commit()
    return {"id": link.id, "source_id": source.id, "target_id": target.id, "kind": kind}


@app.get("/api/architecture")
def architecture(environment: str = "staging", repository_id: str = "", db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    env = _env(db, environment)
    if not env.connected:
        return {"environment": env.id, "connected": False, "nodes": [], "edges": [], "sample": False, "repository": None}
    services = _services_for(db, environment, repository_id)
    service_ids = {row.id for row in services}
    links = db.scalars(select(ServiceLink).where(ServiceLink.environment_id == environment)).all()
    links = [row for row in links if row.source_id in service_ids and row.target_id in service_ids]
    return {
        "environment": env.id,
        "connected": True,
        "sample": any(row.sample for row in services),
        "repository": None if not repository_id else _repo_row(_repo(db, repository_id)),
        "nodes": [
            {
                "id": row.id, "name": row.name, "service_type": row.service_type,
                "tech_stack": row.tech_stack, "health_status": row.health_status,
                "x": row.position_x, "y": row.position_y, "sample": row.sample,
            }
            for row in services
        ],
        "edges": [{"id": row.id, "source": row.source_id, "target": row.target_id, "kind": row.kind} for row in links],
    }


@app.get("/api/endpoints")
def endpoints(environment: str = "staging", repository_id: str = "", db: Session = Depends(get_db), _: None = Depends(require_token)) -> list[dict]:
    _env(db, environment)
    stmt = (
        select(ApiEndpoint)
        .join(Service)
        .where(Service.environment_id == environment)
        .options(selectinload(ApiEndpoint.service).selectinload(Service.repository))
        .order_by(ApiEndpoint.path)
    )
    if repository_id:
        _repo(db, repository_id)
        stmt = stmt.where(Service.repository_id == repository_id, Service.sample.is_(False))
    rows = db.scalars(stmt).all()
    return [endpoint_row(row) for row in rows]


@app.get("/api/flows/{service_id}")
def flow(service_id: str, db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    service = _service(db, service_id)
    links = db.scalars(
        select(ServiceLink)
        .where(ServiceLink.environment_id == service.environment_id)
        .options(selectinload(ServiceLink.source), selectinload(ServiceLink.target))
    ).all()
    seen = {service.id}
    walk = [service.id]
    steps = [{"id": service.id, "name": service.name, "service_type": service.service_type}]
    edges = []
    while walk:
        current = walk.pop(0)
        for link in links:
            if link.source_id != current:
                continue
            edges.append({"source": link.source_id, "target": link.target_id, "kind": link.kind})
            if link.target_id not in seen:
                seen.add(link.target_id)
                walk.append(link.target_id)
                steps.append({
                    "id": link.target.id, "name": link.target.name, "service_type": link.target.service_type,
                })
    return {
        "service_id": service.id,
        "note": "Downstream walk of registered links. This is not a captured trace.",
        "steps": steps,
        "edges": edges,
    }


@app.get("/api/health-checks")
def health_checks(environment: str = "staging", repository_id: str = "", db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    _env(db, environment)
    if not repository_id:
        return {"executed": False, "note": "Search a repository, then run a check against the address where it is running.", "checks": []}
    _repo(db, repository_id)
    return _check_payload(load_checks(db, repository_id))


@app.post("/api/health-checks/run")
def run_health_checks(body: dict, db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    repository_id = (body.get("repository_id") or "").strip()
    _repo(db, repository_id)
    run_http_checks(db, repository_id, body.get("base_url") or "")
    return _check_payload(load_checks(db, repository_id))


@app.get("/api/deployments")
def deployments(environment: str = "staging", db: Session = Depends(get_db), _: None = Depends(require_token)) -> dict:
    _env(db, environment)
    rows = db.scalars(select(Deployment).where(Deployment.environment_id == environment)).all()
    return {
        "verified_only": True,
        "note": "A merge is not a deployment. This list stays empty until a deployed commit SHA is verified.",
        "deployments": [
            {"id": row.id, "service_id": row.service_id, "commit_sha": row.commit_sha, "verified": row.verified, "deployed_at": row.deployed_at}
            for row in rows if row.verified
        ],
    }


def _env(db: Session, environment_id: str) -> Environment:
    env = db.get(Environment, environment_id)
    if env is None:
        raise HTTPException(status_code=404, detail="Unknown environment")
    return env


def _service(db: Session, service_id: str) -> Service:
    service = db.scalar(
        select(Service)
        .where(Service.id == service_id)
        .options(
            selectinload(Service.team),
            selectinload(Service.repository),
            selectinload(Service.endpoints),
            selectinload(Service.checks),
        )
    )
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found")
    return service


def _services_for(db: Session, environment: str, repository_id: str) -> list[Service]:
    stmt = select(Service).where(Service.environment_id == environment)
    if repository_id:
        _repo(db, repository_id)
        stmt = stmt.where(Service.repository_id == repository_id, Service.sample.is_(False))
    return list(db.scalars(stmt).all())


def _repo(db: Session, repository_id: str) -> Repository:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    return repo


def _repo_row(repo: Repository) -> dict:
    return {"id": repo.id, "name": repo.name, "url": repo.url, "default_branch": repo.default_branch}


def _check_payload(rows: list[HealthDefinition]) -> dict:
    checks = [check_row(row) for row in rows]
    ran = any(item["last_result"] for item in checks)
    if ran:
        note = "Pass means the address answered successfully. Warning means the server is up but that path redirected or was rejected. Fail means it did not answer, or it returned a server error."
    elif checks:
        note = "These paths were found in the repository. Run a check against the address where the project is running."
    else:
        note = "A repository search does not know where the project is running. Enter that address and run a check."
    return {"executed": ran, "note": note, "checks": checks}


def _health_counts(services: list[Service]) -> dict:
    counts = {"unknown": 0, "pass": 0, "fail": 0, "warning": 0}
    for row in services:
        counts[row.health_status] = counts.get(row.health_status, 0) + 1
    return counts

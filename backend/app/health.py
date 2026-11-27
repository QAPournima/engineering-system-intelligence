"""Read-only HTTP checks. A repository URL is not a running address."""

from datetime import datetime, timezone
import time
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import HealthDefinition, HealthResult, Service
from app.seed import new_id

BLOCKED = {"example", "example.com", "metadata.google.internal", "169.254.169.254"}


def http_probe(url: str) -> tuple[int | None, int, str]:
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=5.0, follow_redirects=False) as client:
            response = client.get(url, headers={"User-Agent": "engineering-system-intelligence"})
        return response.status_code, _ms(started), ""
    except httpx.TimeoutException:
        return None, _ms(started), "Timed out"
    except httpx.HTTPError:
        return None, _ms(started), "No response"


def run_http_checks(db: Session, repository_id: str, base_url: str) -> Service:
    address = _address(base_url)
    services = db.scalars(
        select(Service).where(Service.repository_id == repository_id, Service.sample.is_(False))
    ).all()
    if not services:
        raise HTTPException(status_code=404, detail="Search the repository before running a check")
    primary = _primary(services)
    origin = _origin(address)
    targets = _targets(address)
    definitions = {
        row.target: row
        for row in db.scalars(select(HealthDefinition).where(HealthDefinition.service_id == primary.id)).all()
    }
    statuses: list[str] = []
    for target in targets:
        definition = definitions.get(target)
        if definition is None:
            definition = HealthDefinition(id=new_id("chk"), service_id=primary.id, name=f"GET {target}", kind="http", target=target)
            db.add(definition)
            db.flush()
            definitions[target] = definition
        code, elapsed, detail = http_probe(_absolute(origin, target))
        status = _judge(code)
        detail = detail or _meaning(code)
        statuses.append(status)
        db.add(HealthResult(
            id=new_id("res"),
            definition_id=definition.id,
            status=status,
            http_status=code,
            response_ms=elapsed,
            detail=detail,
            checked_at=datetime.now(timezone.utc).isoformat(),
        ))
    primary.base_url = origin
    primary.health_status = _rollup(statuses)
    primary.health_source = "http"
    db.commit()
    return primary


def _address(raw: str) -> str:
    text = (raw or "").strip()
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail="Enter an http or https address with no credentials")
    if host in BLOCKED or host.endswith(".example") or host.endswith(".example.com"):
        raise HTTPException(status_code=422, detail="That address is not checked")
    return text


def _origin(address: str) -> str:
    parsed = urlparse(address)
    return f"{parsed.scheme}://{parsed.netloc}"


def _targets(address: str) -> list[str]:
    parsed = urlparse(address)
    if parsed.path not in {"", "/"}:
        return [parsed.path]
    return ["/health", "/api/health", "/"]


def _absolute(origin: str, target: str) -> str:
    if target.startswith("http://") or target.startswith("https://"):
        _address(target)
        return target
    return origin + "/" + target.lstrip("/")


def _primary(services: list[Service]) -> Service:
    for service in services:
        if service.service_type in {"web", "frontend", "backend", "internal_api", "api_gateway"}:
            return service
    return services[0]


def _judge(code: int | None) -> str:
    if code is not None and 200 <= code < 300:
        return "pass"
    if code is not None and 300 <= code < 500:
        return "warning"
    return "fail"


def _meaning(code: int | None) -> str:
    if code is not None and 200 <= code < 300:
        return "The address answered."
    if code is not None and 300 <= code < 400:
        return "Redirect. The server is up and sent this path somewhere else."
    if code is not None and 400 <= code < 500:
        return "The server answered and rejected this path."
    if code is not None and code >= 500:
        return "The server answered with an error."
    return "The address did not answer."


def _rollup(statuses: list[str]) -> str:
    if "pass" in statuses:
        return "pass"
    if "warning" in statuses:
        return "warning"
    return "fail"


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def load_checks(db: Session, repository_id: str) -> list[HealthDefinition]:
    return list(db.scalars(
        select(HealthDefinition)
        .join(Service)
        .where(Service.repository_id == repository_id, Service.sample.is_(False))
        .options(selectinload(HealthDefinition.service), selectinload(HealthDefinition.results))
    ).all())

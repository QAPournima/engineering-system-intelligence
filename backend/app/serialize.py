from app.models import ApiEndpoint, HealthDefinition, Service, ServiceLink


def service_card(service: Service) -> dict:
    return {
        "id": service.id,
        "name": service.name,
        "description": service.description,
        "service_type": service.service_type,
        "environment_id": service.environment_id,
        "technical_owner": service.technical_owner,
        "base_url": service.base_url,
        "tech_stack": service.tech_stack,
        "version": service.version,
        "health_status": service.health_status,
        "health_source": service.health_source,
        "ownership_source": service.ownership_source,
        "sample": service.sample,
        "position_x": service.position_x,
        "position_y": service.position_y,
        "team": None if service.team is None else {"id": service.team.id, "name": service.team.name},
        "repository": None if service.repository is None else {
            "id": service.repository.id,
            "name": service.repository.name,
            "url": service.repository.url,
        },
    }


def service_detail(service: Service, links: list[ServiceLink]) -> dict:
    card = service_card(service)
    card["endpoints"] = [
        {"id": e.id, "method": e.method, "path": e.path, "description": e.description, "auth": e.auth, "sample": e.sample}
        for e in service.endpoints
    ]
    card["health_checks"] = [
        {"id": c.id, "name": c.name, "kind": c.kind, "target": c.target}
        for c in service.checks
    ]
    card["upstream"] = [_end(link, incoming=True) for link in links if link.target_id == service.id]
    card["downstream"] = [_end(link, incoming=False) for link in links if link.source_id == service.id]
    card["deployments"] = []
    card["incidents"] = []
    return card


def _end(link: ServiceLink, incoming: bool) -> dict:
    other = link.source if incoming else link.target
    return {"id": other.id, "name": other.name, "kind": link.kind, "link_id": link.id}


def endpoint_row(endpoint: ApiEndpoint) -> dict:
    service = endpoint.service
    return {
        "id": endpoint.id,
        "method": endpoint.method,
        "path": endpoint.path,
        "description": endpoint.description,
        "auth": endpoint.auth,
        "sample": endpoint.sample,
        "service": {"id": service.id, "name": service.name},
        "repository": None if service.repository is None else {
            "name": service.repository.name,
            "url": service.repository.url,
        },
    }


def check_row(check: HealthDefinition) -> dict:
    latest = max(check.results, key=lambda row: row.checked_at) if check.results else None
    return {
        "id": check.id,
        "name": check.name,
        "kind": check.kind,
        "target": check.target,
        "service": {"id": check.service.id, "name": check.service.name},
        "last_result": None if latest is None else {
            "status": latest.status,
            "http_status": latest.http_status,
            "response_ms": latest.response_ms,
            "detail": latest.detail,
            "checked_at": latest.checked_at,
        },
    }

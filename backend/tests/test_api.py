import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ESI_API_TOKEN"] = ""

from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app

init_db()
client = TestClient(app)


def test_staging_sample_is_not_a_health_result():
    overview = client.get("/api/overview", params={"environment": "staging"}).json()
    assert overview["sample"] is True
    assert overview["counts"]["health_results"] == 0
    assert overview["health"]["pass"] == 0
    assert overview["health"]["unknown"] >= 1


def test_production_is_not_connected_and_has_no_map():
    graph = client.get("/api/architecture", params={"environment": "production"}).json()
    assert graph["connected"] is False
    assert graph["nodes"] == []


def test_manual_service_is_not_sample_and_health_stays_unknown():
    created = client.post("/api/services", json={
        "name": "Billing API",
        "service_type": "backend",
        "environment_id": "staging",
        "team_name": "Billing",
        "repository_name": "billing",
        "repository_url": "https://gitlab.example/billing",
        "tech_stack": "Python",
    })
    assert created.status_code == 201
    body = created.json()
    assert body["sample"] is False
    assert body["health_status"] == "unknown"
    assert body["health_source"] == "not_checked"
    assert body["ownership_source"] == "manual"
    detail = client.get(f"/api/services/{body['id']}").json()
    assert detail["repository"]["url"] == "https://gitlab.example/billing"
    assert detail["deployments"] == []


def test_production_registration_is_refused():
    refused = client.post("/api/services", json={"name": "Live", "service_type": "web", "environment_id": "production"})
    assert refused.status_code == 409


def test_flow_follows_registered_links_only():
    flow = client.get("/api/flows/svc-forge").json()
    names = [step["name"] for step in flow["steps"]]
    assert names[0] == "FORGE"
    assert "Frontend_Test" in names
    assert flow["note"].startswith("Downstream walk")


def test_deployments_stay_empty_until_a_sha_is_verified():
    body = client.get("/api/deployments").json()
    assert body["deployments"] == []
    assert "merge is not a deployment" in body["note"]


def test_search_repository_draws_that_repo_and_leaves_health_unchecked(monkeypatch):
    import json

    def fake(url, headers):
        if url.endswith("/repos/acme/shop"):
            return 200, json.dumps({
                "description": "Storefront",
                "default_branch": "main",
                "language": "TypeScript",
                "owner": {"login": "acme"},
            }).encode()
        if "/git/trees/" in url:
            return 200, json.dumps({"tree": [
                {"path": "package.json", "type": "blob"},
                {"path": "frontend/package.json", "type": "blob"},
                {"path": "api/pyproject.toml", "type": "blob"},
                {"path": "docker-compose.yml", "type": "blob"},
                {"path": "api/openapi.json", "type": "blob"},
            ]}).encode()
        if "docker-compose.yml" in url:
            return 200, b"services:\n  api:\n    depends_on:\n      - db\n  db:\n    image: postgres:16\n"
        if "openapi.json" in url:
            return 200, b'{"paths": {"/health": {"get": {}}}}'
        return 404, b"{}"

    monkeypatch.setattr("app.discover.http_get", fake)
    created = client.post("/api/repositories/search", json={"url": "https://github.com/acme/shop"})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["repository"]["url"] == "https://github.com/acme/shop"
    assert body["service_count"] >= 3
    assert "ghp_" not in created.text
    graph = client.get("/api/architecture", params={"repository_id": body["repository"]["id"]}).json()
    names = {node["name"] for node in graph["nodes"]}
    assert {"shop", "frontend", "api", "db"} <= names
    assert graph["sample"] is False
    assert all(node["health_status"] == "unknown" for node in graph["nodes"])
    kinds = {edge["kind"] for edge in graph["edges"]}
    assert "reads" in kinds or "calls" in kinds
    sample = client.get("/api/architecture").json()
    assert any(node["name"] == "FORGE" for node in sample["nodes"])


def test_search_does_not_call_an_example_host(monkeypatch):
    def boom(url, headers):
        raise AssertionError(url)

    monkeypatch.setattr("app.discover.http_get", boom)
    refused = client.post("/api/repositories/search", json={"url": "https://gitlab.example/group/app"})
    assert refused.status_code == 422


def test_health_check_records_a_real_get_and_refuses_example(monkeypatch):
    created = client.post("/api/services", json={
        "name": "Shop API",
        "service_type": "backend",
        "environment_id": "staging",
        "repository_name": "acme/health-shop",
        "repository_url": "https://github.com/acme/health-shop",
    })
    assert created.status_code == 201
    repository_id = created.json()["repository"]["id"]

    def boom(url):
        raise AssertionError(url)

    monkeypatch.setattr("app.health.http_probe", boom)
    refused = client.post("/api/health-checks/run", json={"repository_id": repository_id, "base_url": "https://api.example.com/health"})
    assert refused.status_code == 422

    def fake(url):
        assert url == "http://127.0.0.1:9/health"
        return 200, 12, ""

    monkeypatch.setattr("app.health.http_probe", fake)
    ran = client.post("/api/health-checks/run", json={"repository_id": repository_id, "base_url": "http://127.0.0.1:9/health"})
    assert ran.status_code == 200, ran.text
    body = ran.json()
    assert body["executed"] is True
    assert body["checks"][0]["last_result"]["status"] == "pass"
    assert body["checks"][0]["last_result"]["http_status"] == 200
    graph = client.get("/api/architecture", params={"repository_id": repository_id}).json()
    assert any(node["health_status"] == "pass" for node in graph["nodes"])


def test_redirect_is_a_warning_not_a_failure(monkeypatch):
    from app.health import _judge

    assert _judge(200) == "pass"
    assert _judge(301) == "warning"
    assert _judge(404) == "warning"
    assert _judge(503) == "fail"
    assert _judge(None) == "fail"
    monkeypatch.setattr("app.health.http_probe", lambda url: (301, 20, ""))
    created = client.post("/api/services", json={
        "name": "Redirect API",
        "service_type": "backend",
        "environment_id": "staging",
        "repository_name": "acme/redirect-shop",
        "repository_url": "https://github.com/acme/redirect-shop",
    })
    ran = client.post("/api/health-checks/run", json={
        "repository_id": created.json()["repository"]["id"],
        "base_url": "http://127.0.0.1:9/health",
    })
    assert ran.status_code == 200
    result = ran.json()["checks"][0]["last_result"]
    assert result["status"] == "warning"
    assert result["http_status"] == 301
    assert "Redirect" in result["detail"]


def test_github_redirect_stays_on_github():
    from app.discover import _same_service_redirect

    moved = _same_service_redirect(
        "https://api.github.com/repos/old/name",
        "https://api.github.com/repos/new/name",
    )
    assert moved == "https://api.github.com/repos/new/name"
    assert _same_service_redirect("https://api.github.com/repos/old/name", "https://evil.example/steal") is None
    assert _same_service_redirect("https://api.github.com/repos/old/name", "http://api.github.com/repos/new/name") is None


def test_github_rate_limit_is_explained():
    from fastapi import HTTPException

    from app.discover import _json

    try:
        _json(403, b'{"message":"API rate limit exceeded for 127.0.0.1"}', "GitHub")
    except HTTPException as exc:
        assert exc.status_code == 403
        assert "rate limit" in exc.detail.lower()
    else:
        raise AssertionError("expected a rate-limit refusal")


def test_compose_build_merges_the_folder_and_web_is_frontend(monkeypatch):
    import json

    compose = """services:
  db:
    image: postgres:16
    ports:
      - "5432:5432"
  api:
    build: ./backend
    ports:
      - "8020:8020"
    depends_on:
      - db
  web:
    build: ./frontend
    ports:
      - "5173:5173"
    depends_on:
      - api
"""

    def fake(url, headers):
        if url.endswith("/repos/QAPournima/engineering-system-intelligence"):
            return 200, json.dumps({
                "description": "Dashboard",
                "default_branch": "main",
                "language": "Python",
                "owner": {"login": "QAPournima"},
            }).encode()
        if "/git/trees/" in url:
            return 200, json.dumps({"tree": [
                {"path": "backend/pyproject.toml", "type": "blob"},
                {"path": "backend/Dockerfile", "type": "blob"},
                {"path": "frontend/package.json", "type": "blob"},
                {"path": "frontend/Dockerfile", "type": "blob"},
                {"path": "docker-compose.yml", "type": "blob"},
            ]}).encode()
        if "docker-compose.yml" in url:
            return 200, compose.encode()
        return 404, b"{}"

    monkeypatch.setattr("app.discover.http_get", fake)
    created = client.post(
        "/api/repositories/search",
        json={"url": "https://github.com/QAPournima/engineering-system-intelligence"},
    )
    assert created.status_code == 200, created.text
    graph = client.get("/api/architecture", params={"repository_id": created.json()["repository"]["id"]}).json()
    by_name = {node["name"]: node for node in graph["nodes"]}
    assert set(by_name) == {"api / backend", "web / frontend", "db", "engineering-system-intelligence"}
    assert by_name["web / frontend"]["service_type"] == "frontend"
    assert by_name["api / backend"]["service_type"] == "internal_api"
    assert by_name["db"]["service_type"] == "database"
    assert by_name["engineering-system-intelligence"]["service_type"] == "repository"
    ids = {node["name"]: node["id"] for node in graph["nodes"]}
    pairs = {(edge["source"], edge["target"], edge["kind"]) for edge in graph["edges"]}
    assert (ids["web / frontend"], ids["api / backend"], "calls") in pairs
    assert (ids["api / backend"], ids["db"], "reads") in pairs


def test_settings_do_not_return_token_values():
    body = client.get("/api/settings").json()
    assert body["integrations"]["gitlab"] is False
    assert body["integrations"]["datadog"] is False
    assert body["integrations"]["github"] is False
    assert "gho_" not in str(body)
    assert "glpat-" not in str(body)
    assert "ghp_" not in str(body)

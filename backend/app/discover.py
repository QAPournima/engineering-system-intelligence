"""Read a GitHub or GitLab repository and turn its files into services. Read-only."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin, urlparse

import httpx
from fastapi import HTTPException
from sqlalchemy import delete as sql_delete
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ApiEndpoint, HealthDefinition, Repository, Service, ServiceLink
from app.seed import new_id

SKIP = {"node_modules", "vendor", "dist", ".git", "venv", ".venv", "site-packages", "__pycache__"}
MANIFESTS = {
    "package.json": ("frontend", "Node.js", 5),
    "pyproject.toml": ("backend", "Python", 5),
    "go.mod": ("backend", "Go", 5),
    "Cargo.toml": ("backend", "Rust", 5),
    "pom.xml": ("backend", "Java", 4),
    "build.gradle": ("backend", "Java", 4),
    "Gemfile": ("backend", "Ruby", 4),
    "composer.json": ("backend", "PHP", 4),
    "requirements.txt": ("backend", "Python", 3),
    "Dockerfile": ("backend", "Docker", 2),
}


@dataclass
class FoundService:
    key: str
    name: str
    kind: str
    stack: str
    description: str
    depends: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)


@dataclass
class FoundEndpoint:
    service_key: str
    method: str
    path: str


def http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
    current = url
    with httpx.Client(timeout=20.0, follow_redirects=False) as client:
        response = client.get(current, headers=headers)
        for _ in range(3):
            if response.status_code not in {301, 302, 307, 308}:
                break
            nxt = _same_service_redirect(current, response.headers.get("location") or "")
            if nxt is None:
                break
            current = nxt
            response = client.get(current, headers=headers)
        return response.status_code, response.content


def _same_service_redirect(current: str, location: str) -> str | None:
    nxt = urljoin(current, location.strip())
    parsed = urlparse(nxt)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not _redirect_allowed(host):
        return None
    return nxt


def _redirect_allowed(host: str) -> bool:
    if host in {"api.github.com", "codeload.github.com", "raw.githubusercontent.com", "objects.githubusercontent.com", "github.com", "gitlab.com"}:
        return True
    gitlab = (urlparse(settings.gitlab_api_base).hostname or "").lower()
    return bool(gitlab) and host == gitlab


def parse_git_url(raw: str) -> dict:
    text = (raw or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail="Paste a GitHub or GitLab repository URL")
    if "://" not in text:
        text = f"https://github.com/{text}"
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if parsed.scheme != "https" or not host or host.endswith(".example") or host == "example" or host.endswith(".example.com") or host == "example.com":
        raise HTTPException(status_code=422, detail="Use an https GitHub or GitLab repository URL")
    parts = [part for part in parsed.path.split("/") if part]
    if parts and parts[-1].endswith(".git"):
        parts[-1] = parts[-1][:-4]
    if host == "github.com":
        if len(parts) < 2 or parts[0] in {"topics", "settings", "marketplace"}:
            raise HTTPException(status_code=422, detail="That GitHub URL is not a repository")
        owner, name = parts[0], parts[1]
        return {"host": "github", "owner": owner, "name": name, "full_name": f"{owner}/{name}", "url": f"https://github.com/{owner}/{name}"}
    if host == "gitlab.com" or _allowed_gitlab(host):
        cut = len(parts)
        for marker in ("-", "tree", "blob", "commit"):
            if marker in parts:
                cut = parts.index(marker)
                break
        parts = parts[:cut]
        if len(parts) < 2:
            raise HTTPException(status_code=422, detail="That GitLab URL is not a repository")
        return {"host": "gitlab", "owner": parts[0], "name": parts[-1], "full_name": "/".join(parts), "url": f"https://{host}/{'/'.join(parts)}", "api_host": host}
    raise HTTPException(status_code=422, detail="Use a github.com or gitlab.com repository URL")


def discover(raw_url: str) -> dict:
    repo = parse_git_url(raw_url)
    if repo["host"] == "github":
        meta, paths, files = _github(repo)
    else:
        meta, paths, files = _gitlab(repo)
    services, endpoints = _components(repo, meta, paths, files)
    return {"repository": {**repo, **meta}, "services": services, "endpoints": endpoints}


def save_discovery(db: Session, found: dict) -> Repository:
    info = found["repository"]
    repo = db.scalar(select(Repository).where(Repository.url == info["url"]))
    if repo is None:
        repo = Repository(
            id=new_id("repo"),
            name=info["full_name"],
            url=info["url"],
            default_branch=info.get("branch") or "main",
        )
        db.add(repo)
        db.flush()
    else:
        repo.name = info["full_name"]
        repo.default_branch = info.get("branch") or repo.default_branch
    previous = db.scalars(select(Service).where(Service.repository_id == repo.id, Service.sample.is_(False))).all()
    previous_ids = [row.id for row in previous]
    if previous_ids:
        db.execute(sql_delete(ServiceLink).where((ServiceLink.source_id.in_(previous_ids)) | (ServiceLink.target_id.in_(previous_ids))))
        for row in previous:
            db.delete(row)
        db.flush()
    keys: dict[str, Service] = {}
    for index, item in enumerate(found["services"]):
        service = Service(
            id=new_id("svc"),
            environment_id="staging",
            name=item.name,
            description=item.description,
            service_type=item.kind,
            repository_id=repo.id,
            technical_owner=info.get("owner") or "",
            tech_stack=item.stack,
            health_status="unknown",
            health_source="not_checked",
            ownership_source="discovered",
            sample=False,
            position_x=40 + (index % 3) * 280,
            position_y=40 + (index // 3) * 170,
        )
        db.add(service)
        keys[item.key] = service
    db.flush()
    for item in found["services"]:
        source = keys[item.key]
        for dep in item.depends:
            target = _resolve_target(keys, found["services"], dep)
            if target is None or target.id == source.id:
                continue
            kind = "reads" if target.service_type in {"database", "queue"} else "calls"
            db.add(ServiceLink(id=new_id("lnk"), environment_id="staging", source_id=source.id, target_id=target.id, kind=kind))
    for item in found["endpoints"]:
        service = keys.get(item.service_key)
        if service is None:
            continue
        db.add(ApiEndpoint(
            id=new_id("api"), service_id=service.id, method=item.method, path=item.path,
            description="Declared in the repository.", auth="", sample=False,
        ))
        if item.path.rstrip("/").endswith("/health") or item.path.rstrip("/").endswith("/healthz"):
            db.add(HealthDefinition(id=new_id("chk"), service_id=service.id, name=f"{item.method} {item.path}", kind="http", target=item.path))
    db.commit()
    db.refresh(repo)
    return repo


def _resolve_target(keys: dict[str, Service], services: list[FoundService], dep: str) -> Service | None:
    if dep in keys:
        return keys[dep]
    needle = dep.strip().lower()
    for item in services:
        labels = {item.name.lower(), *(alias.lower() for alias in item.aliases)}
        leaf = item.key.rsplit("/", 1)[-1].lower()
        if needle in labels or (leaf and needle == leaf):
            found = keys.get(item.key)
            if found is not None:
                return found
    return _by_name(keys, dep)


def _by_name(keys: dict[str, Service], name: str) -> Service | None:
    needle = name.strip().lower()
    for service in keys.values():
        if service.name.lower() == needle:
            return service
    return None


def _allowed_gitlab(host: str) -> bool:
    base = urlparse(settings.gitlab_api_base).hostname or ""
    return bool(base) and base.lower() == host


def _github(repo: dict) -> tuple[dict, list[str], dict[str, str]]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "engineering-system-intelligence", "X-GitHub-Api-Version": "2022-11-28"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    status, body = http_get(f"https://api.github.com/repos/{repo['full_name']}", headers)
    payload = _json(status, body, "GitHub")
    branch = payload.get("default_branch") or "main"
    status, body = http_get(f"https://api.github.com/repos/{repo['full_name']}/git/trees/{quote(branch)}?recursive=1", headers)
    tree = _json(status, body, "GitHub")
    paths = [item["path"] for item in tree.get("tree", []) if item.get("type") == "blob"]
    files = {}
    raw_headers = dict(headers)
    raw_headers["Accept"] = "application/vnd.github.raw"
    for path in _interesting(paths):
        status, body = http_get(f"https://api.github.com/repos/{repo['full_name']}/contents/{quote(path)}?ref={quote(branch)}", raw_headers)
        if status == 200:
            files[path] = body.decode("utf-8", errors="replace")
    owner = (payload.get("owner") or {}).get("login") or repo["owner"]
    return {"branch": branch, "owner": owner, "description": payload.get("description") or "", "language": payload.get("language") or ""}, paths, files


def _gitlab(repo: dict) -> tuple[dict, list[str], dict[str, str]]:
    host = repo.get("api_host") or "gitlab.com"
    headers = {"User-Agent": "engineering-system-intelligence"}
    if settings.gitlab_token:
        headers["PRIVATE-TOKEN"] = settings.gitlab_token
    project = quote(repo["full_name"], safe="")
    status, body = http_get(f"https://{host}/api/v4/projects/{project}", headers)
    payload = _json(status, body, "GitLab")
    branch = payload.get("default_branch") or "main"
    project_id = payload["id"]
    paths: list[str] = []
    page = 1
    while page <= 5:
        status, body = http_get(
            f"https://{host}/api/v4/projects/{project_id}/repository/tree?recursive=true&per_page=100&page={page}&ref={quote(branch)}",
            headers,
        )
        rows = _json(status, body, "GitLab")
        if not isinstance(rows, list) or not rows:
            break
        paths.extend(item["path"] for item in rows if item.get("type") == "blob")
        if len(rows) < 100:
            break
        page += 1
    files = {}
    for path in _interesting(paths):
        status, body = http_get(
            f"https://{host}/api/v4/projects/{project_id}/repository/files/{quote(path, safe='')}/raw?ref={quote(branch)}",
            headers,
        )
        if status == 200:
            files[path] = body.decode("utf-8", errors="replace")
    owner = (payload.get("namespace") or {}).get("full_path") or repo["owner"]
    return {"branch": branch, "owner": owner, "description": payload.get("description") or "", "language": ""}, paths, files


def _json(status: int, body: bytes, source: str):
    if status == 404:
        raise HTTPException(status_code=404, detail=f"{source} could not find that repository. A private repository needs a token in the environment.")
    if status in {401, 403}:
        raise HTTPException(status_code=403, detail=_refusal(body, source))
    if status != 200:
        raise HTTPException(status_code=502, detail=f"{source} returned {status} while reading the repository.")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=502, detail=f"{source} returned a response that was not JSON.") from exc


def _refusal(body: bytes, source: str) -> str:
    try:
        message = str(json.loads(body).get("message") or "")
    except json.JSONDecodeError:
        message = ""
    if "rate limit" in message.lower():
        return f"{source} rate limit is used up for this machine. Wait and search again, or set a read-only token in the environment."
    return f"{source} refused the read. A private repository needs a read-only token in the environment."


def _interesting(paths: list[str]) -> list[str]:
    chosen = []
    for path in paths:
        name = path.rsplit("/", 1)[-1].lower()
        if name in {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml", "openapi.yaml", "openapi.yml", "openapi.json", "swagger.json"}:
            if path.count("/") <= 3:
                chosen.append(path)
        if len(chosen) == 6:
            break
    return chosen


def _components(repo: dict, meta: dict, paths: list[str], files: dict[str, str]) -> tuple[list[FoundService], list[FoundEndpoint]]:
    grouped: dict[str, FoundService] = {}
    rank_of: dict[str, int] = {}
    for path in paths:
        if any(part in SKIP for part in path.split("/")):
            continue
        if path.count("/") > 3:
            continue
        filename = path.rsplit("/", 1)[-1]
        spec = MANIFESTS.get(filename)
        if spec is None:
            continue
        kind, stack, rank = spec
        directory = path.rsplit("/", 1)[0] if "/" in path else ""
        name = repo["name"] if directory == "" else directory.split("/")[-1]
        folder = name.lower()
        if folder in {"frontend", "web", "ui", "client", "app"}:
            kind = "frontend"
        elif "api" in folder or folder in {"server", "backend"}:
            kind = "internal_api" if "api" in folder else "backend"
        current = grouped.get(directory)
        if current is None:
            grouped[directory] = FoundService(directory or "__root__", name, kind, stack, meta.get("description") or f"{name} from {repo['full_name']}")
            rank_of[directory] = rank
        else:
            if stack not in current.stack:
                current.stack = f"{current.stack}, {stack}"
            if rank > rank_of.get(directory, 0):
                current.kind = kind
                rank_of[directory] = rank
    compose = _compose_services(files)
    for item in compose:
        directory = _folder_for_build(item["build"], grouped)
        match = grouped.get(directory) if directory is not None else None
        if match is None:
            match = next((row for row in grouped.values() if row.name.lower() == item["name"].lower() or item["name"].lower() in {alias.lower() for alias in row.aliases}), None)
        role = _role(item["name"], item["build"], item["ports"], item["image"], None if match is None else match.kind)
        if match is None:
            match = FoundService(
                f"compose:{item['name']}", item["name"], role,
                _join_stack(item["image"], "Docker Compose"),
                meta.get("description") or item["name"], [],
            )
            grouped[match.key] = match
        else:
            folder_name = match.name
            _remember(match, item["name"])
            _remember(match, folder_name)
            if folder_name.lower() != item["name"].lower():
                match.name = f"{item['name']} / {folder_name}"
            match.kind = role
            match.stack = _join_stack(match.stack, item["image"])
            match.stack = _join_stack(match.stack, "Docker Compose")
        match.depends = item["depends"]
    if not grouped:
        grouped[""] = FoundService("__root__", repo["name"], "repository", meta.get("language") or "Git", meta.get("description") or repo["full_name"])
    elif "" not in grouped and "__root__" not in grouped:
        grouped["__root__"] = FoundService("__root__", repo["name"], "repository", meta.get("language") or "Git", meta.get("description") or repo["full_name"])
    hub = grouped.get("") or grouped.get("__root__")
    if hub is not None:
        linked = set(hub.depends)
        for row in grouped.values():
            if row.key != hub.key and row.key not in linked and row.name not in linked:
                hub.depends.append(row.key)
    endpoints = _endpoints(paths, files, grouped)
    return list(grouped.values()), endpoints


def _compose_services(files: dict[str, str]) -> list[dict]:
    text = ""
    for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        if name in files:
            text = files[name]
            break
        nested = next((body for path, body in files.items() if path.endswith("/" + name)), "")
        if nested:
            text = nested
            break
    if not text:
        return []
    return _parse_compose(text)


UI_NAMES = {"web", "ui", "client", "frontend", "www"}
UI_PORTS = {"3000", "4173", "4200", "5173"}


def _parse_compose(text: str) -> list[dict]:
    services: list[dict] = []
    current: dict | None = None
    in_services = False
    mode = ""
    mode_indent = 0
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        if indent == 0 and stripped == "services:":
            in_services = True
            current = None
            mode = ""
            continue
        if indent == 0 and stripped.endswith(":"):
            in_services = False
            current = None
            mode = ""
            continue
        if not in_services:
            continue
        if mode and indent <= mode_indent:
            mode = ""
        if indent <= 2 and stripped.endswith(":") and not stripped.startswith("-"):
            current = {"name": stripped[:-1].strip("\"'"), "depends": [], "image": "", "build": "", "ports": []}
            services.append(current)
            mode = ""
            continue
        if current is None:
            continue
        if mode == "depends":
            if stripped.startswith("- "):
                current["depends"].append(stripped[2:].split()[0].strip("\"'"))
            elif stripped.endswith(":") and " " not in stripped[:-1]:
                current["depends"].append(stripped[:-1].strip("\"'"))
            continue
        if mode == "ports" and stripped.startswith("- "):
            port = _published_port(stripped[2:])
            if port:
                current["ports"].append(port)
            continue
        if mode == "build" and stripped.startswith("context:"):
            current["build"] = stripped.split(":", 1)[1].strip().strip("\"'")
            continue
        if stripped.startswith("image:"):
            current["image"] = stripped.split(":", 1)[1].strip().strip("\"'")
        elif stripped.startswith("build:"):
            value = stripped.split(":", 1)[1].strip().strip("\"'")
            if value:
                current["build"] = value
            else:
                mode = "build"
                mode_indent = indent
        elif stripped.startswith("ports:"):
            mode = "ports"
            mode_indent = indent
        elif stripped.startswith("depends_on:"):
            mode = "depends"
            mode_indent = indent
    return services


def _published_port(token: str) -> str:
    text = token.strip().strip("\"'")
    parts = [part for part in text.split(":") if part]
    if len(parts) >= 2:
        return parts[-2]
    return parts[0] if parts else ""


def _context_key(build: str) -> str:
    text = build.strip().strip("\"'")
    if text.startswith("./"):
        text = text[2:]
    return text.strip("/")


def _folder_for_build(build: str, grouped: dict[str, FoundService]) -> str | None:
    key = _context_key(build)
    if not key or key == ".":
        return None
    if key in grouped:
        return key
    leaf = key.split("/")[-1]
    for directory in grouped:
        if directory and directory.split("/")[-1] == leaf:
            return directory
    return None


def _role(name: str, build: str, ports: list[str], image: str, folder_kind: str | None) -> str:
    image_kind = _type_from_image(image)
    if image_kind:
        return image_kind
    folder = _context_key(build).split("/")[-1].lower() if build else ""
    low = name.lower()
    if low in UI_NAMES or folder in UI_NAMES or any(port in UI_PORTS for port in ports):
        return "frontend"
    if "api" in low or "api" in folder:
        return "internal_api"
    if low in {"server", "backend"} or folder in {"server", "backend"}:
        return "backend"
    if folder_kind:
        return folder_kind
    return "backend"


def _remember(service: FoundService, label: str) -> None:
    if label and label.lower() not in {service.name.lower(), *(alias.lower() for alias in service.aliases)}:
        service.aliases.append(label)


def _join_stack(current: str, extra: str) -> str:
    parts = [part.strip() for part in current.split(",") if part.strip()]
    if extra and extra not in parts:
        parts.append(extra)
    return ", ".join(parts)


def _type_from_image(image: str) -> str | None:
    low = image.lower()
    if any(word in low for word in ("postgres", "mysql", "mariadb", "mongo", "redis", "sqlite")):
        return "database"
    if any(word in low for word in ("rabbit", "kafka", "nats")):
        return "queue"
    return None


def _endpoints(paths: list[str], files: dict[str, str], grouped: dict[str, FoundService]) -> list[FoundEndpoint]:
    found: list[FoundEndpoint] = []
    for path, text in files.items():
        name = path.rsplit("/", 1)[-1].lower()
        if name not in {"openapi.yaml", "openapi.yml", "openapi.json", "swagger.json"}:
            continue
        directory = path.rsplit("/", 1)[0] if "/" in path else ""
        service_key = _nearest(directory, grouped)
        for method, route in _routes(text)[:40]:
            found.append(FoundEndpoint(service_key, method, route))
    return found


def _nearest(directory: str, grouped: dict[str, FoundService]) -> str:
    if directory in grouped:
        return grouped[directory].key
    best = ""
    for key in grouped:
        if key in {"__root__"} or key.startswith("compose:"):
            continue
        if directory.startswith(key) and len(key) >= len(best):
            best = key
    if best:
        return grouped[best].key
    return "__root__" if "__root__" in grouped else next(iter(grouped))


def _routes(text: str) -> list[tuple[str, str]]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = None
    if isinstance(payload, dict) and isinstance(payload.get("paths"), dict):
        rows = []
        for route, methods in payload["paths"].items():
            if isinstance(methods, dict):
                for method in methods:
                    if method.lower() in {"get", "post", "put", "patch", "delete"}:
                        rows.append((method.upper(), route))
        return rows
    rows = []
    current = ""
    in_paths = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == "paths:":
            in_paths = True
            continue
        if not in_paths:
            continue
        if line and not line.startswith(" "):
            break
        if stripped.startswith("/") and stripped.endswith(":"):
            current = stripped[:-1].strip("\"'")
        elif current and stripped.split(":")[0] in {"get", "post", "put", "patch", "delete"}:
            rows.append((stripped.split(":")[0].upper(), current))
    return rows

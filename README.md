# Engineering System Intelligence

Engineering System Intelligence reads a Git repository and shows how that project is put together. Paste a GitHub or GitLab URL, and the dashboard draws the services it can see in the files, the calls between them, the declared API paths, and the owner recorded by the Git host.

The purpose is to answer three questions about a repository:

- What are the parts of this project?
- How do those parts call each other?
- Is a running address for this project actually answering?

A repository search is not a live outage report. Health appears only after you run a check against an address where the project is running.

## What a search shows

The search reads the repository. It does not clone it onto the server and it does not run its code. From the file tree it records services, links, OpenAPI paths, and the repository owner.

| Page | What it shows |
| --- | --- |
| Overview | Counts for the repository you searched |
| Architecture Explorer | Services and the arrows between them |
| Service Registry | The services found in the repository |
| API Explorer | Paths declared in an OpenAPI file |
| Data Flow Explorer | A walk of the registered links |
| Health Monitoring | Read-only GET checks against an address you enter |
| Repository Ownership | The owner recorded when the repository was read |

## Health results

Pass means the address returned a success status. Warning means the server is up, but that path redirected or was rejected. Fail means the address did not answer, or the server returned an error. A redirect is not treated as a failure.

## What this project does not claim

A merge is not a deployment. Deployment history stays empty until a deployed commit SHA is verified. Error intelligence does not invent an incident from a status code. Token values are never returned by the API and are not stored in this repository.

## Run locally

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8020
```

```bash
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. The API listens on http://127.0.0.1:8020 and has no home page of its own.

Copy `.env.example` to `.env` only on your machine. Leave every token empty. Set `GITHUB_TOKEN` or `GITLAB_TOKEN` when you need to read a private repository or when GitHub's anonymous limit is used up. Do not commit `.env`.

Docker starts a local Postgres database. The database password in `docker-compose.yml` is for that local database only.

```bash
docker compose up --build
```

## Tests

```bash
cd backend
.venv/bin/python -m pytest
```

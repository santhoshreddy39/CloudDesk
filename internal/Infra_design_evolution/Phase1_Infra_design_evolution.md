# Phase 1 — Infrastructure Design Evolution

## Scope and status

This file describes the infrastructure and component wiring for Phase 1, from
the initial project skeleton through subtasks P1-1 to P1-4. It focuses on how the
local service is started and how an HTTP request is routed.

**Phase 1 does not contain Dockerfiles or a Docker Compose network.** The Docker
diagram near the end is the planned topology from the project architecture, not
an implemented Phase 1 deployment. Future phases should have their own files in
`internal/Infra_design_evolution/` so that each phase records its own design
changes.

## Starting point — before Phase 1

The repository began as a basic Python project. It did not yet have a running
web server, API routes, middleware, health checks, or an infrastructure network.

```mermaid
flowchart LR
    Developer["Developer"] --> Project["Python project skeleton"]
    Project --> Source["Source package"]
```

At this point, there was no request path to trace: a browser or monitor could not
call a CloudDesk API.

## P1-1 — Settings and logging

The first subtask added configuration and logging building blocks. They could be
used by the service as it was wired in the next subtask.

```mermaid
flowchart LR
    Env["Environment variables or local .env"] --> Settings["Settings loader"]
    Settings --> Cached["Cached settings for this process"]

    AppLog["Application log record"] --> Formatter["JSON log formatter"]
    RequestContext["Request/workflow IDs when available"] --> Formatter
    Formatter --> Stdout["Process standard output"]
```

- Settings are read from environment variables or `.env`; calling code uses a
  cached settings object.
- Log entries are structured as JSON and can include request and workflow IDs
  when those contexts are set.
- Secrets and URL passwords are masked when settings are serialized.

**Infrastructure change:** configuration and log formatting became shared
building blocks, but there was still no web request path or network endpoint.

## P1-2 — HTTP application, health routes, and request tracking

P1-2 added the FastAPI application and connected request tracking and CORS.
The actual Phase 1 request path is:

```mermaid
flowchart LR
    Caller["Browser, monitor, or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS middleware"]
    CORS --> FastAPI["FastAPI application"]
    FastAPI --> Health["Health router"]

    Settings["Runtime settings"] --> CORS
    Settings --> Readiness["Readiness configuration checks"]
    Health --> Readiness

    RequestID -. "sets request context for logs" .-> JsonLogs["JSON logs to stdout"]

    FastAPI -->|"response"| CORS
    CORS -->|"response"| RequestID
    RequestID -->|"X-Request-ID"| Caller
```

### Request and response routing

1. The request enters `RequestIdMiddleware`, which accepts a safe caller-provided
   `X-Request-ID` or creates a UUID.
2. The middleware binds that ID to the logging context for this request.
3. The request passes through CORS and then into FastAPI's route handling.
4. The health router handles `/health`, `/health/live`, or `/health/ready`.
5. On the way back out, CORS adds its browser-related response headers and the
   request-ID middleware adds `X-Request-ID` to the response.

The request-ID layer is outside CORS in the Phase 1 app, so it can also attach the
header to CORS preflight responses. The health API does not require the browser
frontend; it can also be called directly by an operator or a hosting probe.

### What the health routes check

| Route | Purpose |
|---|---|
| `/health` | Reports the service name, version, and configured environment. |
| `/health/live` | Reports whether the web process is alive; it does not inspect dependencies. |
| `/health/ready` | Checks whether the configured database, Redis, vector store, and LLM choices look usable. |

`/health/ready` checks configuration values, not live connectivity. For example,
it does not open a database connection to prove that the database is reachable.

**Infrastructure change:** CloudDesk now has a local HTTP entry point and
consistent request tracking, but it still has only health routes. Phase 1 does
not yet add rate limiting, audit middleware, authentication, or ticket routes.

## P1-3 — Offline test infrastructure

P1-3 added an isolated test path. Pytest loads `tests/conftest.py` before test
modules import the application, so the app sees offline settings from the start.

```mermaid
flowchart LR
    Developer["Developer"] --> Pytest["pytest"]
    Pytest --> PytestConfig["pytest configuration"]
    PytestConfig --> Conftest["tests/conftest.py"]
    Conftest --> OfflineSettings["Offline environment values"]
    OfflineSettings --> ImportApp["Import application"]
    ImportApp --> TestApp["FastAPI app under test"]
    Pytest --> Cases["Unit and API test cases"]
    Cases --> TestApp
```

The harness configures the fake LLM, memory vector store, fake Redis setting,
temporary SQLite URL, and in-memory checkpoint setting. It disables external
tracing and removes common provider API keys. These are configuration values for
testing; Phase 1 does not yet implement or connect to the database, Redis, vector
store, or LLM services.

Tests run against the application without Docker or external service calls. The
temporary database URL provides an isolated location if a test needs SQLite.

**Infrastructure change:** there is now a repeatable, offline verification lane
beside the local web-service lane.

## P1-4 — Developer commands and environment template

P1-4 added a Makefile as a small entry point for common local operations and an
`.env.example` template listing the supported settings.

```mermaid
flowchart TB
    Developer["Developer"] --> Make["Makefile"]

    Make --> Setup["setup"]
    Setup --> Uv["uv sync --no-install-project"]
    Uv --> Venv["Local virtual environment"]
    EnvExample[".env.example"] --> Copy["Copy only when .env is absent"]
    Setup --> Copy
    Copy --> LocalEnv["Local .env, ignored by Git"]

    Make --> BackendCommand["backend"]
    BackendCommand --> Uvicorn["Uvicorn"]
    Uvicorn --> App["FastAPI app on port 8000"]

    Make --> TestCommand["test"]
    TestCommand --> Pytest["pytest offline suite"]

    Make --> LintCommand["lint"]
    LintCommand --> Ruff["Ruff"]
```

- `make setup` installs the locked dependencies and does not overwrite an
  existing `.env`.
- `make backend` starts Uvicorn and serves the API on port 8000.
- `make test` runs the offline pytest suite.
- `make lint` checks Python code with Ruff.
- `.env.example` is safe to commit; the local `.env` is ignored.

**Infrastructure change:** developers have consistent commands for preparing,
starting, and checking the local service. This does not create containers or
deploy anything.

## End-of-Phase-1: implemented local wiring

This diagram summarizes the components that Phase 1 actually wires together:

```mermaid
flowchart TB
    subgraph LocalRuntime["Local Phase 1 runtime — no containers"]
        Caller["Caller or health probe"] --> RequestID["Request-ID middleware"]
        RequestID --> CORS["CORS"]
        CORS --> App["FastAPI app"]
        App --> Routes["Health routes"]
        App -->|"response"| CORS
        CORS -->|"response"| RequestID
        RequestID -->|"X-Request-ID"| Caller

        Settings["Cached settings from environment/.env"] --> CORS
        Settings --> Routes
        RequestID -. "request context" .-> Logs["JSON logs"]
        Logs --> Stdout["Standard output"]
    end

    subgraph LocalOperations["Developer operations"]
        Dev["Developer"] --> Commands["Makefile"]
        Commands --> Run["Uvicorn on :8000"]
        Run --> App
        Commands --> Tests["pytest + offline configuration"]
        Tests --> App
        Commands --> Lint["Ruff"]
        EnvTemplate[".env.example"] --> LocalEnv["Local .env if absent"]
        Commands --> LocalEnv
    end
```

In plain language: a developer starts one local API process. Calls enter through
request tracking and browser-origin checks, reach the health routes, and return
with a tracking ID. Logs go to standard output. Tests use a separate offline
configuration rather than requiring running databases or cloud services.

## Planned Docker networking — a later delivery phase

The project architecture describes a future Docker Compose topology. It is
included here to show how the Phase 1 local service can fit into the larger
system, **not** to claim that Docker networking has been implemented.

```mermaid
flowchart LR
    Browser["User browser"] -->|"published host port :3000"| Frontend["Frontend container"]
    Frontend -->|"private Compose network, backend :8000"| Backend["Backend container"]
    Backend -->|"private Compose network"| Redis["Redis container"]
    Backend -->|"private Compose network"| Qdrant["Qdrant container"]
    Backend -->|"local persistent files"| SQLiteFiles["data/: support.db and checkpoints.db"]
    Backend -->|"if configured"| Postgres["External PostgreSQL/Supabase"]
    Backend -->|"outbound API when configured"| LLM["LLM provider or fake"]

    Browser -. "does not connect directly" .-> Redis
    Browser -. "does not connect directly" .-> Qdrant
    Browser -. "does not receive server secrets" .-> LLM
```

In that planned design:

- The browser talks to the frontend through a host-published web port.
- The frontend calls the backend API over the Compose network.
- The backend, rather than the browser, communicates with Redis, Qdrant, and the
  selected LLM provider.
- For local Compose, SQLite and checkpoint files are stored under the host
  `data/` directory; a managed PostgreSQL database is an external service, not a
  browser-facing container.
- Credentials stay on the server side; they are not placed in browser code.
- Health checks and service startup ordering are intended to help Compose start
  dependencies before the services that use them. Redis and Qdrant use named
  volumes in the planned Compose setup.

The Compose file, Dockerfiles, and deployed network are later-phase work. Until
those files exist and are validated, the diagram above remains a target design.

## Phase 1 boundaries

Phase 1 does not yet connect the request path to ticket storage, customer
authentication, support workflows, or a frontend console. Later phases add those
components around this foundation. As that happens, this document should be
updated for Phase 1 only when its infrastructure design changes; each later phase
should receive its own `PhaseN_Infra_design_evolution.md` file.

## Source map

- Runtime wiring: [`main.py`](../../backend/app/main.py)
- Request routing: [`request_id.py`](../../backend/app/middleware/request_id.py)
- Health routes: [`health.py`](../../backend/app/api/health.py)
- Settings and logs: [`config.py`](../../backend/app/core/config.py),
  [`logging.py`](../../backend/app/core/logging.py)
- Test environment: [`conftest.py`](../../tests/conftest.py)
- Developer commands: [`Makefile`](../../Makefile)
- Phase plan: [`PLAN_PHASE.md`](../../PLAN_PHASE.md)
- Target architecture: [`ARCHITECTURE.md`](../../docs/ARCHITECTURE.md)

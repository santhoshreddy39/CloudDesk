# Phase 1 — Project System Design Evolution

## Purpose

This document shows how CloudDesk's design grew during Phase 1, from a small
Python project skeleton into a runnable, observable, testable API foundation.
Each diagram represents a checkpoint after the named subtask; together they show
the design evolving rather than implying every component existed on day one.

Phase 1 is the runtime foundation. It does not yet process or resolve support
tickets.

## Starting point — before Phase 1

At the start, the repository was a basic Python package with project metadata.
There was no web application, health endpoint, request tracking, application
logging setup, or offline test harness.

```mermaid
flowchart LR
    Developer["Developer"] --> PythonProject["Python project skeleton"]
    PythonProject --> Package["Small source package"]
```

**Design at this point:** a place to begin building, but no running support
service for an operator or browser to contact.

## Checkpoint 1 — P1-1: Settings and JSON logging

P1-1 added two shared foundations:

- **Settings** collect runtime choices from environment variables or a local
  `.env` file. They are cached for the running process, and secret values are
  masked when settings are serialized.
- **Structured logging** turns application log records into JSON and supports
  request and workflow IDs as context fields. The later middleware supplies the
  request ID; workflow IDs become useful when workflow execution is added.

```mermaid
flowchart LR
    Env["Environment variables or .env"] --> Settings["Settings loader"]
    Settings --> Cached["Cached runtime settings"]

    LogRecord["Application log record"] --> Formatter["JSON formatter"]
    Context["Request/workflow context, when available"] --> Formatter
    Formatter --> Output["Standard output"]
```

**Design change:** configuration and log formatting became shared services.
There was still no HTTP request path or endpoint that used them.

## Checkpoint 2 — P1-2: Health routes and request-ID middleware

P1-2 connected those foundations to a FastAPI application:

- A caller's request ID is accepted only when it has a safe format; otherwise,
  the service creates a UUID.
- The ID is added to responses, including health-check, preflight, not-found, and
  handled error responses. It is also bound to the logging context for that
  request.
- CORS allows the configured browser origin and exposes the request-ID response
  header.
- Health endpoints report service identity, liveness, or configuration readiness.

The request-ID middleware wraps CORS, which wraps the FastAPI application:

```mermaid
flowchart LR
    Caller["Browser, monitor, or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS middleware"]
    CORS --> App["FastAPI application"]
    App --> Health["Health routes"]

    Settings["Runtime settings"] --> CORS
    Settings --> Ready["Readiness configuration checks"]
    Health --> Ready

    RequestID -. "bind ID to log context" .-> Log["JSON log formatter"]
    App -->|"response"| CORS
    CORS -->|"response"| RequestID
    RequestID -->|"X-Request-ID"| Caller
```

Health routes have different purposes:

| Route | Question it answers |
|---|---|
| `/health` | Which service and environment am I talking to? |
| `/health/live` | Is the web process alive? This route does not inspect dependencies. |
| `/health/ready` | Does the current configuration look usable for the selected database, Redis, vector store, and LLM provider? |

**Important boundary:** readiness checks configuration, not successful live
connections to those services.

**Design change:** the project became an HTTP service with observable requests
and basic operational endpoints.

## Checkpoint 3 — P1-3: Offline pytest harness

P1-3 added a test setup that configures the environment before test modules
import the application. This prevents a test run from accidentally inheriting
live-service settings from a developer's machine.

The harness sets demo-safe values for the LLM, vector store, Redis, a unique
temporary SQLite URL, and the checkpoint path. Provider API keys and external
tracing are disabled. Pytest and pytest-asyncio are configured for automatic
async-test handling and a shared session loop.

These are test configuration choices, not a claim that Phase 1 already contains
working database, Redis, vector-store, or LLM integrations. Phase 1's tests do not
connect to those external services.

```mermaid
flowchart LR
    TestCommand["pytest"] --> Config["pytest configuration"]
    Config --> Conftest["tests/conftest.py"]
    Conftest --> OfflineEnv["Offline settings: fake providers,<br/>memory store, temporary DB URL"]
    OfflineEnv --> Import["Import application modules"]
    Import --> App["FastAPI app and core modules"]
    OfflineEnv --> Tests["Unit and API tests"]
    Tests --> App
```

**Design change:** developers could validate application behavior locally
without API keys, Docker, cloud services, or a live LLM.

## Checkpoint 4 — P1-4: Makefile and `.env.example`

P1-4 added repeatable developer commands and a safe configuration template:

- `make setup` installs the locked dependencies and creates `.env` from the
  example only if the developer does not already have an `.env`.
- `make backend` starts the API with Uvicorn.
- `make test` runs the offline pytest suite.
- `make lint` runs Ruff.
- `.env.example` documents the settings with demo-safe values and placeholders;
  it is committed, while local `.env` files remain ignored.

```mermaid
flowchart LR
    Developer["Developer"] --> Make["Makefile"]
    EnvTemplate[".env.example"] --> CopyRule["Create .env only if missing"]
    Make --> Setup["setup"]
    Setup --> Dependencies["Locked dependencies in virtual environment"]
    Setup --> CopyRule
    CopyRule --> LocalEnv["Local .env, not committed"]

    Make --> BackendCmd["backend"]
    BackendCmd --> Uvicorn["Uvicorn"]
    Uvicorn --> App["FastAPI app"]

    Make --> TestCmd["test"]
    TestCmd --> Pytest["Pytest + offline harness"]
    Pytest --> Tests["Unit and API tests"]

    Make --> LintCmd["lint"]
    LintCmd --> Ruff["Ruff"]
```

**Design change:** common setup and verification tasks became easy to repeat,
while local credentials and configuration stayed out of source control.

## End-of-Phase-1 design

At the end of Phase 1, there are two connected views of the system:

1. **Runtime view:** a request enters through request-ID and CORS middleware,
   reaches the FastAPI health routes, and returns with a tracking ID.
2. **Developer view:** settings and dependencies can be prepared consistently;
   tests use offline settings, and linting has a standard command.

```mermaid
flowchart TB
    subgraph Runtime["CloudDesk runtime foundation"]
        Client["Browser, monitor, or API client"] --> RequestID["Request-ID middleware"]
        RequestID --> CORS["CORS"]
        CORS --> API["FastAPI application"]
        API --> Health["/health, /health/live, /health/ready"]
        Settings["Cached settings"] --> CORS
        Settings --> Health
        RequestID -. "request ID context" .-> JSONLog["JSON logs"]
        API -->|"response"| CORS
        CORS -->|"response"| RequestID
        RequestID -->|"HTTP response"| Client
        JSONLog --> Stdout["Standard output"]
    end

    subgraph Development["Local development and verification"]
        Engineer["Developer"] --> Make["Makefile"]
        Template[".env.example"] --> LocalConfig[".env created if absent"]
        Make --> Setup["setup: install locked dependencies"]
        Setup --> LocalConfig
        Make --> Run["backend: Uvicorn"]
        Run --> API
        Make --> Pytest["test: pytest"]
        Pytest --> Offline["Offline test environment"]
        Offline --> Health
        Make --> Lint["lint: Ruff"]
    end
```

## What this design deliberately leaves for later

Phase 1 makes the application bootable and diagnosable, but it does not yet
provide ticket persistence, agent authentication, knowledge retrieval, ticket
investigation, or automated resolutions. Later phases add those capabilities
around this foundation. Health readiness will also need real dependency checks
when the database, cache, retrieval store, and LLM integrations are implemented.

## One-minute explanation

> “We started with a small Python project. In Phase 1, we gave it a configurable
> runtime, structured logs, and a request tracking number so issues can be traced.
> We then added health endpoints so the service can report whether it is alive
> and whether its basic settings are present. Finally, we made tests run with
> offline demo services and added repeatable setup, run, test, and lint commands.
> This is the service foundation; ticket handling and AI workflows come in later
> phases.”

## Source map

- P1-1: [`config.py`](../../backend/app/core/config.py),
  [`logging.py`](../../backend/app/core/logging.py)
- P1-2: [`health.py`](../../backend/app/api/health.py),
  [`request_id.py`](../../backend/app/middleware/request_id.py),
  [`main.py`](../../backend/app/main.py)
- P1-3: [`conftest.py`](../../tests/conftest.py),
  [`pyproject.toml`](../../pyproject.toml)
- P1-4: [`Makefile`](../../Makefile), [`.env.example`](../../.env.example),
  [`README.md`](../../README.md)

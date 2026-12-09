# Phase 2 — Infrastructure Design Evolution

## Scope and implementation status

This file traces the infrastructure and component wiring from the end of Phase 1
through P2-1 to P2-4. It focuses on where records go, how startup prepares the
database, and which route an HTTP request takes.

**Phase 2 does not add Dockerfiles, a Docker Compose file, or a container network.**
The application still runs as a local Python process. PostgreSQL schema,
migrations, and access policies are prepared for a hosted environment, but they
have not been applied to a live database. Any container deployment belongs to a
later phase.

## Starting point — end of Phase 1

Phase 1 provided a local FastAPI process with request tracking, CORS, health
routes, and JSON logs. There was not yet an implemented data store or database
route for customer and ticket records.

```mermaid
flowchart LR
    Caller["Browser, monitor, or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS middleware"]
    CORS --> API["FastAPI process"]
    API --> Health["Health routes"]
    RequestID -. "request context" .-> Logs["JSON logs"]
```

**Infrastructure at this point:** one local web process, with no database
connections for support records and no Docker networking.

## P2-1 — Data entities and category enum

P2-1 added database models and a fixed list of allowed ticket categories. This
defined the records and relationships that a database would need to hold, but
models by themselves did not create tables or connect a user request to stored
data.

```mermaid
flowchart LR
    Models["SQLAlchemy models<br/>16 record types"] --> Fields["Fields and relationships"]
    CategoryEnum["Ten allowed ticket categories"] --> TicketModel["Ticket model"]
    Fields --> SQLiteDesign["Portable SQLite data types"]
    Fields --> PostgresDesign["Portable PostgreSQL data types"]
```

**Wiring change:** a shared data contract became available to the database
design and application code. There was still no database traffic path.

## P2-2 — PostgreSQL schema, RLS, and migrations

P2-2 translated the data models into a PostgreSQL schema and added a secure,
versioned setup path:

- Migration `0001` creates the tables and database structure.
- Migration `0002` enables row-level security and installs the read policies.
- Authenticated application roles can read eligible records; the profile table
  has a more limited self-or-admin read rule.
- The backend service role is granted database access on the server side. It is
  not a browser credential.

The migration path is a database administration route, not an HTTP request route.
It is intended to prepare PostgreSQL before an application connects to it.

```mermaid
flowchart LR
    Models["SQLAlchemy models"] --> Schema["database/schema.sql"]
    Schema --> M1["Migration 0001<br/>create schema"]
    Policies["database/rls_policies.sql"] --> M2["Migration 0002<br/>enable access rules"]
    M1 --> HostedDB["Hosted PostgreSQL target"]
    M2 --> HostedDB
    Authenticated["Authenticated support role"] --> ReadPolicy["RLS read policy"]
    ReadPolicy --> HostedDB
    Backend["Backend service role"] --> ServerAccess["Server-side database access"]
    ServerAccess --> HostedDB
```

**Infrastructure change:** CloudDesk gained a planned hosted database route
with explicit setup order and access boundaries. This did not yet mean that a
PostgreSQL server was running or reachable.

## P2-3 — Database connections and repository wiring

P2-3 added the actual database connection layer and repositories:

- The database module reads the configured database URL and creates an async
  engine and session factory.
- A repository uses a session to perform database operations for a particular
  record type.
- SQLite connections enable foreign-key checks, so references such as a ticket's
  customer must exist.
- SQLite table creation is supported by the application code. PostgreSQL table
  creation is intentionally left to the migrations.

The repository is the handoff point between application code and the database.
The same repository pattern can use the configured SQLite or PostgreSQL
connection, while the database engine handles the particular connection details.

```mermaid
flowchart LR
    Caller["Application code or tests"] --> Repo["Domain repository"]
    Repo --> BaseRepo["Shared repository operations"]
    BaseRepo --> Session["Async database session"]
    Session --> Engine["Configured database engine"]
    Engine --> SQLite["Local SQLite file or memory DB"]
    Engine --> Postgres["PostgreSQL, when configured"]
    Models["Data models"] --> Repo
```

**Infrastructure change:** data operations gained a consistent route from a
caller, through a repository and database session, to the selected database.
The service still did not expose ticket or customer HTTP endpoints.

## P2-4 — Startup bootstrap and sample-data routing

P2-4 wired the database layer into application startup and added a separate
command-line seed path:

### Application startup route

1. Uvicorn starts the FastAPI application.
2. FastAPI's lifespan startup creates tables when the configured database is
   SQLite. PostgreSQL is expected to have been prepared with its migrations.
3. If `DEMO_MODE=true`, the bootstrap service checks for the complete demo
   fixture set.
4. On an empty database, it loads the JSON records and Markdown knowledge
   articles through the repositories, inside one database transaction.
5. If the full fixture set already exists, startup skips it. If the database is
   only partly populated, startup reports that condition rather than silently
   adding another partial set.

The fixtures contain 8 customers, 13 tickets, 13 initial messages, and 15
knowledge articles, plus related records. They are fictional.

```mermaid
flowchart TB
    Uvicorn["Uvicorn process"] --> FastAPI["FastAPI application"]
    FastAPI --> Lifespan["Application lifespan"]
    Lifespan --> Dialect{"Database type?"}
    Dialect -->|SQLite| CreateTables["Create missing tables"]
    Dialect -->|PostgreSQL| Migrations["Use pre-applied migrations"]
    CreateTables --> DemoMode{"DEMO_MODE=true?"}
    Migrations --> DemoMode
    DemoMode -->|No| Continue["Continue startup without demo seed"]
    DemoMode -->|Yes| Bootstrap["Bootstrap service"]
    JSON["Seed JSON files"] --> Bootstrap
    Articles["Knowledge Markdown files"] --> Bootstrap
    Bootstrap --> Check{"Fixture state"}
    Check -->|Empty| Repos["Repositories"]
    Check -->|Complete| Skip["Skip duplicate load"]
    Check -->|Partial| Error["Report incomplete database"]
    Repos --> Session["Database session and transaction"]
    Session --> Store["Configured database"]
```

### HTTP request route after startup

The Phase 2 HTTP request route remains the Phase 1 route: request ID, CORS,
FastAPI, then the health router. The database is prepared during startup, but
Phase 2 does not yet add ticket or customer HTTP endpoints. The health routes
remain independent of reading ticket records.

```mermaid
flowchart LR
    Caller["Browser, monitor, or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS middleware"]
    CORS --> FastAPI["FastAPI application"]
    FastAPI --> Health["Health router"]
    Health --> Response["HTTP response"]
    Response --> CORS
    CORS --> RequestID
    RequestID -->|"X-Request-ID"| Caller
    RequestID -. "request context" .-> Logs["JSON logs"]
```

### Manual seed route

`make seed` runs `scripts/seed.py` without starting Uvicorn or opening an HTTP
port. The script uses the same database configuration and bootstrap service as
application startup. A separate generator reads the same seed fixtures and
produces `database/seed.sql` for a PostgreSQL setup.

```mermaid
flowchart LR
    Developer["Developer"] --> Make["make seed"]
    Make --> Script["scripts/seed.py"]
    Script --> Config["Database and demo settings"]
    Config --> Bootstrap["Same bootstrap service"]
    Bootstrap --> Repos["Repositories"]
    Repos --> Store["Configured database"]
    Fixtures["JSON and Markdown seed files"] --> Bootstrap
    Fixtures --> Generator["Seed SQL generator"]
    Generator --> SQL["database/seed.sql"]
```

**Infrastructure change:** there are now two ways to prepare demo data: the
normal application startup route and a manual command-line route. Both share the
same bootstrap and repository path, which reduces the chance that the two
methods behave differently.

## End-of-Phase-2 — implemented local wiring

At the end of Phase 2, the implemented local design has a web-service lane, a
database setup lane, and a developer/test lane. The database can be a local
SQLite file or a configured PostgreSQL database whose schema has already been
migrated.

```mermaid
flowchart TB
    subgraph LocalRuntime["Local application runtime — no containers"]
        Caller["Caller or health probe"] --> RequestID["Request-ID middleware"]
        RequestID --> CORS["CORS"]
        CORS --> API["FastAPI app"]
        API --> Health["Health routes"]
        API --> Lifespan["Startup and shutdown lifecycle"]
        Lifespan --> CreateTables["Create tables for SQLite"]
        Lifespan --> SeedCheck["Seed if DEMO_MODE=true"]
        Fixtures["Fictional JSON and Markdown"] --> SeedCheck
        SeedCheck --> Repo["Repositories"]
        CreateTables --> Repo
        Repo --> Session["Async session"]
        Session --> SQLite["SQLite file under data/"]
        Session -. "if configured and migrated" .-> Postgres["PostgreSQL"]
        RequestID -. "request ID context" .-> Logs["JSON logs"]
        Logs --> Stdout["Process standard output"]
    end

    subgraph DeveloperLane["Developer and test commands"]
        Developer["Developer"] --> Make["Makefile"]
        Make --> Backend["backend: Uvicorn on :8000"]
        Backend --> API
        Make --> SeedCommand["seed: scripts/seed.py"]
        SeedCommand --> SeedCheck
        Make --> Pytest["test: offline pytest"]
        Pytest --> TestConfig["Temporary SQLite and fake providers"]
        TestConfig --> Repo
        Make --> Ruff["lint: Ruff"]
    end

    Migrations["PostgreSQL migrations 0001 and 0002"] --> Postgres
```

The important distinction is that these are **process and component connections,
not Docker network connections**. There is no Compose service name, container
port mapping, or private container network in Phase 2.

## What is and is not implemented

| Area | Phase 2 status |
|---|---|
| Local API entry point | Uvicorn serves the FastAPI app on port `8000`. |
| HTTP routing | Request-ID middleware → CORS → FastAPI health routes. |
| Local database | SQLite tables can be created during startup; local data is stored under `data/`. |
| Database access | Application code uses repositories and async sessions. |
| Demo-data routing | Startup or `make seed` calls the same bootstrap service. |
| Hosted database setup | PostgreSQL schema, row-level security policies, and migrations exist in the repository. |
| Live cloud connectivity | Not validated against a live PostgreSQL or Supabase instance. |
| Docker networking | Not implemented in Phase 2; no Dockerfiles or Compose configuration are present. |
| Ticket HTTP routes | Not implemented yet; only the Phase 1 health routes are wired. |

## What this design deliberately leaves for later

Phase 2 does not configure container networking, publish frontend ports, or
connect the browser to a frontend container. It also does not yet connect ticket
HTTP routes to the repositories. Later phases add the support API, authentication,
workflow services, and eventually container/deployment infrastructure.

The target multi-container design documented in the project architecture should
not be mistaken for Phase 2's implemented local setup.

## One-minute explanation

> “In Phase 2, the service gained a real data path. The application defines the
> database records, repositories provide a consistent way to save and find them,
> and startup can prepare a local SQLite database. In demo mode, the same
> bootstrap loads fictional customers, tickets, messages, and knowledge articles
> safely, without duplicating them on restart. We also prepared PostgreSQL
> migrations and access policies for future hosting. This phase still runs as a
> local Python service; it does not yet use Docker or expose ticket endpoints.”

## Source map

- Application and lifespan wiring: [`main.py`](../../backend/app/main.py)
- Database engine and SQLite setup: [`database.py`](../../backend/app/core/database.py)
- Repositories: [`repositories/`](../../backend/app/repositories/)
- Demo bootstrap: [`seed_service.py`](../../backend/app/services/seed_service.py)
- Manual seed command: [`seed.py`](../../scripts/seed.py)
- PostgreSQL schema and policies: [`schema.sql`](../../database/schema.sql),
  [`rls_policies.sql`](../../database/rls_policies.sql)
- PostgreSQL migration steps: [`migrations/`](../../database/migrations/)
- Demo fixtures: [`sample_data/`](../../sample_data/)
- Developer commands: [`Makefile`](../../Makefile)
- Phase plan: [`PLAN_PHASE.md`](../../PLAN_PHASE.md)
- Phase 1 infrastructure baseline: [`Phase1_Infra_design_evolution.md`](./Phase1_Infra_design_evolution.md)

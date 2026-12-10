# Phase 4 — Infrastructure Design Evolution

## Scope and implementation status

This document follows Phase 4's component wiring and request routing from the
end of Phase 3 through P4-1, P4-2, and P4-3.

**Phase 4 does not add Dockerfiles, Docker Compose, or a Docker network.** The
implemented backend runs as a Python/Uvicorn process. The frontend and
container-to-container routes shown in the future-target section are not
implemented or validated. Local tests use temporary SQLite databases and fake
Redis rather than Docker services.

P4-1 defines the API contract, P4-2 implements ticket routes, and P4-3
implements customer routes. P4-1 and P4-2 are merged; P4-3 is implemented and
validated locally on `feature/api-customers`, but is not yet merged.

## Starting point — end of Phase 3

Before Phase 4, CloudDesk already had an HTTP middleware path and the database
and Redis connection options. The API exposed health routes, but not ticket or
customer routes.

```mermaid
flowchart LR
    Caller["Browser, monitor, or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS middleware"]
    CORS --> Limit["Rate-limit middleware"]
    Limit --> Audit["Audit middleware"]
    Audit --> API["FastAPI process"]
    API --> Health["Health routes"]
    API -. "support routes not connected yet" .-> Support["Ticket and customer routes"]
    Audit --> AuditRepo["Audit and profile repositories"]
    AuditRepo --> DB["Configured SQLite or PostgreSQL"]
    Limit -. "selected by settings" .-> RedisChoice["Real Redis or fake Redis"]
    Models["Phase 2 models and repositories"] --> DB
    Auth["JWT and role-check dependency"] -. "used by protected routes" .-> API
```

The request-ID layer is outermost so that normal responses, rate-limit
responses, and browser preflight responses can all carry an `X-Request-ID`.
The audit middleware is inside the rate limiter and records a summary after a
non-GET request that reaches it. The role check runs inside FastAPI when a route
declares that it needs access control; it is not a separate network service.

## P4-1 — API contract and data shapes

P4-1 agreed on how future ticket and customer requests would be routed and
formatted. It added backend schemas, frontend TypeScript types, and the written
API contract. It did **not** add the support routes or create a new runtime
network connection.

```mermaid
flowchart LR
    Requirements["Phase 4 requirements"] --> Contract["API contract"]
    Contract --> Schemas["Backend request/response schemas"]
    Contract --> Types["Frontend TypeScript types"]
    FutureClient["Future frontend or API client"] -. "planned request shape" .-> Contract
    FastAPI["Existing FastAPI process"] --> Health["Health routes only"]
    FastAPI -. "not implemented at this checkpoint" .-> Routes["Ticket and customer routes"]
```

**Wiring change:** the system now had a shared design for route inputs and
outputs, but the live request path was still the Phase 3 health-only path.

## P4-2 — Ticket routes join the request path

P4-2 connected three ticket routes to the existing middleware and database
path:

- `GET /api/v1/tickets` lists tickets and supports status, severity, and text
  filters with pagination.
- `POST /api/v1/tickets` creates a ticket for an existing customer.
- `GET /api/v1/tickets/{id}` loads a ticket and its related context.

The routes call `TicketService`; the service calls repositories; repositories
use an async database session created by `get_session`. The route does not
write SQL itself. During ticket creation, the service saves the ticket and its
first customer message in one database transaction. A failure rolls both back.

```mermaid
flowchart LR
    Caller["Authorized API caller"] --> RequestID["Request-ID"]
    RequestID --> CORS["CORS"]
    CORS --> Limit["Rate limiter"]
    Limit --> Audit["Audit middleware"]
    Audit --> FastAPI["FastAPI"]
    FastAPI --> TicketRouter["Ticket router"]
    TicketRouter --> Validate["Validate ID, query, or request body"]
    Validate --> Role["JWT / minimum-role dependency"]
    Role --> TicketService["Ticket service"]
    TicketService --> TicketRepo["Ticket repository"]
    TicketService --> CustomerRepo["Customer repository"]
    TicketService --> RelatedRepos["Message, subscription,<br/>workspace repositories"]
    TicketRepo --> Session["Async database session"]
    CustomerRepo --> Session
    RelatedRepos --> Session
    Session --> DB["Configured database"]
    TicketService --> Result["Ticket response"]
    Result --> Audit
    Audit --> RequestID
    RequestID --> Caller
```

Reading tickets requires at least a viewer role. Creating a ticket requires an
agent or admin role. A successful ticket creation is audited as a non-GET
request, while reads are not written to the audit table by the current
middleware.

**Wiring change:** the previous empty support-route branch became a real path
from an HTTP request through authorization and service logic to ticket and
customer records.

## P4-3 — Customer routes join the same request path

P4-3 added two read-only customer routes:

- `GET /api/v1/customers` searches by customer name, email, or company and
  returns a page of results. Subscription plan names are read alongside the
  customer records.
- `GET /api/v1/customers/{id}` assembles the customer profile, subscription,
  workspaces, and recent tickets.

Both routes use the same request middleware and async database-session path as
the ticket routes. The customer service coordinates repository calls, and
shared response mappers keep customer and ticket summaries consistent.

```mermaid
flowchart LR
    Caller["Authorized API caller"] --> ExistingPath["Request-ID → CORS → rate limit → audit"]
    ExistingPath --> FastAPI["FastAPI"]
    FastAPI --> CustomerRouter["Customer router"]
    CustomerRouter --> Validate["Validate ID and query"]
    Validate --> Role["Viewer-or-higher role check"]
    Role --> CustomerService["Customer service"]
    CustomerService --> CustomerRepo["Customer repository<br/>search and plan join"]
    CustomerService --> SubscriptionRepo["Subscription repository"]
    CustomerService --> WorkspaceRepo["Workspace repository<br/>up to 100 details"]
    CustomerService --> TicketRepo["Ticket repository<br/>up to 10 details"]
    CustomerRepo --> Session["Async database session"]
    SubscriptionRepo --> Session
    WorkspaceRepo --> Session
    TicketRepo --> Session
    Session --> DB["Configured database"]
    CustomerService --> Mapper["Shared response mappers"]
    Mapper --> Result["Customer list or detail"]
    Result --> Caller
```

The customer detail response is bounded: at most 100 workspaces and 10 tickets
are returned, with full totals included. This keeps individual responses
manageable while allowing the caller to see whether more records exist.

**Wiring change:** customer searches and customer detail pages now have their
own service/repository path without adding another web process, port, or
external service.

## Current Phase 4 request routing

The end-of-Phase-4 local request path consists of the existing Phase 3 guards
and the two support routers:

```mermaid
flowchart TB
    subgraph Http["Current HTTP path — one Python/Uvicorn process"]
        Caller["Browser or API client<br/>http://localhost:8000"] --> RequestID["Request-ID"]
        RequestID --> CORS["CORS"]
        CORS --> Limit["Rate-limit middleware"]
        Limit --> Audit["Audit middleware"]
        Audit --> FastAPI["FastAPI application"]
        FastAPI --> Health["Health routes"]
        FastAPI --> TicketRoutes["Ticket list / create / detail"]
        FastAPI --> CustomerRoutes["Customer list / detail"]
        TicketRoutes --> TicketRole["Viewer for reads;<br/>agent/admin for create"]
        CustomerRoutes --> CustomerRole["Viewer or higher"]
        TicketRole --> TicketService["Ticket service"]
        CustomerRole --> CustomerService["Customer service"]
    end

    subgraph DataPath["Database access"]
        TicketService --> TicketRepos["Ticket, message, customer,<br/>subscription, workspace repositories"]
        CustomerService --> CustomerRepos["Customer, subscription,<br/>workspace, ticket repositories"]
        TicketRepos --> SessionFactory["AsyncSessionFactory / get_session"]
        CustomerRepos --> SessionFactory
        SessionFactory --> DB["SQLite by default;<br/>PostgreSQL when configured"]
        Audit --> AuditRepos["AuditLogRepository / ProfileRepository"]
        AuditRepos --> DB
    end

    subgraph RatePath["Rate-limit storage"]
        Settings["REDIS_URL / USE_FAKE_REDIS"] --> Choice{"Redis client selection"}
        Choice -->|Empty URL or fake enabled| FakeRedis["In-process fake Redis"]
        Choice -->|Redis URL configured| RedisClient["Redis client"]
        RedisClient --> RedisServer["Configured Redis server"]
        Limit -. "uses selected client" .-> FakeRedis
        Limit -. "or selected client" .-> RedisClient
    end
```

The HTTP layers are wired in `main.py` as
**Request-ID → CORS → rate limit → audit → FastAPI**. Within FastAPI, each
route can apply its own role check. Database access goes through `get_session`
and repositories; the audit middleware uses the same configured database
factory to write its summary.

The default database setting points to local SQLite. Startup creates tables
when SQLite is selected. PostgreSQL tables are expected to be prepared with
database migrations. If `DEMO_MODE=true`, startup calls the demo bootstrap.
On shutdown, the Redis client is closed and the database engine is disposed.

## Local test wiring

The API tests exercise the routing and service layers without a container stack:

```mermaid
flowchart LR
    Pytest["Pytest API tests"] --> ASGI["In-process ASGI request"]
    ASGI --> App["Request-ID / CORS / rate limit / audit / FastAPI"]
    App --> Override["Test database-session override"]
    Override --> TempDB["Temporary SQLite database"]
    App --> FakeRedis["Fake Redis client"]
    App --> TestToken["Locally signed test access pass"]
```

The tests use a temporary SQLite database, fake Redis, and test JWTs. They
verify route permissions, response formats, filtering, pagination, missing
records, validation errors, ticket/message atomicity, and the related detail
records. These tests prove local component wiring; they do not prove a live
PostgreSQL, Redis server, or Docker network is reachable.

## Docker networking — future target, not implemented in Phase 4

No Docker Compose or Dockerfile configuration is present for this phase. The
project's later container target is expected to route browser traffic through a
frontend container to the backend. Redis and other backend dependencies stay
behind that boundary; the browser should not connect directly to them.

```mermaid
flowchart LR
    Browser["User browser"] -. "future published frontend port" .-> Frontend["Next.js container<br/>future phase"]
    Frontend -. "private Compose network<br/>backend:8000" .-> Backend["FastAPI container<br/>current app, future container"]
    Backend -. "private network<br/>Redis service" .-> Redis["Redis container<br/>future phase"]
    Backend -. "configured database connection" .-> Database["PostgreSQL / Supabase<br/>external hosted service"]
    Backend -. "future knowledge integration" .-> Qdrant["Qdrant service<br/>future phase"]
    Browser -. "no direct connection" .-> Redis
    Browser -. "no privileged database access" .-> Database
```

Dashed connections in this diagram are **planned**, not active. The Phase 4
backend currently accepts HTTP on port `8000` as a local process. There is no
Compose service DNS name such as `backend`, no container port mapping, and no
private Docker bridge network to test.

## What this design deliberately leaves for later

Phase 4 does not wire in:

- the demo sign-in and token-issuing route from P3-2;
- the frontend application or its API client;
- AI workflow execution, replies, request-for-information, or escalation
  routes;
- Dockerfiles, Compose services, or container networks; or
- a live PostgreSQL, Redis, Qdrant, or cloud deployment.

The API contract describes some of those future routes, but they are not
implemented simply because they appear in the contract.

## One-minute explanation

> “At the start of Phase 4, CloudDesk already had request safeguards and a
> database, but support staff could not use ticket or customer records through
> an API. I kept the same request pipeline and added ticket and customer routes
> inside the existing FastAPI process. Each route checks the caller's role,
> hands the work to a service, and accesses data through repositories and an
> async database session. Ticket creation saves its ticket and first message
> together. This is a local component design, not a Docker deployment; the
> container network is planned for a later phase.”

## Source map

- Application and middleware wiring: [`main.py`](../../backend/app/main.py)
- Request ID, rate limiting, and audit:
  [`request_id.py`](../../backend/app/middleware/request_id.py),
  [`rate_limit.py`](../../backend/app/middleware/rate_limit.py),
  [`audit.py`](../../backend/app/middleware/audit.py)
- Role verification: [`security.py`](../../backend/app/core/security.py)
- Redis selection: [`redis.py`](../../backend/app/core/redis.py)
- Database sessions and table setup: [`database.py`](../../backend/app/core/database.py)
- Ticket and customer routes:
  [`tickets.py`](../../backend/app/api/tickets.py),
  [`customers.py`](../../backend/app/api/customers.py)
- Services and repositories:
  [`ticket_service.py`](../../backend/app/services/ticket_service.py),
  [`customer_service.py`](../../backend/app/services/customer_service.py),
  [`repositories/`](../../backend/app/repositories/)
- API contract: [`API_CONTRACT.md`](../../docs/API_CONTRACT.md)
- Offline test setup: [`conftest.py`](../../tests/conftest.py)
- Phase tasks: [`TASKS.md`](../../TASKS.md), [`PLAN_PHASE.md`](../../PLAN_PHASE.md)
- Earlier infrastructure baselines:
  [`Phase2_Infra_design_evolution.md`](./Phase2_Infra_design_evolution.md),
  [`Phase3_Infra_design_evolution.md`](./Phase3_Infra_design_evolution.md)

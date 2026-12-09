# Phase 3 — Infrastructure Design Evolution

## Scope and implementation status

This document traces Phase 3's component wiring and HTTP request routing, from
the end of Phase 2 through the implemented identity, rate-limit, and audit work.

**Phase 3 does not add Dockerfiles, a Docker Compose file, or a Docker network.**
The implemented service still runs as a local Python/Uvicorn process. The
container diagram near the end is a future target, not a deployed or currently
configured network.

P3-1 (JWT verification and roles), P3-3 (Redis rate limiting), and P3-4 (audit
middleware and wiring) are implemented. P3-2 (demo authentication routes and
token issuance) remains pending. The application still exposes health routes,
not the future ticket and customer APIs.

## Starting point — end of Phase 2

At the end of Phase 2, the request path was request ID, CORS, FastAPI, and the
health router. Application startup could create SQLite tables and load fictional
demo data. PostgreSQL schema and migrations were prepared for a hosted
environment, but had not been applied to a live database.

```mermaid
flowchart LR
    Caller["Browser, monitor, or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS middleware"]
    CORS --> API["FastAPI process"]
    API --> Health["Health routes"]
    API -. "startup / demo seed" .-> Database["Configured SQLite or PostgreSQL"]
    Database --- Profiles["Profiles table"]
    Database --- AuditLogs["Audit-log table<br/>not yet written by request middleware"]
```

**Infrastructure at this point:** one local web process and a database access
path. No authentication dependency, Redis request counter, audit writer, or
container network was wired into the request path.

## P3-1 — JWT verification and role routing

P3-1 added a local verification step for routes that declare the `require_role`
dependency:

- The caller sends a signed token in the HTTP authorization header.
- The API verifies its signature, expiry, subject, and audience using the
  configured secret.
- The route's minimum role is compared with the caller's application role.
- Invalid credentials receive `401`; an authenticated caller with too little
  permission receives `403`.

This is application-level verification, not a call to a separate identity
server. P3-1 validates tokens; it does not issue demo tokens.

```mermaid
flowchart LR
    Caller["Caller with bearer token"] --> RequestID["Request-ID"]
    RequestID --> CORS["CORS"]
    CORS --> API["FastAPI route"]
    API -. "only when the route requires access control" .-> RequireRole["require_role dependency"]
    RequireRole --> Verify["Local JWT verification"]
    Verify --> Secret["Configured JWT secret"]
    Verify --> Role{"Role meets minimum?"}
    Role -->|Yes| Handler["Continue to route handler"]
    Role -->|Invalid token| Unauthorized["401"]
    Role -->|Insufficient role| Forbidden["403"]
```

**Wiring change:** the HTTP route gained a reusable authorization check inside
FastAPI. It is not a separate container or network hop. Because current routes
are health routes, protected support routes will consume this dependency when
they are added.

## P3-3 — Redis rate limiting

P3-3 added a request-count check between CORS and FastAPI:

- Each client network address gets a fixed one-minute counter.
- The demo limit is 120 requests per minute.
- An over-limit request receives `429` and a retry time.
- If Redis is unavailable, the service returns `503` rather than bypassing the
  limit.
- A configured `REDIS_URL` selects a Redis server. An empty URL, or
  `USE_FAKE_REDIS=true`, selects an in-process fake Redis client.
- The client address is hashed for the Redis key; the middleware does not trust
  a caller-supplied forwarded-address header.

```mermaid
flowchart LR
    Caller["HTTP request"] --> RequestID["Request-ID"]
    RequestID --> CORS["CORS"]
    CORS --> Limiter["RateLimitMiddleware"]
    Settings["REDIS_URL / USE_FAKE_REDIS"] --> Factory["Redis client factory"]
    Factory -->|Configured URL| RedisClient["Redis client"]
    Factory -->|Offline or fake setting| FakeRedis["Fake Redis client"]
    Limiter -. "uses the selected client" .-> RedisClient
    Limiter -. "or the selected fake client" .-> FakeRedis
    RedisClient -->|Counter command| Redis["Redis server"]
    Redis -->|Counter result or error| Limiter
    FakeRedis -->|Counter command| FakeCounter["In-process counter"]
    FakeCounter -->|Counter result| Limiter
    Limiter -->|Under limit| API["FastAPI application"]
    Limiter -->|Limit exceeded| Retry["429 + Retry-After"]
    Limiter -->|Redis error| Unavailable["503 temporary error"]
```

The Redis server is a backend dependency, not a browser-facing service. In
offline tests, fake Redis keeps the same request path without requiring a
separate Redis process or Docker.

**Wiring change:** incoming HTTP requests now pass a traffic guard before
reaching FastAPI. This task can be developed independently of JWT verification:
the rate limiter controls request volume, while route dependencies control
permission.

## P3-2 — Demo authentication route (pending)

P3-2 is not implemented yet. The planned addition is a demo sign-in route that
issues an eight-hour signed token for a demo user. That route would run inside
the same FastAPI process; it would not require another container or network
service.

```mermaid
flowchart LR
    DemoUser["Demo user"] -. "planned sign-in request" .-> AuthRoute["Demo auth route<br/>P3-2 pending"]
    AuthRoute -. "planned" .-> Issuer["Issue signed token"]
    Issuer -. "planned response" .-> Client["Browser or API client"]
    Client -->|Later bearer-token request| ExistingCheck["P3-1 JWT and role check"]
```

Dashed arrows mean planned wiring. They do not represent a working route or
token issuer in the current repository. The task status records P3-4 as complete
while P3-2 remains pending, so the current network and the planned Phase 3
completion are shown separately below.

## P3-4 — Audit recording and final middleware wiring

P3-4 connects the current safeguards in this HTTP request order:

1. **Request ID:** accepts a safe caller ID or creates one, adds it to request
   state and the logging context, and returns it in the response.
2. **CORS:** applies the configured browser-origin rules. Since Request ID wraps
   CORS, preflight responses also receive the ID.
3. **Rate limit:** checks Redis before the API; rejected requests return `429`,
   or `503` if Redis is unavailable.
4. **Audit:** wraps FastAPI. After a non-GET request that reaches the API
   returns, it records the method, path, status, and request ID.
5. **FastAPI:** handles the route. A protected route can use `require_role`;
   the validated identity is made available to the audit layer.

The audit middleware uses the existing database session factory and
`AuditLogRepository`. If a matching profile exists, its ID is attached to the
audit record. The request body and query string are not stored. Redis is closed
during application shutdown; the database engine is disposed as well.

```mermaid
sequenceDiagram
    participant Client as Browser or API client
    participant ID as Request-ID
    participant CORS
    participant Limit as RateLimitMiddleware
    participant Audit as AuditMiddleware
    participant API as FastAPI
    participant DB as Configured database

    Client->>ID: HTTP request
    ID->>CORS: Add or validate tracking ID
    alt Browser preflight
        CORS-->>ID: Handle preflight
        ID-->>Client: Response with X-Request-ID
    else Regular request
        CORS->>Limit: Apply browser-origin rules
        Limit->>Limit: Check Redis counter
        alt Too many requests or Redis failure
            Limit-->>CORS: 429 or 503 response
            CORS-->>ID: Return response
            ID-->>Client: Response with X-Request-ID
        else Allowed
            Limit->>Audit: Pass request
            Audit->>API: Dispatch to route
            API->>API: Verify JWT / role if route requires it
            API-->>Audit: Return response and status
            opt Non-GET request
                Audit->>DB: Save audit entry
            end
            Audit-->>Limit: Return response
            Limit-->>CORS: Return response
            CORS-->>ID: Return response
            ID-->>Client: Response with X-Request-ID
        end
    end
```

**Wiring change:** the request ID wraps CORS, which wraps the limiter, which
wraps the audit recorder and FastAPI. This order keeps tracking IDs on preflight
and rate-limit responses while ensuring allowed requests reach the audit layer.

## End-of-Phase-3 — implemented local wiring

The current process-level design has a web-request lane, a database lane, a
Redis lane, and an offline-test lane:

```mermaid
flowchart TB
    subgraph Runtime["Current local application runtime — no containers"]
        Caller["Browser, monitor, or API client"] --> RequestID["Request-ID"]
        RequestID --> CORS["CORS"]
        CORS --> Limiter["Rate limiter"]
        Limiter --> Audit["Audit middleware"]
        Audit --> API["FastAPI application"]
        API --> Health["Health routes currently exposed"]
        API -. "future protected support route" .-> Auth["JWT / role dependency"]
        API -->|Response| Audit
        Audit -->|Non-GET audit entry| Repos["AuditLogRepository / ProfileRepository"]
        Repos --> DB["Configured SQLite or PostgreSQL"]
        Settings["Runtime settings"] --> RedisChoice{"Redis configuration"}
        RedisChoice -->|Empty URL or fake setting| FakeClient["In-process fake Redis client"]
        RedisChoice -->|Redis URL configured| RedisClient["Redis client"]
        Limiter -. "uses the selected client" .-> FakeClient
        Limiter -. "or the selected client" .-> RedisClient
        RedisClient --> RedisServer["Redis server"]
        RedisServer -->|Counter result or error| Limiter
        FakeClient -->|Counter result| Limiter
        Limiter -->|429 / 503 response| CORS
        Audit --> Limiter
        CORS --> RequestID
        RequestID -->|X-Request-ID response| Caller
        API -. "request context" .-> Logs["JSON logs to stdout"]
    end

    subgraph Startup["Application lifecycle"]
        Start["Uvicorn starts FastAPI"] --> SQLiteCheck{"SQLite configured?"}
        SQLiteCheck -->|Yes| CreateTables["Create tables"]
        SQLiteCheck -->|No| Migrated["PostgreSQL schema prepared<br/>by migrations"]
        CreateTables --> Demo{"DEMO_MODE=true?"}
        Migrated --> Demo
        Demo -->|Yes| Seed["Bootstrap fictional demo data"]
        Demo -->|No| Ready["Ready to serve"]
        Seed --> Ready
        Ready --> Serving["Serve HTTP requests"]
        Serving --> Shutdown["Application shutdown"]
        Shutdown --> CloseRedis["Close Redis client"]
        CloseRedis --> DisposeDB["Dispose database engine"]
    end

    subgraph Tests["Offline tests"]
        Pytest["Pytest"] --> TemporaryDB["Temporary SQLite"]
        Pytest --> FakeRedis["Fake Redis"]
        TemporaryDB --> DB
        FakeRedis --> FakeClient
    end
```

The application still has only health routes in this phase. When later support
routes are added, they will sit inside the same middleware pipeline and can
declare the JWT/role dependency. The database is configured through
`DATABASE_URL`; local demo runs use SQLite, while PostgreSQL requires its schema
and migrations to be prepared separately.

The readiness endpoint checks whether service settings look configured; it does
not prove that a real Redis or PostgreSQL server is reachable. The offline test
path uses temporary SQLite and fake Redis, so it does not exercise a Docker
network or a live cloud service.

## Docker networking — future target, not implemented in Phase 3

There are no Dockerfiles or Compose configuration in the current repository.
Therefore Phase 3 has no container ports, Compose service-name routing, bridge
network, or published host ports. The following diagram is only the broader
project's planned deployment shape; it is not part of the current Phase 3
runtime:

```mermaid
flowchart LR
    Browser["User browser"] -->|"future published web port"| Frontend["Next.js container<br/>future phase"]
    Frontend -->|"private Compose network<br/>backend:8000"| Backend["FastAPI container<br/>future phase"]
    Backend -->|"private network<br/>redis:6379"| Redis["Redis container<br/>future phase"]
    Backend -->|"configured connection"| Postgres["External PostgreSQL / Supabase"]
    Backend -. "future knowledge search" .-> Qdrant["Qdrant service"]
    Browser -. "no direct connection" .-> Redis
    Browser -. "no service credentials" .-> Postgres
```

In that future arrangement, the browser talks to the frontend, the frontend
calls the backend, and only the backend reaches Redis or the database. Phase 3
does not create or validate any of those container connections.

## What this design deliberately leaves for later

Phase 3 does not yet include:

- a demo login route or token issuer (P3-2);
- ticket and customer HTTP routes;
- a frontend container or a Docker Compose network;
- a live Redis or PostgreSQL deployment; or
- a cloud deployment.

## One-minute explanation

> “In Phase 3, I changed the request path from a simple route into a guarded
> pipeline. Every request gets a tracking ID, browser-origin rules are applied,
> and Redis checks that one client is not sending too many requests. The audit
> layer records the result of non-reading requests in the database, and protected
> routes can verify a signed token and role. This is still a local Python
> application, not a Docker deployment; the demo sign-in route remains pending.”

## Source map

- Application and middleware wiring:
  [`main.py`](../../backend/app/main.py),
  [`request_id.py`](../../backend/app/middleware/request_id.py),
  [`rate_limit.py`](../../backend/app/middleware/rate_limit.py),
  [`audit.py`](../../backend/app/middleware/audit.py)
- Token verification: [`security.py`](../../backend/app/core/security.py)
- Redis selection: [`redis.py`](../../backend/app/core/redis.py)
- Database sessions and audit records:
  [`database.py`](../../backend/app/core/database.py),
  [`identity.py`](../../backend/app/repositories/identity.py)
- Offline test setup: [`conftest.py`](../../tests/conftest.py)
- Phase tasks: [`TASKS.md`](../../TASKS.md),
  [`PLAN_PHASE.md`](../../PLAN_PHASE.md)
- Previous infrastructure checkpoints:
  [`Phase1_Infra_design_evolution.md`](./Phase1_Infra_design_evolution.md),
  [`Phase2_Infra_design_evolution.md`](./Phase2_Infra_design_evolution.md)
- Target architecture: [`ARCHITECTURE.md`](../../docs/ARCHITECTURE.md)

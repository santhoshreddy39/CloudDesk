# Phase 3 — Project System Design Evolution

## Purpose

This document shows how CloudDesk's design grows during Phase 3, from the end of
Phase 2 into an application with identity checks, request limits, request
tracking, and audit records. Each checkpoint shows the design after a subtask,
including which parts are implemented and which remain planned.

Phase 3 adds safeguards around the API. It does not yet add the ticket API or
ticket-resolution workflow.

## Starting point — at the end of Phase 2

At the end of Phase 2, the application could start, answer health checks, and
prepare local demo records. The database already had profile and audit-log
tables, but requests were not yet authenticated or limited, and the application
did not write request activity to those audit tables.

```mermaid
flowchart LR
    Client["Browser or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS"]
    CORS --> API["FastAPI application"]
    API --> Health["Health routes"]
    API --> Logs["Structured application logs"]
    API --> Database["SQLite or PostgreSQL"]
    Database --- Profiles["Profiles table"]
    Database --- AuditTable["Audit-log table<br/>not yet written by middleware"]
```

**Design at this point:** CloudDesk had a service foundation and a place for
records, but no request-level identity checks, traffic guard, or audit-writing
path.

## Checkpoint 1 — P3-1: JWT verification and role checks

P3-1 added a reusable way for an API route to verify a caller's signed access
token and check the role in it:

- The token signature must be valid, and the token must contain a subject and
  expiry and be intended for the authenticated application audience.
- The application role is read from the signed application metadata.
- A route can ask for a minimum role: viewer, agent, or admin.
- Missing, invalid, expired, or insufficient credentials are rejected.

This checkpoint verifies tokens that arrive at the API. It does **not** create a
login route or issue demo tokens; that is the pending P3-2 task.

```mermaid
flowchart LR
    Client["Caller with a bearer token"] --> RequestID["Request-ID"]
    RequestID --> CORS["CORS"]
    CORS --> API["FastAPI route"]
    API -. "future protected route uses" .-> Dependency["require_role dependency"]
    Dependency --> Verify["Verify signature, expiry,<br/>subject, and audience"]
    Verify --> Role{"Role meets route minimum?"}
    Role -->|Yes| Handler["Continue to route handler"]
    Role -->|No or invalid token| Deny["401 or 403 response"]
    Handler --> Response["HTTP response"]
```

The role ladder is intentionally simple: a higher role includes the capabilities
of lower roles. The check is a reusable building block; the support endpoints
that will use it are added in later API work.

**Design change:** identity and authorization became explicit decisions at the
route boundary instead of assumptions made by the application.

## Checkpoint 2 — P3-3: Redis request limiting

P3-3 added a request counter in front of the API:

- The counter uses a fixed one-minute window for each client network address.
- The address is hashed for the Redis key; the limiter does not trust a
  caller-supplied forwarded-address header.
- The demo limit is 120 requests per minute.
- Requests within the limit continue; excess requests receive a `429` response
  with a retry time.
- If Redis is unavailable, the service returns a temporary `503` response
  rather than silently bypassing the limit.
- Offline development can use fake Redis, while a configured Redis URL selects
  the real Redis service.

P3-1 and P3-3 were independent implementation branches. The rate limiter is a
separate check from identity: it limits how quickly a client can call the API,
whether or not a particular route requires a signed-in role.

```mermaid
flowchart LR
    Client["HTTP client"] --> RequestID["Request-ID"]
    RequestID --> CORS["CORS"]
    CORS --> Limiter["Rate-limit middleware"]
    Limiter --> Counter{"Redis fixed-window<br/>counter"}
    Counter -->|Under limit| API["FastAPI application"]
    Counter -->|Over limit| TooMany["429 + retry time"]
    Counter -->|Redis unavailable| Unavailable["503 temporary error"]
    Settings["Redis URL or fake-Redis setting"] --> RedisChoice["Redis client factory"]
    RedisChoice --> Counter
```

**Design change:** the service gained a shared traffic guard backed by Redis,
with an offline implementation for tests and development.

## Planned checkpoint — P3-2: Demo authentication routes and tokens

P3-2 is still pending. The planned addition is a demo sign-in route that issues
an eight-hour token for one of the demo users. That route would give a developer
or interviewer a simple way to obtain a token that P3-1 can already verify.

```mermaid
flowchart LR
    DemoUser["Demo user"] -. "planned sign-in request" .-> Login["Demo auth route<br/>P3-2 pending"]
    Login -. "planned token issuance" .-> Issuer["Issue signed token<br/>8-hour expiry"]
    Issuer -. "planned response" .-> Client["Client stores token"]
    Client -->|Bearer token on later requests| ExistingCheck["P3-1 token and role check"]
```

Dashed arrows mark planned work, not current behavior. No demo login endpoint or
token issuer is included in the current Phase 3 implementation.

The current task status has P3-4 complete while P3-2 remains pending. The
middleware can be wired independently of the demo sign-in route, but Phase 3
remains in progress until P3-2 is delivered.

## Checkpoint 4 — P3-4: Audit recording and middleware wiring

P3-4 connected the request safeguards into the HTTP pipeline and began writing
audit entries:

- The request-ID layer wraps CORS so normal responses and browser preflight
  responses both receive an `X-Request-ID`.
- CORS applies the configured browser-origin rules.
- The rate limiter runs before the API.
- The audit middleware observes the result of each non-GET HTTP request that
  reaches the API and writes its method, path, status, and request ID.
- A validated identity is made available to the audit layer; when a matching
  profile exists, its profile ID is linked to the audit entry. The request body
  and query string are not stored.
- The Redis client is closed during application shutdown.

The audit-log table was designed in Phase 2; P3-4 adds the runtime path that
writes records to it.

```mermaid
flowchart LR
    Client["Browser or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS middleware"]
    CORS --> Limiter["Rate-limit middleware"]
    Limiter --> Audit["Audit middleware"]
    Audit --> API["FastAPI application"]
    API --> Health["Current health routes"]
    API -. "future protected route uses" .-> RequireRole["JWT / role dependency"]
    API -->|Response status| Audit
    Audit -->|Non-GET summary| Repository["AuditLogRepository"]
    Repository --> DB["Profiles and audit_logs"]
    Audit -->|HTTP response| Limiter
    Limiter --> CORS
    CORS --> RequestID
    RequestID -->|Response with X-Request-ID| Client
```

**Design change:** the separate request controls became one ordered pipeline.
The audit recorder can connect the response result with the tracking number and,
when available, the authenticated profile.

## Current design — after the completed Phase 3 subtasks

P3-1, P3-3, and P3-4 are implemented and validated locally. P3-2 remains pending,
so the current design has a token verifier but no demo route that issues tokens.
The application still exposes health routes rather than the future ticket and
customer APIs.

```mermaid
flowchart TB
    subgraph RequestPath["Current HTTP request path"]
        Client["Browser or API client"] --> RequestID["Request-ID"]
        RequestID --> CORS["CORS"]
        CORS --> Limiter["Redis rate limiter"]
        Limiter --> Audit["Audit recorder"]
        Audit --> API["FastAPI application"]
        API --> Health["Health routes currently exposed"]
        API -. "dependency ready for protected routes" .-> RequireRole["JWT verification<br/>and role check"]
        Audit --> DB["Audit logs in configured database"]
        Limiter -->|Over limit| RateError["429 + retry time"]
        Limiter -->|Redis unavailable| RedisError["503 temporary error"]
        RateError --> CORS
        RedisError --> CORS
        API -->|Response| Audit
        Audit --> Limiter
        Limiter --> CORS
        CORS --> RequestID
        RequestID -->|Response + tracking ID| Client
    end

    subgraph Offline["Offline development and tests"]
        Tests["Pytest"] --> FakeRedis["Fake Redis"]
        Tests --> SQLite["Temporary SQLite"]
        FakeRedis --> Limiter
        SQLite --> DB
    end

    subgraph Pending["Not implemented yet: P3-2"]
        DemoUser["Demo user"] -.-> Login["Demo sign-in route"]
        Login -.-> Token["Demo token issuer"]
        Token -.-> Client
    end
```

The HTTP request flow is **RequestID → CORS → RateLimit → Audit → FastAPI**.
The token and role check is a FastAPI dependency used by a route when that route
requires authentication; it is not another outer middleware layer.

## Planned Phase 3 completion design

When P3-2 is implemented, the demo sign-in route will add a token-issuing path to
the current design. The existing request pipeline and token checker do not need
to be replaced; the sign-in route supplies a supported way to obtain a token.
The ticket and customer routes that will use role checks remain later work.
This is the intended design, not a claim that the pending task is complete.

```mermaid
flowchart LR
    DemoUser["Demo user"] --> Login["Planned demo sign-in route"]
    Login --> Token["Planned signed token<br/>eight-hour expiry"]
    Token --> Client["Browser or API client"]
    Client --> RequestID["Request-ID"]
    RequestID --> CORS["CORS"]
    CORS --> Limiter["Redis rate limiter"]
    Limiter --> Audit["Audit recorder"]
    Audit --> API["Protected API route"]
    API -. "future protected support route" .-> Verify["Existing JWT and role check"]
    Verify --> Result["Allowed operation or 401 / 403"]
    API -->|Non-GET result| AuditLog["Audit log"]
```

## What this phase deliberately leaves for later

Phase 3 provides identity and request safeguards, but it does not yet provide:

- the demo sign-in route and token issuer from P3-2;
- the full ticket and customer APIs that will apply role checks;
- ticket investigation, knowledge retrieval, or AI resolution workflows; or
- a live Redis, PostgreSQL, or cloud deployment.

The current tests use local SQLite and fake Redis. No real cloud account or
customer data was used.

## One-minute explanation

> “At the beginning of Phase 3, CloudDesk could run and store demo records, but
> it did not yet check who was calling the service, slow down excessive traffic,
> or create an audit trail for important requests. I added a reusable signed-token
> and role check, a Redis-backed request limit, and an audit recorder, then
> connected them in a tested request pipeline. The service now has those
> safeguards, but the demo sign-in route that issues tokens is still pending, and
> the ticket APIs that will use these protections come later.”

## Source map

- P3-1: [`security.py`](../../backend/app/core/security.py),
  [`test_security.py`](../../tests/unit/test_security.py)
- P3-2, pending: [`TASKS.md`](../../TASKS.md)
- P3-3: [`redis.py`](../../backend/app/core/redis.py),
  [`rate_limit.py`](../../backend/app/middleware/rate_limit.py),
  [`test_rate_limit.py`](../../tests/unit/test_rate_limit.py)
- P3-4: [`audit.py`](../../backend/app/middleware/audit.py),
  [`request_id.py`](../../backend/app/middleware/request_id.py),
  [`main.py`](../../backend/app/main.py),
  [`test_audit_middleware.py`](../../tests/api/test_audit_middleware.py)
- Phase acceptance notes and task status:
  [`PLAN_PHASE.md`](../../PLAN_PHASE.md), [`TASKS.md`](../../TASKS.md),
  [`MEMORY.md`](../../MEMORY.md)

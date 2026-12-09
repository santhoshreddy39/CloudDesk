# Phase 3 Interview Q&A — CloudDesk Identity and Request Guards

This question bank covers Phase 3: JWT verification and role checks, Redis rate
limiting, request IDs, audit recording, middleware order, and offline validation.
Answers begin in plain language and add implementation detail for technical
follow-ups.

Phase 3 adds safeguards around the API. It does not yet include demo token
issuance, ticket APIs, or the AI support workflow.

## A short opening answer

> "In Phase 3, I added the security and operational checks around CloudDesk's
> API. Routes can verify signed tokens and roles, a Redis-backed limiter controls
> request volume, every request gets a tracking ID, and non-GET requests that
> reach the API are recorded in the audit log. I wired these pieces into a
> tested middleware pipeline and kept the tests offline. The demo sign-in route
> is still pending, so Phase 3 is not complete yet."

## Product and scope

### 1. What is CloudDesk?

CloudDesk is a planned support-resolution platform for support agents at a
fictional SaaS company. It will help agents investigate customer tickets and
propose resolutions. Phase 3 builds safeguards for the API; it does not yet
process or resolve tickets.

### 2. What problem did Phase 3 solve?

It added controls that were missing from the earlier runtime and data phases:
the API can verify a caller's signed identity and role, limit excessive traffic,
trace requests, and record important request outcomes.

### 3. Why add these controls before building the full support API?

The ticket and customer endpoints will need identity checks, predictable traffic
limits, and an audit trail. Building these foundations first gives later routes
reusable controls instead of requiring each route to invent its own.

### 4. Which Phase 3 tasks are complete?

P3-1 (JWT verification and `require_role`), P3-3 (Redis rate limiting), and
P3-4 (audit middleware and final middleware wiring) are implemented. P3-2
(demo authentication routes and token issuance) remains pending.

### 5. Does the application have a complete sign-in experience now?

No. The API can verify an appropriately signed token and enforce its role, but
the Phase 3 demo login route that would issue a token has not been implemented.
The later ticket and customer APIs that will use role checks are not present
either.

### 6. What routes are available at this stage?

The application still exposes health routes. The support ticket and customer
routes belong to later work. The middleware and authentication mechanisms are
tested directly even though there are not yet support endpoints to demonstrate
them end to end.

### 7. What does Phase 3 deliberately leave out?

Demo token issuance, ticket and customer APIs, ticket investigation and
resolution, Docker Compose networking, live Redis or PostgreSQL hosting, and
cloud deployment are not Phase 3 deliverables.

## Architecture and request flow

### 8. Can you explain the Phase 3 architecture simply?

An incoming request passes through a set of guards before it reaches FastAPI.
The service gives it a tracking number, applies browser-origin rules, checks
the traffic limit, and then lets the API route handle it. The audit layer saves
the outcome of non-GET requests that reach it.

### 9. What is the implemented HTTP middleware order?

The request direction is:

`RequestIdMiddleware -> CORS -> RateLimitMiddleware -> AuditMiddleware -> FastAPI`

The response travels outward through those layers in reverse. The ordering is
assembled explicitly in `create_app()` in [main.py](../../backend/app/main.py).

### 10. Why is the request-ID layer outside CORS?

That placement lets the request-ID layer attach `X-Request-ID` to responses
handled by CORS itself, including browser preflight responses. It also adds the
ID to rate-limit error responses such as `429` and `503`.

### 11. What is CORS, and is it an authentication mechanism?

CORS controls which browser origins may call the API and which response headers
the browser may read. It does not establish a user's identity or decide whether
that user is allowed to perform an action; JWT and role checks handle that.

### 12. What happens to a browser preflight request?

The outer CORS middleware handles a valid preflight before the request reaches
the rate limiter, audit middleware, or FastAPI route. Request-ID middleware
still wraps CORS, so the preflight response receives `X-Request-ID`.

### 13. Is authentication implemented as another outer middleware?

No. JWT verification and role authorization are a FastAPI dependency. A route
declares `require_role(...)` when it needs access control. This keeps identity
and permission checks at the route boundary rather than treating every route
the same.

## JWT authentication and roles

### 14. What is a JWT?

A JSON Web Token is a signed set of claims. CloudDesk verifies the signature
before trusting the identity and role claims. A valid signature helps detect
tampering; it does not encrypt the token contents.

### 15. What does CloudDesk validate in an access token?

The verifier pins the algorithm to HS256, checks the signature and expiry,
requires a subject (`sub`) and expiry (`exp`), and checks the audience is
`authenticated`. It also requires application metadata containing a recognized
application role.

### 16. Where does the application role come from?

It comes from the signed `app_metadata.role` claim. CloudDesk does not use
Supabase's top-level `role` claim as the application's viewer/agent/admin role;
that top-level claim represents a database role.

### 17. What roles are supported?

The application roles are `viewer`, `agent`, and `admin`. Their permission
levels are ordered: viewer is level 1, agent is level 2, and admin is level 3.
A higher role meets a lower minimum requirement.

### 18. How does `require_role` work?

The route declares a minimum role, such as agent. The dependency extracts a
Bearer token, validates it, creates an authenticated-user principal, and
compares the user's role with the route's minimum. It returns the principal to
the route when the check succeeds.

### 19. What is the difference between `401` and `403`?

`401 Unauthorized` means the request has no acceptable credentials, or the
token is invalid. `403 Forbidden` means the token identifies a valid user, but
that user's role is below the route's required minimum.

### 20. What happens when the JWT secret is missing?

The verifier returns a server configuration error (`500`) rather than treating
the token as valid or returning a misleading authentication failure. In a real
deployment, the secret must be configured securely.

### 21. How is the effective JWT secret selected?

The settings object prefers a non-empty Supabase JWT secret when configured.
Otherwise it uses the configured JWT secret. The local development value is
not suitable as a production secret.

### 22. Does the verifier check the token issuer?

No issuer claim is checked by the current verifier. It checks the signature,
algorithm, audience, required claims, and application role. If deployment
requirements call for a specific issuer, that validation should be added
explicitly.

### 23. Does Phase 3 support token refresh or revocation?

No. The current component verifies a presented token; it does not issue,
refresh, revoke, or maintain a token blacklist. Demo token issuance is the
pending P3-2 task.

### 24. Why is a valid token not enough by itself?

A valid token establishes a signed identity, but the role check answers a
different question: whether that identity can perform a particular operation.
Authentication and authorization are related but separate checks.

### 25. How does the audit layer learn who made a request?

After a protected route's dependency validates the token, it places the
authenticated principal on request state. The audit middleware can then look
up a matching profile and associate its profile ID with the audit record.

### 26. Can an authenticated subject have no profile row?

Yes. The audit middleware still records the request, but the actor link is
empty when it cannot find a matching profile. A missing profile does not turn a
valid token into a database profile.

## Redis rate limiting

### 27. What is rate limiting?

Rate limiting caps how many requests a client can make in a period. It helps
prevent accidental or abusive traffic from using an unfair share of the API.

### 28. What limit is configured by default?

The default is 120 requests per client per 60-second window. The request limit
comes from `RATE_LIMIT_PER_MINUTE`; the middleware's default window is 60
seconds.

### 29. Is the window fixed or rolling?

It is a fixed window aligned to the Unix-time window number. The middleware
uses the current time bucket in its Redis key and sets the counter expiry to
the end of that bucket. It is not a rolling-window algorithm.

### 30. How is the counter updated?

The middleware runs a small Redis Lua script that increments the key and sets
its expiry on the first increment. Redis runs the script atomically, so
concurrent requests cannot separately increment and initialize the same
counter in an inconsistent order.

### 31. What happens when a client reaches the limit?

Requests up to the configured count are allowed. Once the count is greater
than the limit, the middleware returns `429 Too Many Requests`, includes a
`Retry-After` value in seconds, and does not call the inner application.

### 32. How does the middleware identify a client?

It uses the client address provided by the ASGI connection scope, hashes that
address with SHA-256, and includes the hash and time-window number in the Redis
key. It does not trust a caller-supplied `X-Forwarded-For` header.

### 33. Does hashing the address make it anonymous?

No. It avoids putting the raw address directly in the Redis key, but a
deterministic hash is not a guarantee of anonymity. It should be treated as a
privacy-conscious key format, not a substitute for a privacy review.

### 34. What if the application is behind a reverse proxy?

The current middleware deliberately uses the transport-level client address
and ignores forwarded-address headers. Behind a proxy, that address may be the
proxy itself. A production deployment would need a carefully configured
trusted-proxy strategy before using forwarded client addresses.

### 35. What happens if Redis is unavailable?

The middleware returns `503 Service Unavailable` with a short `Retry-After`
value and does not pass the request to FastAPI. This is a fail-closed choice:
the service does not silently disable the traffic limit when its storage is
unavailable.

### 36. Why choose fail-closed behavior?

It preserves the traffic-protection guarantee during a Redis failure. The
trade-off is reduced availability: legitimate users may receive a temporary
error. The choice should be reviewed against the production threat model and
availability goals.

### 37. How does the application choose real Redis or fake Redis?

`create_redis_client()` selects fake Redis when `USE_FAKE_REDIS=true` or when
`REDIS_URL` is empty. Otherwise it creates a real Redis client from the
configured URL. The fake setting takes precedence over a configured URL.

### 38. Why use fake Redis?

It lets local development and tests exercise the rate-limit path without
requiring a Redis server, Docker, credentials, or network access. It keeps the
test environment offline.

### 39. Is fake Redis shared across multiple application processes?

No. Fake Redis is in-process memory, so separate worker processes do not share
its counters. A configured real Redis service provides shared counters to
multiple backend instances using the same key space.

### 40. What is a trade-off of fixed windows?

They are simple and efficient, but a client can make requests near the end of
one window and again near the start of the next. That can create a short burst
across a window boundary. A rolling or token-bucket design could smooth that
behavior if the product needs it.

## Audit records and request IDs

### 41. What is the difference between application logs and audit records?

Application logs help developers and operators diagnose service behavior.
Audit records are database entries about state-changing or otherwise
non-GET requests, including their outcome and tracking ID. They serve different
operational purposes.

### 42. What information does an audit record contain?

The middleware records the HTTP method, request path, response status, request
ID, optional actor profile ID, and an empty details object. It does not copy
the request body or query string into the record.

### 43. Why are request bodies and query strings not recorded?

They can contain customer content, credentials, or other sensitive values.
Keeping the audit record to operational metadata reduces unnecessary exposure.

### 44. Does the audit middleware record every HTTP request?

No. It skips GET requests. It records non-GET requests that reach the audit
middleware. A browser preflight is normally handled by the outer CORS layer,
and a request rejected by the rate limiter does not reach the audit layer.

### 45. Are there audit records from the current health routes?

The current routes are health checks, which use GET, so normal health calls do
not create audit records. The middleware's behavior is tested directly, and
later non-GET support endpoints will pass through it.

### 46. How does the audit middleware capture the response status?

It wraps the ASGI `send` function and observes the `http.response.start`
message. If the application raises before sending a response, the middleware
uses 500 as the recorded status and writes the record in its `finally` block.

### 47. What happens if no matching profile exists?

The request is still written to the audit table, but `actor_id` is null. The
record can still be correlated through its request ID and other metadata.

### 48. What happens if audit persistence itself fails?

The current code does not swallow audit database errors. The audit write is
awaited and committed, so a database failure can affect request processing.
That is an explicit reliability trade-off to review before production; a
durable queue or outbox design could decouple the write while preserving
delivery guarantees.

### 49. Did Phase 3 create the audit table?

No. The audit-log table and repository existed from Phase 2. P3-4 adds the
middleware path that captures request outcomes and writes audit rows.

### 50. What is a request ID?

It is a tracking number for one HTTP request. Operators can use it to connect
the response, audit record, and structured logs associated with that request.

### 51. How does the service choose a request ID?

It accepts exactly one caller-provided value if it is ASCII and matches
`[A-Za-z0-9._:-]{1,128}`. If the header is missing, duplicated, non-ASCII, or
malformed, it creates a UUID.

### 52. Does the response always carry the request ID?

The outer request-ID middleware adds `X-Request-ID` to HTTP responses,
including application errors and responses produced by CORS or rate limiting.
It replaces any existing response header value with the ID selected for that
request.

### 53. Is a request ID an authentication credential?

No. It is a correlation value, not proof of identity or permission. A caller
may supply a well-formed ID, so it must never be treated as a trusted user
identity.

### 54. How is the request ID connected to logs?

The middleware binds the ID into the logging context for the duration of the
request. The structured logging system can then include it with log entries
created in that request's context.

### 55. Does the audit path store a query string or full URL?

It stores `scope["path"]`, not the query string. Paths can still contain
identifiers, so production systems should review route design and retention
requirements if path values could be sensitive.

## Lifecycle, testing, and deployment

### 56. What happens during application startup?

The lifespan creates tables when the configured database is SQLite. If demo
mode is enabled, it runs the demo-data bootstrap against the configured
database. PostgreSQL tables are expected to have been prepared separately
through migrations.

### 57. What happens during shutdown?

The application closes the rate-limit Redis client and disposes the SQLAlchemy
database engine. Cleanup is in the lifespan's `finally` path so it also runs
when startup or serving ends with an error.

### 58. Does `/health/ready` prove that Redis or PostgreSQL is reachable?

No. Readiness reports whether the settings look configured; it does not prove a
live network connection to Redis or PostgreSQL. `/health/live` is a lightweight
process-liveness check.

### 59. How are Phase 3 tests kept offline?

The tests use temporary SQLite and fake Redis, and token tests create local
test tokens with a test secret. They do not need a live Redis service,
PostgreSQL account, cloud credentials, or an external identity provider.

### 60. What behaviors are tested?

Tests cover valid and invalid JWTs, missing and expired claims, audience and
algorithm checks, role hierarchy, fixed-window limits, retry headers, Redis
failure behavior, audit fields, actor association, request IDs, and the exact
middleware wrapping order.

### 61. How was Phase 3 validated locally?

The last recorded offline run reported 63 passing tests with
`PYTHONPATH=backend;.`; Ruff and `uv lock --check` were also clean. This is the
repository's recorded validation status, not a claim that those commands were
rerun as part of this document task.

### 62. Was the application deployed to Docker or a cloud provider?

No. The current Phase 3 runtime is a local Python/Uvicorn process. The
repository has no Dockerfiles or Compose configuration for this phase, and no
live cloud deployment was performed.

### 63. What is the planned high-level network topology?

The broader target is browser to Next.js frontend to FastAPI backend, with the
backend connecting to data services such as Redis and PostgreSQL. It is a
future design, not Phase 3 infrastructure that has been created or validated.

### 64. What is the limitation of using fake Redis in tests?

It verifies the middleware logic without a real network, but it does not prove
Redis server availability, network routing, authentication, TLS, or production
latency. Those require integration testing against a real Redis deployment.

## Design and reflection questions

### 65. Why keep rate limiting separate from authorization?

They solve different problems. Rate limiting controls request frequency,
regardless of the user's role. Authorization decides whether a particular
identity may perform an operation. Keeping them separate makes each rule
clearer and reusable.

### 66. Why use a FastAPI dependency for roles instead of checking inside every
handler?

A dependency centralizes token parsing and role comparison. Routes state the
minimum access they require, and handlers do not need to duplicate security
logic.

### 67. What are the most important production follow-ups?

Complete and test the demo token issuer; configure secrets through a managed
secret store; validate a trusted-proxy strategy; decide how audit database
failures should affect requests; add real dependency connectivity checks; and
test Redis and database connections in the deployment environment.

### 68. What is one security principle reflected in this phase?

Do not silently weaken a control when its dependency fails. For example, when
Redis cannot enforce the request limit, the middleware returns a temporary
error rather than allowing unlimited traffic.

### 69. What trade-off did the middleware order make?

Putting request IDs outside CORS ensures that even preflight responses receive
tracking IDs. Putting rate limiting before audit means rejected requests do
not create audit rows. That keeps the audit layer focused on requests that
reach the API, but a separate security-event log could be considered if
rejected traffic needs a durable record.

### 70. What would you improve in the rate limiter for a larger deployment?

I would measure real traffic and decide whether the fixed-window burst
behavior is acceptable. Depending on the requirement, I could adopt a
token-bucket or sliding-window algorithm, add metrics, and test shared behavior
across multiple backend instances using a real Redis service.

### 71. How would you explain the whole phase to a non-technical interviewer?

CloudDesk now checks access passes, prevents one caller from flooding the
service, gives each request a tracking number, and writes a record of important
requests. These safeguards are tested locally. The sign-in route that issues
the access passes and the ticket-handling features are still future work.

## Quick facts to remember

- **Phase 3 goal:** identity checks and request safeguards around the API.
- **Completed tasks:** P3-1 JWT/roles, P3-3 Redis rate limiting, P3-4 audit and
  middleware wiring.
- **Pending task:** P3-2 demo sign-in route and token issuance.
- **HTTP order:** Request ID -> CORS -> rate limit -> audit -> FastAPI.
- **Roles:** `viewer < agent < admin`; a route declares its minimum role.
- **JWT checks:** HS256, signature, `exp`, `sub`, audience `authenticated`, and
  `app_metadata.role`.
- **Rate limit:** 120 requests per client per 60-second fixed window by default;
  over-limit is `429`, Redis failure is `503`.
- **Audit:** non-GET requests reaching audit; stores method, path, status,
  request ID, optional profile ID; not body or query string.
- **Request ID:** validated caller value or generated UUID; returned as
  `X-Request-ID`.
- **Testing:** offline SQLite and fake Redis; last recorded suite result was 63
  passing tests.
- **Deployment:** no Phase 3 Docker network or live cloud deployment.

## Related Phase 3 material

- [Phase 3 explanation](../explain_codebase/phase3_explained.md)
- [Phase 3 system design evolution](../design_evolution/Phase3_Project_System_Design_Evolution.md)
- [Phase 3 infrastructure design evolution](../Infra_design_evolution/Phase3_Infra_design_evolution.md)
- [Phase 3 implementation plan](../../PLAN_PHASE.md)
- [Phase 3 task tracker](../../TASKS.md)

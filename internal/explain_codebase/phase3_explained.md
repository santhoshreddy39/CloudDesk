# Phase 3 Explained: Keeping CloudDesk Safe and Accountable

## What Phase 3 accomplishes

Phase 1 prepared CloudDesk to run. Phase 2 gave it a reliable place to store
information. Phase 3 adds the checks around the application so it can tell who is
making a request, limit excessive traffic, and keep a record of important actions.

Think of a support center with a staffed entrance:

- The **access pass** shows who a visitor is and what they are allowed to do.
- The **queue counter** prevents one visitor from overwhelming the service desk.
- The **tracking number** helps staff follow a request from arrival to response.
- The **activity book** records important requests and their outcomes.

These are safeguards around the application. They do not yet investigate or
resolve customer tickets.

## How a request moves through Phase 3

```mermaid
sequenceDiagram
    participant Client as Browser or client
    participant ID as Request ID
    participant CORS as Browser-origin check
    participant Limit as Rate limiter
    participant Audit as Audit recorder
    participant API as CloudDesk API
    participant DB as Audit log database

    Client->>ID: Send a request
    ID->>ID: Keep a safe tracking number or create one
    ID->>CORS: Pass the request with its tracking number
    alt Browser preflight request
        CORS-->>ID: Return the preflight answer
        ID-->>Client: Return answer with tracking number
    else Regular request
        CORS->>Limit: Allow the configured browser origin
        Limit->>Limit: Check this client's request count in Redis
        alt Request limit exceeded
            Limit-->>CORS: Return 429 and when to retry
            CORS-->>ID: Return the response
            ID-->>Client: Return response with tracking number
        else Request allowed
            Limit->>Audit: Pass the request
            Audit->>API: Let the API handle it
            API->>API: Check the signed access pass and role when required
            API-->>Audit: Return the result and status
            Audit->>DB: Save a summary for non-GET requests
            Audit-->>Limit: Return the result
            Limit-->>CORS: Return the result
            CORS-->>ID: Return the result
            ID-->>Client: Return response with tracking number
        end
    end
```

In everyday terms, CloudDesk labels the request first, checks that the browser is
allowed to call it, checks that the caller is not sending too many requests, and
then lets the API handle it. When a non-GET request finishes, the audit recorder
saves a short summary of what happened. It does not save the customer's message,
the request body, or query-string values.

The tracking-number layer wraps the browser-origin check. That matters because
browsers sometimes make a preliminary “may I call this service?” request; those
answers also receive a tracking number.

## The main protections, in plain language

### 1. Signed access passes and roles

A JSON Web Token (JWT) is like an identity card with a tamper-proof seal. CloudDesk
checks the seal, its expiry, and that it was issued for this application before
trusting the identity and role written inside it.

The role check follows a simple ladder:

| Role | Plain-language access |
|---|---|
| `viewer` | Can look at information. |
| `agent` | Can do viewer tasks and handle support work. |
| `admin` | Can do agent tasks and manage administrative settings. |

An API operation can ask for a minimum role. For example, an operation that needs
an agent will reject a viewer, while an admin is allowed because that role is
higher on the ladder. A missing, expired, incorrectly signed, or unsuitable token
is rejected rather than treated as a valid identity.

**Important current boundary:** the token-checking and role-checking mechanism is
implemented, but Phase 3's demo login route and demo-token issuer are still
pending. The ticket and customer APIs that will use these checks are also later
work. So this phase provides the security mechanism; it does not yet provide a
complete sign-in experience or protect ticket actions that have not been built.

### 2. A fair-use queue

CloudDesk counts requests from each client's network address in a one-minute
window. The demo limit is 120 requests per minute. A caller that goes over the
limit receives a “slow down and try again” response, including how long to wait.

The count is kept in Redis, a fast counter service. In offline development and
tests, CloudDesk can use a fake Redis service so no cloud account is needed. If
the counter service is unavailable, CloudDesk returns a temporary service error
instead of silently allowing unlimited requests.

### 3. A tracking number

Every HTTP request receives an `X-Request-ID`. CloudDesk keeps a safe ID supplied
by the caller or creates one when it is missing or malformed. The same ID is
returned with the response and is available to the audit recorder. This is like a
reference number that helps an operator connect a report from a user to the
matching service activity.

### 4. An activity book

For requests other than `GET` (the usual method for simply reading information)
that reach the API, CloudDesk stores a short audit entry containing:
preflight checks do not change data and are answered by the browser-origin layer
before the audit recorder:

- the request method and path;
- the response status, such as success or not found;
- the request ID; and
- the signed-in actor when a matching user profile exists.

If there is no matching profile, the request is still recorded without an actor
link. The request body, customer message, query string, and credentials are not
copied into this audit entry.

## The main project pieces

| Project piece | What it does | Plain-language explanation |
|---|---|---|
| [`security.py`](../../backend/app/core/security.py) | Checks signed tokens and enforces the viewer/agent/admin role ladder. | The identity-card checker and access-level policy. |
| [`rate_limit.py`](../../backend/app/middleware/rate_limit.py) | Counts requests per client and returns a retry response when the limit is exceeded. | The queue counter that keeps one caller from taking all the service capacity. |
| [`redis.py`](../../backend/app/core/redis.py) | Creates the configured Redis client or the offline fake client. | Connects the queue counter to the real or practice service. |
| [`request_id.py`](../../backend/app/middleware/request_id.py) | Keeps or creates a safe request ID and returns it in the response. | Gives each request a trackable reference number. |
| [`audit.py`](../../backend/app/middleware/audit.py) | Writes a database record for non-GET requests after the API responds. | The activity book for important requests and their outcomes. |
| [`identity.py`](../../backend/app/repositories/identity.py) | Provides database operations for profiles and audit records. | The filing-desk helper used to look up an actor and save the audit entry. |
| [`main.py`](../../backend/app/main.py) | Connects the request-ID, browser-origin, rate-limit, and audit layers around the API. | The assembly point that puts the entrance checks in the right order. |
| [`test_security.py`](../../tests/unit/test_security.py), [`test_rate_limit.py`](../../tests/unit/test_rate_limit.py), and [`test_audit_middleware.py`](../../tests/api/test_audit_middleware.py) | Check identity rules, request limits, audit records, and middleware order. | Rehearsal checks that make sure the safeguards work before a real deployment. |

## What happens in common situations

- **A token is missing or invalid:** the protected operation rejects the request
  instead of guessing who the caller is.
- **A viewer attempts an agent-only operation:** the role check denies the action.
- **A caller sends too many requests:** CloudDesk returns a limit response with a
  retry time.
- **Redis is unavailable:** CloudDesk fails safely with a temporary service
  response rather than bypassing the limit.
- **A non-GET request finishes:** the result is written to the audit log with its
  tracking number.
- **A support request needs investigation:** an operator can use the tracking
  number to find its related service activity.

## How Phase 3 is checked

The offline test suite checks valid and invalid tokens, role permissions, request
limits, audit records, request IDs, and the order in which the middleware is
connected. The tests use local SQLite and fake Redis; they do not need a real
customer account, cloud database, or Redis server. The current local test run
passed 63 tests.

No live cloud credentials were used, and no PostgreSQL or Supabase account was
changed.

## What is complete and what remains

Three of the four Phase 3 tasks are implemented and validated locally:

- **P3-1:** signed-token validation and role checks;
- **P3-3:** Redis-based request limiting; and
- **P3-4:** audit recording and middleware wiring.

**P3-2, demo authentication routes and token issuance, remains pending.** Phase 3
is therefore still in progress. The sign-in experience and the protected support
API routes will be added in later tasks.

## Interview-ready explanation

> “In Phase 3, I added the safety checks that sit around CloudDesk before it can
> handle support work. The application can verify a signed access token and check
> whether the person is a viewer, agent, or administrator. It also limits how
> quickly one client can send requests, gives every request a tracking number,
> and records actions other than simple reads with their results. These controls
> are tested locally without relying on cloud services. The token-checking
> foundation is ready, but the demo sign-in route is still a remaining task, so
> I would not describe Phase 3 as fully finished yet.”

## Files behind this explanation

- Token validation and roles: [`security.py`](../../backend/app/core/security.py)
- Request counting and Redis client: [`rate_limit.py`](../../backend/app/middleware/rate_limit.py) and [`redis.py`](../../backend/app/core/redis.py)
- Request tracking and audit: [`request_id.py`](../../backend/app/middleware/request_id.py) and [`audit.py`](../../backend/app/middleware/audit.py)
- Application wiring: [`main.py`](../../backend/app/main.py)
- Phase tasks and acceptance notes: [`TASKS.md`](../../TASKS.md) and [`PLAN_PHASE.md`](../../PLAN_PHASE.md)

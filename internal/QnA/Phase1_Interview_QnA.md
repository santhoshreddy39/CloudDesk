# Phase 1 Interview Q&A — CloudDesk Runtime Foundation

This question bank covers Phase 1 only: settings, JSON logging, health routes,
request IDs, the offline pytest harness, and local developer commands. Answers
are written so they can be given to a non-technical interviewer, with technical
details included when a deeper follow-up is likely.

Phase 1 is the service foundation. It is not yet the complete ticket-support
product.

## A short opening answer

> “Phase 1 turned a small Python project into a locally runnable and testable API
> foundation. It added configurable settings, structured logs, request tracking,
> health endpoints, offline tests, and repeatable developer commands. That gives
> later ticket and AI features a reliable base. Docker deployment and ticket
> processing are later work, not Phase 1 deliverables.”

## Product and scope

### 1. What is CloudDesk?

CloudDesk is planned as an internal support-resolution platform for support
agents at a fictional SaaS company. A future version will help agents investigate
tickets and propose resolutions. Phase 1 builds the service foundation; it does
not yet handle tickets.

### 2. What problem did Phase 1 solve?

It solved the “how do we run and inspect this reliably?” problem. Before adding
business features, the project needed a predictable way to load configuration,
start an API, identify requests, report basic health, and run tests without live
services.

### 3. Why build a foundation before the AI features?

AI features still need dependable application basics: configuration, service
startup, troubleshooting information, and repeatable tests. Building these first
makes later features easier to test and safer to operate.

### 4. What can someone use at the end of Phase 1?

They can start the local API and call its health endpoints. Developers can also
run the offline test suite and lint checks. They cannot yet create or resolve a
support ticket through the application.

### 5. What does Phase 1 deliberately leave out?

Ticket storage and APIs, agent authentication, knowledge search, AI
investigation, approval workflows, customer replies, the frontend console, and
Docker deployment are later-phase work.

### 6. Who is the end user?

The planned product is for CloudDesk support agents, not for CloudDesk customers
to chat with directly. Phase 1 itself is mainly used by developers and service
operators.

## Architecture and request flow

### 7. Can you explain the Phase 1 architecture simply?

A local web server receives a request, gives it a tracking ID, applies browser
cross-origin rules, and routes it to a health endpoint. The response carries the
tracking ID back. The service writes structured logs to its output, and a
separate offline test path checks the behavior.

### 8. What happens when a health request arrives?

The request first reaches request-ID middleware. It then passes through CORS and
into FastAPI, where the health router handles it. On the way back, CORS adds its
response headers and the request-ID middleware adds `X-Request-ID`.

### 9. What is middleware?

Middleware is a layer around the application that can process a request before
the route sees it and adjust the response before the caller receives it. In
Phase 1, it is used for request tracking and CORS.

### 10. What order do requests pass through in Phase 1?

The implemented outer-to-inner path is:

`RequestIdMiddleware → CORS → FastAPI routes`

The response passes back through CORS and then the request-ID middleware. Later
phases may add other layers such as authentication, rate limiting, and auditing.

### 11. What is CORS?

CORS is a browser rule that controls which web origins may call an API. CloudDesk
uses the configured allowed origins and exposes `X-Request-ID` so the browser
can read it. CORS is not authentication and does not replace server-side access
control.

### 12. Why does the API have a health router?

It gives operators and hosting probes a simple way to ask whether the service is
running and whether its basic configuration looks ready, without needing to
inspect application internals.

### 13. What are the health endpoints?

- `/health` reports the service name, version, and configured environment.
- `/health/live` says whether the web process is alive; it does not inspect
  dependencies.
- `/health/ready` reports whether the selected database, Redis, vector-store,
  and LLM settings look configured.

### 14. Does `/health/ready` prove that the database or other services are online?

No. In Phase 1 it checks configuration, such as whether a URL or supported
provider choice is present. It does not open a database connection or contact
Redis, Qdrant, or an LLM provider. Real dependency checks belong with the
integrations in later phases.

### 15. Are health endpoints under `/api/v1`?

No. They are intentionally unprefixed so simple service probes can call paths
such as `/health/live` without going through the versioned business API.

### 16. How are unexpected errors returned?

The application returns a generic `500` response instead of sending internal
exception details to the caller. The error is logged with the request context;
the request-ID middleware still adds the tracking ID to the response.

## Settings and configuration

### 17. Where do settings come from?

They come from environment variables or a local `.env` file, with development
defaults for values that are optional. `pydantic-settings` parses and validates
them through one `Settings` model.

### 18. Why use environment settings instead of hard-coding values?

The same code can run with different local, test, or hosted settings without
editing source code. It also keeps environment-specific values out of the
application logic.

### 19. Why are settings cached?

`get_settings()` uses a one-entry cache so the process creates one settings
object and reuses it. If `.env` changes, restart the process so it loads the new
values.

### 20. How are secrets handled?

Secret values use Pydantic's `SecretStr`, which masks them when represented or
serialized through the configured serializers. Passwords in database, Redis,
and Qdrant URLs are also masked when those settings are serialized.

This reduces accidental exposure; it does not mean developers should log
credentials. The built-in JWT value is only a local-development default and
must be replaced for a real deployment.

### 21. What is the difference between `.env` and `.env.example`?

`.env.example` is a committed template with placeholders and demo defaults.
`.env` is a developer's local configuration and is ignored by Git, so personal
credentials should not be committed.

### 22. How does the application select the effective JWT secret?

It prefers a non-empty Supabase JWT secret when configured; otherwise it uses
the configured JWT secret. The local default is for development only.

## Request IDs and logs

### 23. What is a request ID?

It is a tracking number for one HTTP request. If someone reports an API problem,
the request ID helps an operator find the corresponding log entries.

### 24. How is a request ID chosen?

The middleware accepts exactly one caller-provided ID if it is ASCII and
1–128 characters using letters, numbers, period, underscore, colon, or hyphen.
If it is missing, malformed, non-ASCII, or duplicated, the service creates a
UUID instead.

### 25. Why not trust any request ID supplied by the caller?

The caller can supply useful tracing context, but unvalidated values could be
malformed or unsafe to copy into response headers and logs. Validation keeps
the accepted format predictable.

### 26. Does the response always include the request ID?

The Phase 1 HTTP middleware adds `X-Request-ID` to application responses,
including health responses, preflight responses, not-found responses, and
handled errors. It replaces any existing response value with the ID selected
for that request.

### 27. What does “JSON logging” mean?

Instead of writing only a sentence, each log entry is a structured JSON object.
It includes a timestamp, severity level, logger name, message, request ID, and
workflow ID; an exception field is included when the log record carries
exception information. This makes logs easier to search and process.

### 28. Why use `ContextVar` for request context?

`ContextVar` keeps values such as the request ID associated with the current
asynchronous request. It helps avoid mixing IDs when multiple requests are
handled concurrently. The context manager restores the previous value when it
exits, including for nested contexts.

### 29. Why is there a workflow ID field if Phase 1 has no workflow?

The logging foundation is prepared for later workflow phases. In Phase 1 there
is no support workflow producing workflow IDs, so that log field is normally
`null`.

### 30. Where do the logs go?

The logger writes JSON to standard output. That is easy to view during local
development and is a common place for a future container platform to collect
application logs.

## Testing and developer workflow

### 31. How do you test Phase 1?

The repository uses pytest. The suite checks settings and log behavior, health
responses, request-ID handling, offline environment setup, and project setup
rules.

### 32. How do tests avoid calling real services?

`tests/conftest.py` sets demo-safe environment variables before test modules
import the application. It selects the fake LLM, memory vector store, fake Redis
setting, a temporary SQLite URL, and an in-memory checkpoint setting. It
disables external tracing and removes common provider API keys.

These settings make the test process independent of API keys and cloud
credentials. The actual database, Redis, vector-store, and LLM integrations are
not implemented in Phase 1.

### 33. Why must the test environment be configured before importing the app?

The application reads and caches settings during startup. If tests import it
first, it could capture a developer's real environment settings. Loading
`conftest.py` first ensures the app starts with the intended offline settings.

### 34. Why use a temporary SQLite URL?

It gives tests an isolated database location if a test needs SQLite, rather
than pointing at a developer's normal data file. The harness uses a unique
temporary filename and removes the database and SQLite sidecar files at the end
of the pytest session.

### 35. How are asynchronous tests configured?

`pyproject.toml` sets pytest-asyncio to automatic mode and uses a shared session
event loop for tests and async fixtures. This avoids having to add inconsistent
async markers and loop scopes across tests.

### 36. Do the health tests require Docker or a running server?

No. The API tests invoke the ASGI application in-process. That checks the
application's request and response behavior without starting a network server or
Docker.

### 37. What developer commands were added?

- `make setup` installs the locked dependencies and creates `.env` from the
  example only if one is not already present.
- `make backend` starts Uvicorn on port 8000.
- `make test` runs pytest.
- `make lint` runs Ruff.

The Makefile selects the virtual-environment Python path for Windows or
Unix-like systems.

### 38. Why does setup use `uv sync --no-install-project`?

The backend is launched from the `backend` directory through Uvicorn's
`--app-dir` option. Setup needs to install the locked dependencies, but does
not need to install the repository itself as a separate Python package.

### 39. How was Phase 1 validated?

At the P1-4 checkpoint, the offline suite reported 20 passing tests and Ruff
reported no lint errors. The backend command was also started directly and
`/health/live` returned HTTP 200 with a request ID. GNU Make was not installed
in that development environment, so the Makefile wrapper itself was not
invoked there.

## Infrastructure and future work

### 40. Was Phase 1 deployed in Docker?

No. Phase 1 runs as a local Uvicorn process. The repository's architecture
documents a later Docker Compose target, but Dockerfiles, the Compose network,
and a cloud deployment are not Phase 1 deliverables.

### 41. What is the planned high-level Docker route?

The architecture plan is: browser → frontend on port 3000 → backend API on
port 8000 → supporting services such as Redis and Qdrant. The backend also uses
local persistent files for SQLite in the local Compose design, or an external
managed PostgreSQL service when configured. The browser does not talk directly
to databases, Redis, Qdrant, or the LLM provider.

That is a target design, not an already deployed network.

### 42. Is CORS a substitute for authentication?

No. CORS controls which browser origins may read responses. It does not prove a
user's identity or authorize an action. JWT authentication and role checks are
planned in a later phase.

### 43. Does Phase 1 include rate limiting and audit logging?

No. Phase 1 includes request IDs and application logs. Rate limiting and
state-changing request audits are later security work.

### 44. What is the biggest operational limitation at this point?

Readiness is based on configuration, not actual connections. Also, only health
routes exist, so the application cannot yet demonstrate the ticket workflow.
Later phases need to add the real integrations and their connectivity checks.

## Design and reflection questions

### 45. What was an important design choice?

Keeping environment configuration in one settings model and request tracing in
middleware. That gives later application code shared foundations instead of
duplicating those responsibilities in each route.

### 46. What trade-off comes with cached settings?

The process avoids repeatedly parsing configuration and every component sees
the same settings object. The trade-off is that changing `.env` does not update
the running process; it must be restarted.

### 47. How would you extend this in the next phase?

Add persistence and demo data behind repository/service boundaries while
keeping the existing request ID, logging, health, and offline testing
conventions. The health readiness endpoint can then be extended to check the
real database and other integrations.

### 48. What would you improve before production?

Replace local-only secrets with managed secrets, add real dependency health
checks, implement authentication and authorization, add rate limiting and
auditing, and validate the container and deployment setup. Those items are
outside Phase 1.

## Quick facts to remember

- **Phase 1 goal:** bootable, traceable, testable service foundation.
- **Implemented routes:** `/health`, `/health/live`, `/health/ready`.
- **Implemented HTTP path:** Request-ID middleware → CORS → FastAPI.
- **Request ID:** safe caller value or generated UUID; returned in
  `X-Request-ID`.
- **Logs:** structured JSON to standard output; request/workflow context fields.
- **Readiness:** checks configuration, not live service connectivity.
- **Tests:** offline; no API key, Docker, or cloud account required.
- **Docker:** documented as future design, not implemented in Phase 1.
- **Ticket handling:** belongs to later phases.

## Related Phase 1 material

- [Phase 1 explanation](../explain_codebase/phase1_explained.md)
- [Phase 1 system design evolution](../design_evolution/Phase1_Project_System_Design_Evolution.md)
- [Phase 1 infrastructure design evolution](../Infra_design_evolution/Phase1_Infra_design_evolution.md)
- [Phase 1 implementation plan](../../PLAN_PHASE.md)

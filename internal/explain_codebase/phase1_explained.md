# Phase 1 Explained: The CloudDesk Service Foundation

## What Phase 1 accomplished

Phase 1 gives CloudDesk a reliable starting point. It does not yet investigate or
resolve customer tickets. Instead, it prepares the service to start consistently,
identify requests, report its basic health, and be tested without connecting to
real external services.

Think of it as setting up the front desk of a support center before the support
team and its tools arrive:

- The settings are the front desk's instruction book.
- The request ID is a tracking number for each visit.
- Health checks answer whether the front desk is open and configured.
- JSON logs are a clear activity ledger.
- The offline test setup is a practice environment that does not contact real
  customers or services.

## How a request moves through the foundation

1. **The service starts.** It reads its settings from environment variables or a
   local `.env` file, then sets up structured logging.
2. **A request arrives.** The request-ID middleware accepts a safe tracking ID
   supplied by the caller, or creates one. Unsafe or malformed IDs are replaced.
3. **The request is handled.** CORS settings allow the configured browser
   application to call the API. The request ID is added to the response, including
   health-check responses and error responses.
4. **The activity is recorded.** Log entries are written as JSON and include the
   request ID. When a workflow ID is available in a later phase, it can be included
   too.
5. **A health endpoint answers.** The caller receives a simple status rather than
   needing to inspect server internals.

The request ID works like a tracking number on a support case: if someone reports a
problem, the team can use that number to find the related server activity.

## The main pieces, in plain language

| Project piece | What it does | Plain-language explanation |
|---|---|---|
| [`config.py`](../../backend/app/core/config.py) | Loads and caches application settings from environment variables or `.env`. Sensitive values are redacted when settings are serialized. | One place to set how the service should run, without embedding passwords or environment-specific values in code. |
| [`logging.py`](../../backend/app/core/logging.py) | Writes structured JSON log entries and carries request/workflow IDs through the current operation. | A consistent activity ledger that is easier for people and monitoring tools to search. |
| [`request_id.py`](../../backend/app/middleware/request_id.py) | Validates or creates a request ID and adds it to HTTP responses. | Gives each web request a tracking number from arrival through response. |
| [`health.py`](../../backend/app/api/health.py) | Provides `/health`, `/health/live`, and `/health/ready`. | Lets an operator or hosting platform ask whether the service is running and whether its basic configuration is present. |
| [`main.py`](../../backend/app/main.py) | Creates the FastAPI application and connects health routes, CORS, error handling, logging, and request-ID middleware. | The assembly point that wires the service foundation together. |
| [`conftest.py`](../../tests/conftest.py) | Sets test environment variables before application modules are imported. | Makes tests use safe demo settings instead of accidentally depending on a developer's machine or live credentials. |
| `tests/` | Checks settings, logging, health routes, request IDs, and setup behavior. | Practice checks that can be run locally without contacting real customers or services. |
| [`Makefile`](../../Makefile) | Provides short commands for setup, starting the backend, testing, and linting. | A small command menu so developers can run common tasks consistently. |
| [`.env.example`](../../.env.example) | Lists the supported settings with demo-safe values and placeholders. | A template for local configuration; it is not itself a secret file. |

## What the health checks mean

- **`/health`** identifies the service and reports its version and environment.
- **`/health/live`** answers whether the web process is alive. It does not check
  databases or other dependencies.
- **`/health/ready`** checks whether the required connection settings look
  configured for the selected database, Redis, vector store, and language-model
  provider. It returns `ready` or `degraded`.

An important boundary: Phase 1's readiness check verifies configuration, not
whether it can successfully connect to every real service. Later phases add the
actual database, cache, retrieval, and model integrations.

## Why settings and logs matter

The same code can run in different places by changing configuration rather than
editing the application. For example, the local demo uses a fake language-model
provider and an in-memory vector store, while a future hosted environment can
provide different service settings.

Credentials are handled as secret values, and serialized settings hide them.
Database, Redis, and vector-store URLs have their passwords masked when settings
are serialized. Settings are cached for the running process, so a developer
restarts the service after changing `.env`. The committed `.env.example` contains
placeholders only; actual local `.env` files are ignored by Git.
The built-in JWT secret is a local-development default, not a production
credential; a real deployment must provide its own secret through configuration.

Logs are consistently structured instead of being only free-form sentences. A
monitoring tool can filter them by level or request ID. When a workflow is added,
the workflow ID can help link several operations to the same ticket run. Phase 1
does not call an AI model or log its prompts or reasoning; later features must
continue to keep those out of log messages.

## How developers use the foundation

The Makefile offers these common commands:

- `make setup` installs the locked project dependencies and creates `.env` from
  `.env.example` only when a local `.env` does not already exist.
- `make backend` starts the API on port 8000.
- `make test` runs the offline test suite.
- `make lint` checks Python code style.

Tests force demo-safe choices such as the fake language model, in-memory vector
store, fake Redis, and a temporary SQLite URL. They do not need an API key, Docker,
or a cloud account.

## What Phase 1 does not do

Phase 1 is a foundation, not the finished support-resolution product. By itself,
it does not:

- create or store support tickets;
- authenticate support agents;
- search the knowledge base;
- diagnose a customer problem;
- run an AI workflow or approve a refund;
- send a customer reply; or
- deploy the service to a cloud account.

Those capabilities belong to later project work. In broad terms, later phases add
persistent demo data, identity and support APIs, knowledge retrieval, controlled
tools and safety rules, specialist agents and workflows, approval and memory
features, the agent console, and evaluation/deployment support.

## Interview-ready summary

> “In Phase 1, I built the service foundation for CloudDesk. The application loads
> its settings from configuration instead of hard-coding environment-specific
> values, gives every request a traceable ID, and writes structured logs so issues
> can be investigated. It also exposes health checks for the service and its
> configuration. Finally, I set up offline tests and repeatable developer commands
> so the foundation can be checked without API keys or cloud services. This phase
> prepares the platform; the ticket-handling AI and business workflows come later.”

## Files behind this explanation

- Settings: [`config.py`](../../backend/app/core/config.py)
- Logging: [`logging.py`](../../backend/app/core/logging.py)
- Health routes: [`health.py`](../../backend/app/api/health.py)
- Request tracking: [`request_id.py`](../../backend/app/middleware/request_id.py)
- Application wiring: [`main.py`](../../backend/app/main.py)
- Offline test setup: [`conftest.py`](../../tests/conftest.py)
- Developer commands: [`Makefile`](../../Makefile)
- Configuration template: [`.env.example`](../../.env.example)
- Phase acceptance notes: [`PLAN_PHASE.md`](../../PLAN_PHASE.md)

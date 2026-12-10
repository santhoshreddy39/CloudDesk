# Phase 4 — Project System Design Evolution

## Purpose

This document shows how CloudDesk's design grows during Phase 4: from a
service with health checks but no support-record API into a backend that can
create tickets and read ticket and customer information. Each checkpoint shows
the system after a Phase 4 subtask.

Phase 4 builds on Phase 2's database and repositories and Phase 3's request
safeguards. It makes support records available to the rest of the application;
it does not yet run the AI resolution workflow.

## Starting point — at the end of Phase 3

At the start of Phase 4, CloudDesk had a FastAPI service, database models and
repositories, and request protections. The HTTP pipeline assigned request IDs,
applied CORS, limited request rates, and recorded non-GET requests. The API
exposed health routes, but it had no ticket or customer routes yet.

```mermaid
flowchart LR
    Client["Browser or API client"] --> RequestID["Request-ID"]
    RequestID --> CORS["CORS"]
    CORS --> Limit["Rate limiter"]
    Limit --> Audit["Audit recorder"]
    Audit --> API["FastAPI application"]
    API --> Health["Health routes"]
    API -. "support APIs not added yet" .-> Support["Ticket and customer routes"]
    Audit --> AuditDB["Audit-log repository"]
    AuditDB --> DB["Configured database"]
    Data["Phase 2 models and repositories"] --> DB
    Auth["Phase 3 JWT and role checks"] -. "ready for protected routes" .-> API
```

**Design at this point:** CloudDesk could start safely and store records, but
there was no HTTP path for support staff to create or browse tickets and
customers.

## Checkpoint 1 — P4-1: Ticket and customer API contract

P4-1 agreed on the public shape of the support API before implementing its
routes:

- It defines what ticket and customer requests contain and what responses
  include.
- It specifies supported channels, statuses, categories, roles, search
  behavior, pagination, and error responses.
- It defines shared Pydantic schemas for backend validation and matching
  TypeScript types for future frontend use.
- It distinguishes routes that are planned from those that have actually been
  implemented.

The contract is like a blueprint for the front desk forms. At this checkpoint,
the ticket and customer API behavior was described, but the routes themselves
were not yet available.

```mermaid
flowchart LR
    Requirements["Phase 4 requirements"] --> Contract["API contract"]
    Contract --> Schemas["Backend request and response schemas"]
    Contract --> Types["Frontend TypeScript types"]
    Client["Future frontend or API client"] -. "planned requests" .-> Contract
    API["Current FastAPI service"] --> Health["Health routes only"]
    API -. "ticket and customer routes pending" .-> Routes["Support API routes"]
```

**Design change:** the server and future callers now had an agreed language for
requests and responses. This reduces the risk of the backend and frontend
expecting different fields or formats.

## Checkpoint 2 — P4-2: Ticket API

P4-2 connected the ticket contract to real HTTP routes and database operations:

- `GET /api/v1/tickets` lists tickets with status, severity, and text filters,
  plus pagination.
- `POST /api/v1/tickets` creates a ticket for an existing customer.
- `GET /api/v1/tickets/{id}` returns ticket details and related customer
  context.
- The service layer coordinates the work; repositories perform the database
  queries.
- Ticket creation saves the ticket and its first customer message in one
  transaction. If either save fails, neither is kept.
- Request validation errors are normalized to the contract's `{ "detail":
  "..." }` shape.

New tickets get a unique reference based on their generated ID rather than
using a shared sequential counter. Their initial status is `new`. Creating one
does not send an email or start an AI workflow.

```mermaid
flowchart LR
    Client["Agent or viewer"] --> Guards["Phase 3 request pipeline<br/>and route role check"]
    Guards --> TicketRoutes["Ticket API routes"]
    TicketRoutes --> TicketService["Ticket service"]
    TicketService --> TicketRepo["Ticket repository"]
    TicketService --> CustomerRepo["Customer repository"]
    TicketService --> RelatedRepos["Message, subscription,<br/>workspace repositories"]
    TicketRepo --> DB["Configured database"]
    CustomerRepo --> DB
    RelatedRepos --> DB
    TicketService --> Response["Validated ticket response"]
    Response --> Client
    TicketService -->|Create in one transaction| TicketAndMessage["Ticket + initial customer message"]
    TicketAndMessage --> DB
    CustomerRoute["Customer API<br/>P4-3 not yet implemented"] -.-> Guards
```

The request pipeline is still the one built in Phase 3. The ticket API adds
route-level checks: reading requires at least a viewer role, while creating
requires an agent or administrator.

**Design change:** the contract became a working ticket-record path from an
authorized request through service logic and repositories to the database.

## Checkpoint 3 — P4-3: Customer API

P4-3 added the matching read paths for customers:

- `GET /api/v1/customers` supports case-insensitive partial search by name,
  email, or company, and returns paginated results.
- `GET /api/v1/customers/{id}` gathers a customer's profile, subscription,
  workspaces, and recent tickets.
- The list response derives each customer's plan from the subscription record.
- Customer details include up to 100 workspaces and 10 tickets, plus the full
  counts, so the response stays bounded without hiding the record totals.
- Both customer routes require at least the viewer role.

The customer service uses the same repositories as ticket operations and shared
response mappers. That keeps common ticket and customer information consistent
between the two APIs.

```mermaid
flowchart LR
    Client["Authorized staff"] --> Guards["Request pipeline<br/>and viewer-or-higher check"]
    Guards --> CustomerRoutes["Customer API routes"]
    CustomerRoutes --> CustomerService["Customer service"]
    CustomerService --> CustomerRepo["Customer repository<br/>search and plan lookup"]
    CustomerService --> SubscriptionRepo["Subscription repository"]
    CustomerService --> WorkspaceRepo["Workspace repository<br/>100-item detail cap"]
    CustomerService --> TicketRepo["Ticket repository<br/>10-item detail cap"]
    CustomerRepo --> DB["Configured database"]
    SubscriptionRepo --> DB
    WorkspaceRepo --> DB
    TicketRepo --> DB
    CustomerService --> Mapper["Shared response mappers"]
    Mapper --> Result["Customer list or detail"]
    Result --> Client
```

**Design change:** support staff can now move from a ticket to the related
customer context, or search for a customer directly, without putting SQL
queries in the HTTP routes.

## Current design — after P4-1, P4-2, and P4-3

The Phase 4 design combines the shared contract, protected API routes, service
coordination, repositories, and existing database records. Ticket creation is
the only write operation added by Phase 4. Ticket and customer reads are
available to all authenticated application roles.

```mermaid
flowchart TB
    subgraph RequestPath["HTTP request path"]
        Client["Browser or API client"] --> RequestID["Request-ID"]
        RequestID --> CORS["CORS"]
        CORS --> Limit["Rate limiter"]
        Limit --> Audit["Audit recorder"]
        Audit --> API["FastAPI application"]
        API --> Contract["Pydantic validation and response shapes"]
        Contract --> RoleCheck["JWT and minimum-role check"]
        RoleCheck --> Routes["Ticket and customer routes"]
    end

    subgraph TicketPath["Ticket operations"]
        Routes --> TicketService["Ticket service"]
        TicketService --> TicketRepo["Ticket repository"]
        TicketService --> MessageRepo["Ticket message repository"]
        TicketService --> CustomerLookup["Customer, subscription,<br/>and workspace repositories"]
    end

    subgraph CustomerPath["Customer operations"]
        Routes --> CustomerService["Customer service"]
        CustomerService --> CustomerRepo["Customer repository<br/>search and plan join"]
        CustomerService --> RelatedRepo["Subscription, workspace,<br/>and ticket repositories"]
        CustomerService --> Mappers["Shared response mappers"]
    end

    TicketRepo --> DB["Configured SQLite or PostgreSQL database"]
    MessageRepo --> DB
    CustomerLookup --> DB
    CustomerRepo --> DB
    RelatedRepo --> DB
    Audit --> AuditRepo["Audit-log repository"]
    AuditRepo --> DB
    TicketService -->|Atomic create| Transaction["Ticket + first customer message"]
    Transaction --> DB
```

The API contract remains the source of truth for request and response shapes.
The middleware remains outside FastAPI; authentication is a route dependency,
not another outer middleware. The API does not call an LLM or initiate customer
communications in this phase.

## What this design deliberately leaves for later

Phase 4 does not yet implement:

- the demo sign-in and token-issuing route from P3-2;
- running the AI workflow, sending a reply, requesting information, or
  escalating a ticket;
- customer-memory notes in the customer response;
- the full frontend console; or
- a live cloud deployment.

The contract describes additional future routes, but those descriptions are not
proof that the routes exist. The ticket list/create/detail and customer
list/detail routes are the support APIs implemented in this phase.

## Validation and delivery status

The focused local test run covering the customer API, ticket API, related
schemas, and audit middleware passed 18 tests. Ruff passed, and Pylance reported
no diagnostics in the changed implementation files. PyJWT emitted warnings
because the existing local test secret is shorter than its recommended HS256
key length.

P4-1 and P4-2 are merged into the development branch. P4-3 is implemented and
validated locally on `feature/api-customers`, but has not yet been merged. No
cloud credentials or live customer records were used.

## One-minute explanation

> “At the beginning of Phase 4, CloudDesk had a database and safety checks, but
> no support API for staff to use those records. I first agreed on the request
> and response formats, then added ticket endpoints and customer lookup
> endpoints. The API checks who is allowed to read or create records, asks
> services to coordinate the work, and keeps database queries in repositories.
> Ticket creation saves both the ticket and its first message together. This
> gives the future AI workflow reliable records to work with, but Phase 4 does
> not yet run that workflow or send replies.”

## Source map

- P4-1: [`API_CONTRACT.md`](../../docs/API_CONTRACT.md),
  [`support.py`](../../backend/app/schemas/support.py),
  [`types.ts`](../../frontend/lib/types.ts)
- P4-2: [`tickets.py`](../../backend/app/api/tickets.py),
  [`ticket_service.py`](../../backend/app/services/ticket_service.py),
  [`test_ticket_api.py`](../../tests/api/test_ticket_api.py)
- P4-3: [`customers.py`](../../backend/app/api/customers.py),
  [`customer_service.py`](../../backend/app/services/customer_service.py),
  [`test_customer_api.py`](../../tests/api/test_customer_api.py)
- Shared response formatting:
  [`response_mappers.py`](../../backend/app/services/response_mappers.py)
- Database access:
  [`tickets.py`](../../backend/app/repositories/tickets.py),
  [`customers.py`](../../backend/app/repositories/customers.py)
- Request pipeline and roles:
  [`main.py`](../../backend/app/main.py),
  [`security.py`](../../backend/app/core/security.py),
  [`audit.py`](../../backend/app/middleware/audit.py)
- Phase tasks: [`TASKS.md`](../../TASKS.md) and
  [`PLAN_PHASE.md`](../../PLAN_PHASE.md)

# Phase 4 Interview Q&A — CloudDesk Support API

This question bank covers Phase 4: the ticket and customer API contract, ticket
creation and lookup, customer search and detail, authorization, database
transactions, and local validation. Answers begin with the practical purpose and
include implementation details for technical follow-ups.

Phase 4 makes support records available through APIs. It does not yet run the
AI investigation workflow, send customer replies, or provide the complete
frontend and sign-in experience.

## A short opening answer

> “In Phase 4, I added a clear API for support staff to create and look up
> tickets and customer records. I defined the request and response contract
> first, then connected ticket and customer routes to service and repository
> layers. Ticket creation saves the ticket and its first customer message in one
> transaction, and the routes enforce viewer or agent permissions. The APIs are
> tested offline; AI resolution, customer communication, and the demo sign-in
> route are still future work.”

## Product and scope

### 1. What is CloudDesk?

CloudDesk is a planned support-resolution platform for agents at a fictional
SaaS company. It is designed to help staff investigate customer issues and
propose resolutions. Phase 4 supplies the ticket and customer record APIs that
later workflow features can use.

### 2. What problem did Phase 4 solve?

Before Phase 4, CloudDesk had database models and repositories, but support
staff did not have ticket or customer HTTP routes. This phase connects requests
from an API client to those stored records through a documented and protected
interface.

### 3. What did each Phase 4 subtask do?

- **P4-1:** defined the API contract, backend schemas, and matching frontend
  types.
- **P4-2:** implemented ticket list, create, and detail routes.
- **P4-3:** implemented customer list and detail routes.

### 4. Which Phase 4 routes are actually implemented?

The implemented routes are:

- `GET /api/v1/tickets`
- `POST /api/v1/tickets`
- `GET /api/v1/tickets/{id}`
- `GET /api/v1/customers`
- `GET /api/v1/customers/{id}`

The API contract describes additional future routes, but documentation alone
does not mean those routes have been built.

### 5. Who uses these APIs?

They are intended for support staff using the CloudDesk platform or an
authorized API client. CloudDesk is not a customer-facing chat widget, and
Phase 4 does not provide direct customer messaging.

### 6. Can customers create their own support profiles through this API?

No. Phase 4 lets an agent create a ticket for an existing customer. Customer
creation and customer updates are outside the current API scope.

### 7. What does Phase 4 deliberately leave out?

It does not run the AI workflow, send replies, request more information,
escalate a case, expose customer-memory notes, or provide the full frontend
console. The demo sign-in and token-issuing route from P3-2 also remains pending.

## Architecture and API contract

### 8. Can you explain the Phase 4 architecture simply?

The API route is the front desk: it receives and validates a request. A service
coordinates the work, repositories retrieve or save records, and the database
stores them. The service then returns information in the agreed response shape.

### 9. What is an API contract?

It is the written agreement about what a request may contain and what response
the caller will receive. In this project, the contract is
[`API_CONTRACT.md`](../../docs/API_CONTRACT.md). Backend schemas validate data,
and frontend TypeScript types mirror the response shapes.

### 10. Why define the contract before implementing the routes?

It gives the backend and its future callers a shared target. That helps prevent
the frontend from expecting fields or formats that the backend does not return,
and makes it clear which planned operations still need implementation.

### 11. What is the difference between a route, a service, and a repository?

- A **route** receives HTTP input, applies access requirements, and returns an
  HTTP response.
- A **service** coordinates business operations, such as saving a ticket and
  its initial message together.
- A **repository** performs database operations for a particular record type.

This separation keeps HTTP handling, business coordination, and SQL access from
being mixed together.

### 12. Does a route write SQL directly?

No. Routes call `TicketService` or `CustomerService`; the services call
repositories. Repositories use the SQLAlchemy session to read or write records.

### 13. What is the normal request path?

The request passes through `RequestIdMiddleware`, CORS, the rate limiter, the
audit middleware, and then FastAPI. Inside FastAPI, the appropriate ticket or
customer route validates its inputs and checks the required role before calling
its service.

### 14. What does the API return for a paginated list?

Both ticket and customer lists return the page's `items`, the full matching
`total`, the current `page`, and `page_size`. The defaults are page 1 and 20
items; page size cannot exceed 100.

### 15. Why include a total count when the response is paginated?

The caller can show how many records match the search and whether additional
pages exist, without loading every matching record at once.

### 16. Are all routes named in the contract implemented?

No. The contract is the v1 target and explicitly records implementation status.
Phase 4 implemented the ticket and customer list/detail routes and ticket
creation. Workflow actions such as run, reply, request-info, escalation, and
ticket updates are later work.

### 17. Why use UUIDs in the route paths?

UUIDs provide stable record identifiers that are unlikely to collide and work
with the project's SQLite and PostgreSQL models. Ticket detail uses the ticket
UUID, not its human-readable ticket number.

### 18. How are errors represented?

Errors use a consistent JSON shape such as `{ "detail": "Ticket not found" }`.
Common statuses include `401` for invalid or missing authentication, `403` for
insufficient role, `404` for missing records, and `422` for invalid request
values.

## Ticket API

### 19. What can the ticket API do?

It can list tickets, create a ticket, and return a ticket's detail record.
Listing supports status and severity filters, text search, and pagination.

### 20. What information is required to create a ticket?

The request requires a customer UUID, a nonblank subject of up to 500
characters, and a nonblank message body. It can optionally provide one of the
supported channels: email, chat, web, or API.

### 21. What happens if the channel is omitted?

The API uses `email` as the default channel.

### 22. What values are assigned to a new ticket?

The server creates the ticket UUID and human-readable reference and assigns the
initial state: status `new`, severity `medium`, no category, no escalation
required, and approval status `not_required`. Timestamps are assigned by the
database.

### 23. What is the human-readable ticket reference?

It is `CD-` followed by uppercase hexadecimal characters derived from the
ticket's generated UUID. It is not a sequential counter. The database's unique
constraint enforces uniqueness; the UUID-derived value avoids a
race-prone `max + 1` allocator.

### 24. Why not assign ticket numbers using `max + 1`?

Two requests arriving at nearly the same time could read the same maximum and
both try to use the next number. That creates a race unless a shared,
database-managed sequence is used. The current reference is derived from the
new UUID instead.

### 25. What initial message is created with the ticket?

The API creates a `customer` message using the customer's name as the author,
the submitted body, `internal: false`, and an empty attachment list.

### 26. Why save the ticket and message in one transaction?

They represent one logical operation: a ticket should not exist without its
initial customer message. The service groups both writes into one transaction,
so both are committed or both are rolled back if an error occurs.

### 27. What if the customer ID does not exist?

The API returns `404 Customer not found` and does not create a ticket.

### 28. Does creating a ticket send an email or start AI processing?

No. It only stores the ticket and its initial message. It does not send an
outbound message, notify a real customer, or start the AI workflow.

### 29. How does ticket search work?

The optional search is a case-insensitive partial match against the ticket
number, subject, and body. Exact status and severity filters can be combined
with search.

### 30. How is ticket pagination validated?

Page numbering starts at 1. Page size defaults to 20 and must be between 1 and
100. Invalid page values, page sizes, or enum filters receive a `422` response.

### 31. How are ticket lists ordered?

Tickets are ordered by creation time descending, with ID as a stable
tie-breaker. This puts newer tickets first and gives consistent ordering when
timestamps match.

### 32. What does ticket detail include?

It includes ticket fields, customer details, subscription information, recent
messages, workspaces, and earlier tickets for that customer. Workflow state,
events, actions, and escalations are separate future resources.

### 33. Why cap ticket detail collections?

Large message or history collections could make one response unnecessarily
large. Ticket detail returns at most 100 messages and 100 workspaces, plus their
full counts. It includes up to 10 earlier tickets and the count of all earlier
tickets. The current ticket is excluded from that history.

### 34. Are messages returned in chronological order?

Yes. The service selects the most recent 100 messages, then returns that
selected set in chronological order so a conversation reads naturally.

### 35. Is the ticket's category always populated?

No. A newly created ticket has a null category. A later classification workflow
can assign one.

## Customer API

### 36. What can the customer API do?

It can search and list customers, and return the details for one customer.
These routes are read-only; Phase 4 does not create or update customer records.

### 37. Which customer fields can be searched?

The search is a case-insensitive partial match over customer name, email, and
company. The search string is limited to 200 characters.

### 38. How is a customer's plan determined?

The API reads the customer's subscription and derives `plan_name` from its
plan. If there is no subscription, `plan_name` is `null`; the API does not
guess a plan.

### 39. What appears in customer detail?

The response contains the customer profile, subscription if one exists,
workspaces, and recent ticket summaries. It does not include long-term
customer-memory notes.

### 40. How does customer detail limit response size?

It returns up to 100 workspaces and 10 recent tickets, along with full counts.
This keeps the response bounded while preserving the number of matching
records.

### 41. Does the customer list show subscription plans?

Yes. The repository retrieves customer records and subscription plan names
together so the list can populate `plan_name` without issuing a separate
subscription lookup for each customer.

### 42. How are monetary values returned?

Money fields such as customer lifetime value and subscription monthly revenue
are serialized as decimal strings. This avoids representing precise monetary
values as imprecise binary floating-point numbers in JSON.

### 43. What if the customer UUID is valid but no customer matches it?

The detail route returns `404 Customer not found`. A malformed UUID is rejected
as an invalid request with status `422`.

## Security, validation, and request tracking

### 44. Which roles can read tickets and customers?

All three roles—viewer, agent, and admin—can use the read-only ticket and
customer routes because they require at least viewer access.

### 45. Which roles can create tickets?

Ticket creation requires an agent or admin. A viewer can read records but
receives `403` if they try to create a ticket.

### 46. How does a route check the caller's role?

It declares the shared `require_role` dependency with its minimum role. The
dependency verifies the signed token and compares the role before the handler
continues.

### 47. What is the difference between `401` and `403`?

`401` means the request has no acceptable identity token. `403` means the
caller is authenticated but their role is not high enough for that operation.

### 48. Is demo login available?

No. The token-verification and role-checking foundation exists, but P3-2's
demo-login and token-issuing routes remain pending. Test requests create local
signed tokens directly.

### 49. How are invalid request values handled?

Pydantic schemas validate request bodies and query parameters, and UUID path
parameters are parsed before the route handler runs. A FastAPI validation
exception handler returns the contract's normalized string `detail` with
status `422`.

### 50. What is an `X-Request-ID`?

It is a tracking reference for one HTTP request. The request-ID middleware
accepts a safe supplied value or generates one, then includes it in the
response. It is useful for connecting a caller's report to application logs;
it is not an authentication credential.

### 51. What is recorded in the audit log for ticket creation?

The audit middleware records a summary of a non-GET request that reaches it:
method, path, response status, request ID, and the actor profile when available.
It does not store the ticket body or query string in the audit details.

### 52. Are GET requests audited by this middleware?

No. The current audit middleware skips GET requests. A ticket creation request
uses POST, so it is audited.

### 53. Are rate-limit rejections written to the audit table?

No. Rate limiting is outside the audit middleware. A request rejected by the
rate limiter never reaches the audit layer.

## Database and operations

### 54. Which database does the API use?

The database URL comes from settings. Local development defaults to SQLite.
PostgreSQL can be configured, but its tables are expected to be prepared
through migrations rather than created by the application's SQLite table
creator.

### 55. Does the service layer know whether it is using SQLite or PostgreSQL?

It uses repositories and an async SQLAlchemy session. The database engine
handles the configured connection, allowing the service logic to remain
separate from database-specific connection details.

### 56. Are the customer and ticket APIs connected to a frontend?

The contract has matching frontend TypeScript types, but the full frontend
application and typed API client are later work. The APIs can be exercised
directly by an authorized API client.

### 57. Is there a Docker network for Phase 4?

No. Phase 4 runs as a Python/Uvicorn process. There are no Phase 4 Dockerfiles,
Compose services, or container network. The browser-to-frontend-to-backend
topology is a future deployment target.

### 58. Is PostgreSQL or Redis running in the Phase 4 tests?

No. Tests use temporary SQLite and fake Redis, so they run offline without
Docker, cloud credentials, or live infrastructure.

## Testing and validation

### 59. What does the ticket API test suite cover?

It checks all supported ticket channels and the email default, atomic ticket
and first-message creation, viewer and agent permissions, filtered and
paginated listing, detail context, missing records, validation, and rollback
when the initial-message write fails.

### 60. What does the customer API test suite cover?

It checks search across name, email, and company; pagination; subscription
plan derivation; viewer access; customer detail context; collection limits and
totals; malformed IDs; invalid query values; and missing customers.

### 61. How are the API routes tested without a running web server?

The tests send ASGI requests to an in-process application instance. They use a
temporary SQLite database, override the application session dependency, supply
locally signed test tokens, and close the test rate-limiter client after each
test.

### 62. How was Phase 4 validated locally?

The focused run covering customer API, ticket API, related schemas, and audit
middleware passed 18 tests. Ruff passed, and Pylance reported no diagnostics in
the changed implementation files. PyJWT displayed warnings because the
existing local test secret is shorter than its recommended HS256 key length.

### 63. Does that prove the production deployment is ready?

No. It verifies local behavior using offline substitutes. It does not prove a
live PostgreSQL database, Redis service, Docker network, or cloud deployment is
working.

## Design and reflection questions

### 64. Why keep HTTP handling separate from database access?

It makes each part easier to reason about. Routes focus on HTTP, services
coordinate application behavior, and repositories centralize database queries.
That also lets tests exercise service and repository behavior without embedding
SQL in endpoint handlers.

### 65. Why use shared response mappers?

Ticket summaries and customer profiles appear in more than one response.
Shared mappers keep the same fields and formatting consistent wherever those
records are returned.

### 66. Why use a SQL join for customer plan names?

The plan is stored on the subscription record, not directly on the customer.
Retrieving it alongside the customer avoids doing a separate database query
for every item in a customer list.

### 67. What are the trade-offs of the detail collection caps?

Caps prevent one response from growing without bound and keep common screens
fast. The total fields ensure callers can still see how many records exist and
can request a separate page or future endpoint if they need more.

### 68. What would you improve before production?

I would complete demo or production authentication, test against real
PostgreSQL and Redis, add integration tests for deployment networking, measure
query performance with larger datasets, and decide whether the detail
collection caps should have separate paging endpoints.

### 69. What is the most important transaction decision in this phase?

Treating ticket creation and the first customer message as one unit. If either
write fails, both are rolled back so the application cannot return a
half-created ticket.

### 70. What is the most important limitation to mention honestly?

The ticket and customer APIs are implemented and tested locally, but Phase 4
does not include the AI workflow or customer communication. P4-3 is complete
locally on `feature/api-customers` but has not yet been merged. The demo
sign-in route also remains pending.

### 71. How would you explain Phase 4 to a non-technical interviewer?

Phase 4 gave CloudDesk a front desk for its support records. Authorized agents
can create tickets, and staff can search and open ticket and customer
information. The system checks access, saves related ticket records together,
and returns information in a consistent format. It prepares the records for
later AI support work but does not yet investigate cases or contact customers.

## Quick facts to remember

- **Phase 4 goal:** provide a documented support API for tickets and customers.
- **Subtasks:** P4-1 contract; P4-2 ticket routes; P4-3 customer routes.
- **Implemented ticket routes:** list, create, and detail.
- **Implemented customer routes:** list and detail; no customer writes.
- **Ticket creation:** saves the ticket and first customer message atomically.
- **Ticket channels:** email, chat, web, and API; default is email.
- **Ticket search:** number, subject, and body; status and severity filters.
- **Customer search:** name, email, and company.
- **Pagination:** page 1, 20 per page by default, maximum page size 100.
- **Detail caps:** 100 ticket messages, 100 workspaces, and 10 ticket history
  items; customer detail includes 100 workspaces and 10 tickets.
- **Roles:** reads require viewer or higher; ticket creation requires agent or
  admin.
- **Validation:** invalid inputs return `422`; missing records return `404`.
- **Testing:** 18 focused tests passed with temporary SQLite and fake Redis.
- **Status:** P4-1 and P4-2 are merged; P4-3 is validated locally but not yet
  merged. P3-2 demo login and token issuance remain pending.
- **Not implemented in Phase 4:** AI workflow, replies, escalation routes,
  frontend application, Docker networking, and cloud deployment.

## Related Phase 4 material

- [Phase 4 explanation](../explain_codebase/phase4_explained.md)
- [Phase 4 system design evolution](../design_evolution/Phase4_Project_System_Design_Evolution.md)
- [Phase 4 infrastructure design evolution](../Infra_design_evolution/Phase4_Infra_design_evolution.md)
- [Phase 4 API contract](../../docs/API_CONTRACT.md)
- [Phase 4 implementation plan](../../PLAN_PHASE.md)
- [Phase 4 task tracker](../../TASKS.md)

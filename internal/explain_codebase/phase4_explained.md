# Phase 4 Explained: CloudDesk's Support Records Desk

## What Phase 4 accomplishes

Phase 4 gives CloudDesk a clear way to receive and look up support records. An
agent can create a ticket, and authorized staff can browse tickets and customer
information through the application.

Think of a support center with a front desk and a records office:

- The **API contract** is the shared form that says what information can be
  requested and what answer will come back.
- The **API routes** are the front desk that receives each request.
- The **service layer** is the coordinator that decides which records are needed
  and in what order.
- The **repositories** are the filing clerks that find or save those records.
- The **database** is the records room where the information is kept.

This phase makes the records available to the application. It does not yet make
the AI investigate or resolve tickets.

## A simple picture of the system

```mermaid
flowchart LR
    Staff["Support agent or viewer"] -->|Ticket or customer request| API["CloudDesk API"]
    API --> Access["Check the signed access pass and role"]
    Access --> Route["Choose the ticket or customer route"]
    Route --> Service["Coordinate the requested work"]
    Service --> Repo["Find or save records"]
    Repo --> DB["CloudDesk database"]
    DB --> Repo
    Repo --> Service
    Service --> Shape["Prepare a clear, validated answer"]
    Shape --> API
    API -->|Record details or result| Staff
```

In everyday terms, staff ask the front desk for a record. CloudDesk checks
whether they are allowed to make that request, gathers the right information
from its records room, and returns it in a predictable format.

## How a request moves through Phase 4

1. **A staff member asks for something.** They can request a list of tickets,
   create a ticket, open a ticket's details, browse customers, or open one
   customer's details.
2. **CloudDesk checks the request.** The API checks the signed access pass and
   role established in Phase 3. It also checks that submitted values, such as a
   customer ID or page number, have the expected format.
3. **The route hands off the work.** The route is intentionally small: it
   receives the request, calls the relevant service, and returns the result.
4. **The service coordinates the records.** For example, a customer detail
   request needs the customer, subscription, workspaces, and recent tickets.
5. **Repositories handle database work.** They retrieve or save the records
   without making the API route write database queries itself.
6. **CloudDesk returns a consistent answer.** Responses follow the shapes
   defined in the contract. Lists include their total count and page information,
   and invalid or missing information produces a clear error response.

## What staff can do now

### Tickets

- **Create a ticket** with a customer, subject, message, and channel. Supported
  channels are email, chat, web, and API; email is used when no channel is
  provided.
- **Browse tickets** with optional status, severity, and text filters, and
  request results a page at a time.
- **Open ticket details** to see its customer, subscription, workspaces,
  messages, and earlier tickets for that customer.

When a ticket is created, CloudDesk checks that the customer exists and saves
the ticket and its first customer message together. If either save fails, neither
record is left behind. The new ticket starts in the `new` status. Creating it
does **not** send an email or start an AI workflow.

### Customers

- **Browse customers** by searching their name, email address, or company, and
  request the results a page at a time.
- **Open a customer record** to see their subscription, workspaces, and recent
  tickets.
- See the customer's plan alongside their profile. If there is no subscription,
  the plan is shown as unavailable rather than guessed.

To keep detail responses manageable, CloudDesk returns at most 100 workspaces
and 10 tickets at a time, along with full totals. The records shown are the most
recent ones.

## Access and predictable answers

The read-only ticket and customer routes require a valid access pass belonging
to a viewer, agent, or administrator. Creating a ticket requires an agent or
administrator. A viewer who tries to create one is denied.

CloudDesk also checks request values before handling them. For example, an
invalid page number or malformed record ID receives a validation error, while a
well-formed ID that does not match a record receives a not-found response. Both
use a consistent, simple error message rather than exposing internal details.

Ticket and customer data have typed response shapes that match the documented
contract. The frontend type definitions mirror these shapes so that the
application can be built against the same expectations.

## What Phase 4 does not do

The ticket contract also describes future actions such as running an AI
workflow, sending a reply, requesting more information, and escalating a case.
Those action routes are **not implemented in Phase 4**. At this stage:

- ticket creation does not contact the customer;
- tickets are not automatically investigated or resolved;
- customer-memory notes are not included in customer details; and
- the demo sign-in and token-issuing route from Phase 3 is still pending.

These are intentional boundaries. Phase 4 supplies the reliable records and
read/write entry points that later workflow features can build on.

## The main project pieces

| Project piece | What it does | Plain-language explanation |
|---|---|---|
| [`API_CONTRACT.md`](../../docs/API_CONTRACT.md) | Defines the ticket and customer request and response shapes. | The agreed form that keeps CloudDesk and its users speaking the same language. |
| [`tickets.py`](../../backend/app/api/tickets.py) | Receives ticket list, create, and detail requests. | The ticket counter at the front desk. |
| [`customers.py`](../../backend/app/api/customers.py) | Receives customer list and detail requests. | The customer counter at the front desk. |
| [`ticket_service.py`](../../backend/app/services/ticket_service.py) | Coordinates ticket creation and retrieval of ticket details. | The coordinator for ticket work. |
| [`customer_service.py`](../../backend/app/services/customer_service.py) | Gathers customer details and related subscription, workspace, and ticket records. | The coordinator that assembles a customer's folder. |
| [`response_mappers.py`](../../backend/app/services/response_mappers.py) | Converts database records into the shared response shapes. | The formatter that puts records into the agreed forms. |
| [`tickets.py`](../../backend/app/repositories/tickets.py) and [`customers.py`](../../backend/app/repositories/customers.py) | Perform the database queries used by the services. | The filing clerks that know how to find the right records. |
| [`support.py`](../../backend/app/schemas/support.py) | Validates incoming values and defines response fields. | The checklist that catches incomplete or incorrectly shaped forms. |
| [`entities.py`](../../backend/app/models/entities.py) | Defines the database records and their relationships. | The blueprint for the forms stored in the records room. |
| [`test_ticket_api.py`](../../tests/api/test_ticket_api.py) and [`test_customer_api.py`](../../tests/api/test_customer_api.py) | Exercise the API behavior using local test data. | Practice runs that check the front desk before it serves real users. |

## How Phase 4 is checked

The focused tests use a temporary local database and signed test access passes.
They check ticket creation and its initial message, role permissions, search,
filters, pagination, missing records, validation, and ticket/customer detail
data. They also check that large customer detail collections are capped while
their full counts are still returned.

The latest focused run covering the customer API, ticket API, related schemas,
and audit middleware passed **18 tests**. PyJWT displayed warnings because the
existing local test secret is shorter than its recommended key length; the tests
still passed. No cloud credentials or live customer records were used.

## What is complete and what remains

- **P4-1:** The ticket and customer API contract and shared data shapes are in
  place.
- **P4-2:** Ticket list, create, and detail routes are implemented and merged
  into the development branch.
- **P4-3:** Customer list and detail routes are implemented and validated
  locally on `feature/api-customers`; this work has not yet been merged.
- **P3-2:** Demo sign-in and token issuance remain pending, so a complete
  sign-in experience is not yet available.

Phase 4's ticket and customer records are therefore available through the
implemented APIs, but the wider support workflow is still future work.

## Interview-ready explanation

> “In Phase 4, I gave CloudDesk a dependable front desk for its support records.
> An authorized agent can create a ticket, and authorized staff can search and
> read tickets and customer profiles. Each request is checked, the service layer
> gathers the necessary records through repositories, and the answer follows a
> documented format. Ticket creation saves the ticket and its first customer
> message together, so we never leave a half-created ticket. This phase prepares
> the information that the AI workflow will use later; it does not yet send
> customer replies or run the AI investigation.”

## Files behind this explanation

- API contract: [`API_CONTRACT.md`](../../docs/API_CONTRACT.md)
- Ticket and customer routes: [`tickets.py`](../../backend/app/api/tickets.py) and [`customers.py`](../../backend/app/api/customers.py)
- Services and response formatting: [`ticket_service.py`](../../backend/app/services/ticket_service.py), [`customer_service.py`](../../backend/app/services/customer_service.py), and [`response_mappers.py`](../../backend/app/services/response_mappers.py)
- Database access: [`tickets.py`](../../backend/app/repositories/tickets.py) and [`customers.py`](../../backend/app/repositories/customers.py)
- Request and response shapes: [`support.py`](../../backend/app/schemas/support.py)
- Database records: [`entities.py`](../../backend/app/models/entities.py)
- API tests: [`test_ticket_api.py`](../../tests/api/test_ticket_api.py) and [`test_customer_api.py`](../../tests/api/test_customer_api.py)
- Phase tasks: [`TASKS.md`](../../TASKS.md) and [`PLAN_PHASE.md`](../../PLAN_PHASE.md)

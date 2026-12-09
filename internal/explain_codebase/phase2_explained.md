# Phase 2 Explained: CloudDesk Learns to Remember

## What Phase 2 accomplished

Phase 2 gives CloudDesk a reliable place to store and find information. Phase 1
prepared the service to start and answer requests; Phase 2 adds the filing system
behind it.

Think of a support center with a well-organized records room:

- The **data model** defines what each form should look like.
- The **database** is the records room where forms are kept.
- The **repository layer** is the set of trained clerks who file and retrieve them.
- The **sample data** is a fictional set of records for practicing and demonstrating
  the system.
- The **bootstrap process** sets up that practice room automatically when needed.

This phase does not yet have the AI investigate or resolve tickets. It makes sure
the information those later features will need can be stored consistently.

## A simple picture of the system

```mermaid
flowchart LR
    Files["Fictional sample records<br/>customers, tickets, articles"] --> Bootstrap["Bootstrap service<br/>checks and loads records"]
    App["CloudDesk application"] --> Repos["Repositories<br/>save and find records"]
    Bootstrap --> Repos
    Repos --> DB["Database<br/>SQLite for local demo<br/>PostgreSQL for hosted use"]
    Migrations["Versioned database instructions"] --> DB
```

In everyday terms, the sample records arrive at the filing desk, the bootstrap
service checks whether they are already there, and repositories handle the filing.
The same information blueprint can be used with a small local database or a hosted
PostgreSQL database.

## How the pieces work together

1. **The application starts.** In local SQLite demo mode, it creates the database
   tables if they do not exist. A hosted PostgreSQL database uses the project's
   versioned migration instructions instead.
2. **The bootstrap checks the records.** When `DEMO_MODE=true`, it checks whether
   the complete demo set is already present. If the database is empty, it loads the
   sample records as one transaction. If a previous operation stopped partway or
   the database contains unrelated partial data, it reports a problem rather than
   silently mixing records.
3. **Repositories handle database work.** When application code needs to save or
   find a customer, ticket, or article, it uses the appropriate repository. This
   keeps database operations in one well-defined place instead of scattering them
   throughout the application.
4. **Later phases use these records.** The customer and ticket information will
   support the ticket API and workflow. The knowledge articles will support
   searching for relevant guidance.

The bootstrap is **idempotent**: that means starting the app again does not add a
second copy of the demo records. It is like checking the filing cabinet before
putting a folder in it.

## What information is stored

The database has 16 kinds of records. A nontechnical way to group them is:

- **People and organizations:** support-agent profiles, customers, subscriptions,
  workspaces, and products.
- **Support material:** tickets, ticket messages, help articles, and service
  incidents.
- **Work tracking:** workflow runs and events, proposed actions, approval
  requests, and escalations.
- **History and accountability:** customer memory and audit logs.

For the demo, CloudDesk includes 8 fictional customers, 13 tickets, 13 initial
ticket messages, and 15 knowledge articles, along with related profiles,
subscriptions, workspaces, products, and incidents. The sample customer email
addresses use the reserved `.example.test` domain; these are not real customers.

Each ticket also has a category chosen from a fixed list of ten. A fixed list is
like a set of labeled folders: it prevents similar cases from being filed under
slightly different spellings. Ticket statuses and severity use the same
consistency principle.

## One design that works locally and in the cloud

CloudDesk uses the same data definitions for its local and hosted databases:

- **SQLite** is used for the local demo and offline tests. It is easy to run on a
  developer's computer.
- **PostgreSQL** is intended for a hosted environment. It supports the same
  application data and adds database access controls.

The models use portable data types so the application does not need a separate
set of records for each database. The PostgreSQL schema describes the hosted
tables, and migrations provide numbered, repeatable steps for setting them up.
The first migration creates the schema; the second adds row-level security rules.

In plain language, migrations are like numbered renovation instructions for the
records room. If the room changes later, the team can see which steps were applied
and in what order.

The PostgreSQL access rules are designed so authenticated support roles can read
application records, while database writes go through the trusted backend service.
Agent profiles have an additional rule so a profile can be read by its owner or an
administrator. These policies are part of the hosted database design; they were
not applied to a live cloud database during local development.

## The main pieces, in plain language

| Project piece | What it does | Plain-language explanation |
|---|---|---|
| [`entities.py`](../../backend/app/models/entities.py) | Defines the 16 database record types and their fields. | The standard forms that say what information a customer, ticket, or other record should contain. |
| [`common.py`](../../backend/app/schemas/common.py) | Defines the allowed ticket categories. | The approved labels for sorting support cases. |
| [`database.py`](../../backend/app/core/database.py) | Creates the database connection and local SQLite tables; enables SQLite relationship checks. | Opens the records room and makes sure related records point to real records. |
| [`repositories/`](../../backend/app/repositories/) | Provides focused operations for creating, finding, updating, and listing records. | The filing clerks that keep database work organized and consistent. |
| [`seed_service.py`](../../backend/app/services/seed_service.py) | Reads sample JSON and article files and loads the demo set safely. | The setup coordinator that checks the cabinet and loads the practice folders when appropriate. |
| [`sample_data/`](../../sample_data/) | Holds fictional customers, tickets, related records, and knowledge articles. | Practice material for developing and demonstrating the product without real customer data. |
| [`schema.sql`](../../database/schema.sql) | Defines the PostgreSQL tables and their relationships. | The construction plan for the hosted records room. |
| [`rls_policies.sql`](../../database/rls_policies.sql) | Defines hosted database access rules. | The room's access policy: who may read records and which service is trusted to write them. |
| [`migrations/`](../../database/migrations/) | Applies the schema and security rules in numbered steps. | A change history for creating or updating the hosted database. |
| [`seed.sql`](../../database/seed.sql) | Provides a generated SQL version of the demo records. | A database-ready copy of the same fictional practice data. |
| [`test_seed_service.py`](../../tests/unit/test_seed_service.py) and [`test_demo_bootstrap.py`](../../tests/api/test_demo_bootstrap.py) | Check fixture counts, loading, repeated startup, and incomplete data. | Rehearsal checks that confirm the records room is prepared safely and consistently. |

## Why these choices matter

- **Consistent records:** required fields, relationships, and categories reduce
  mistakes such as a ticket referring to a customer that does not exist.
- **Clear responsibility:** repositories handle database access, while the
  bootstrap service coordinates loading demo data. Other application layers do not
  need to write database queries themselves.
- **Safe repeat starts:** the app can be restarted without multiplying its demo
  customers and tickets.
- **No half-loaded demo:** all demo records are written together. If loading fails,
  the database transaction can roll back instead of leaving a mixture.
- **Portability:** the same application model supports a local demo and a future
  hosted database.
- **Safer hosted access:** PostgreSQL has row-level security policies, and the
  browser is not given the backend's privileged database credentials.

## How Phase 2 is checked

The automated tests use a temporary SQLite database, so they can run without a
cloud account or a real customer database. They check that:

- startup loads the expected customers, tickets, articles, and related records;
- ticket `CD-1002` can be found with its customer;
- starting again does not create duplicates;
- an incomplete database is reported instead of being silently filled in; and
- the generated PostgreSQL seed file stays in sync with the sample records.

The PostgreSQL schema, policies, and seed file were checked locally against the
project's model and tests. They have not been applied to a live PostgreSQL or
Supabase account.

## What Phase 2 does not do

Phase 2 provides persistence and demo records, but it does not yet:

- authenticate support agents or enforce application roles on API routes;
- provide the full ticket or customer API;
- search or index the knowledge articles;
- diagnose tickets or run an AI workflow;
- approve refunds or perform account actions; or
- deploy to a cloud environment.

Those features build on the records and database foundation created here.

## Interview-ready explanation

> “In Phase 2, I built the data foundation for CloudDesk. I defined consistent
> records for customers, subscriptions, workspaces, tickets, messages, knowledge
> articles, and workflow history. I kept database operations in repositories so
> the rest of the application can work with records through a clear, reusable
> interface. For the demo, the application loads fictional sample data into a
> local database only when it is needed, and it checks before loading so restarts
> do not create duplicates. I also prepared a PostgreSQL schema, security rules,
> and numbered migrations for a future hosted environment. The tests verify the
> local behavior; the hosted database has not been deployed.”

## Files behind this explanation

- Data definitions: [`entities.py`](../../backend/app/models/entities.py)
- Category list: [`common.py`](../../backend/app/schemas/common.py)
- Database connection and SQLite setup: [`database.py`](../../backend/app/core/database.py)
- Record access: [`repositories/`](../../backend/app/repositories/)
- Demo-data setup: [`seed_service.py`](../../backend/app/services/seed_service.py)
- Fictional records: [`sample_data/`](../../sample_data/)
- PostgreSQL schema: [`schema.sql`](../../database/schema.sql)
- PostgreSQL access rules: [`rls_policies.sql`](../../database/rls_policies.sql)
- Database migrations: [`migrations/`](../../database/migrations/)
- Demo SQL: [`seed.sql`](../../database/seed.sql)
- Tests: [`test_seed_service.py`](../../tests/unit/test_seed_service.py) and [`test_demo_bootstrap.py`](../../tests/api/test_demo_bootstrap.py)
- Phase acceptance notes: [`PLAN_PHASE.md`](../../PLAN_PHASE.md)

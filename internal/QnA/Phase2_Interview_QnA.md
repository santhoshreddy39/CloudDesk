# Phase 2 Interview Q&A — CloudDesk Persistence and Demo Data

This question bank covers Phase 2: the data model, database setup, repositories,
PostgreSQL security and migrations, sample records, and demo bootstrap. The
answers start in plain language and include technical details where an interviewer
may ask a follow-up.

Phase 2 creates the data foundation for later support features. It does not yet
provide the ticket API, agent authentication, knowledge search, or an AI workflow.

## A short opening answer

> “In Phase 2, I built CloudDesk's data foundation. I defined consistent records
> for customers, tickets, messages, knowledge articles, and workflow history,
> then added repositories so application code can save and find those records in
> one consistent way. I also prepared a local SQLite demo setup, fictional sample
> data, and a PostgreSQL schema with migrations and access policies for future
> hosting. The demo loader avoids duplicates and refuses to mix into a partially
> populated database. The hosted database design has not been applied to a live
> cloud account.”

## Product and scope

### 1. What is CloudDesk?

CloudDesk is a planned support-resolution platform for support agents at a
fictional SaaS company. It is intended to help agents investigate customer
tickets and propose resolutions. Phase 2 builds the records and database layer
that later features will use.

### 2. What problem did Phase 2 solve?

It solved the problem of how CloudDesk should store and retrieve its core
information consistently. Before this phase, the service could start and answer
health checks, but it did not yet have a complete data model, repository layer,
or repeatable demo database.

### 3. Why build persistence before the ticket workflow?

Ticket APIs and workflows need reliable customer, subscription, workspace,
ticket, and knowledge records. Establishing those records and their relationships
first gives later features a stable foundation and makes them easier to test.

### 4. What can someone use at the end of Phase 2?

The local application can create its SQLite tables and, in demo mode, load
fictional records. Developers can also run the demo seed script directly.
Repositories can create and retrieve the records, and PostgreSQL setup scripts
are available for a future hosted environment. The full ticket API and AI
workflow are not part of this phase.

### 5. What does Phase 2 deliberately leave out?

Agent login and role enforcement, ticket and customer endpoints, knowledge
search, AI diagnosis, approval workflows, customer replies, Docker deployment,
and cloud deployment are later work.

### 6. Who uses the product?

The planned product is for support agents, not for customers to chat with
directly. The Phase 2 demo records are fictional and exist to support development
and demonstrations.

## Architecture and data flow

### 7. Can you explain the Phase 2 architecture simply?

The application has a set of standard forms for its data, a database to keep the
records, and repositories that act as the organized access point to that
database. On startup, a demo setup process can fill an empty local database with
fictional sample records.

### 8. What happens when the application starts in demo mode?

The FastAPI lifespan checks the configured database. If it is SQLite, it creates
the tables if needed. When `DEMO_MODE=true`, it checks whether the complete demo
fixture set is present. If the database is empty, the bootstrap loads records
through repositories in one transaction. If the complete set already exists, it
skips the load. If the database has only part of the fixture set, startup reports
an error instead of silently mixing data.

### 9. What happens when a normal HTTP request arrives?

The Phase 2 request route remains the Phase 1 route: request-ID middleware,
then CORS, then FastAPI's route handling. The health routes are still the only
HTTP routes wired into the application. The database is prepared during startup,
but Phase 2 does not yet add ticket or customer HTTP endpoints.

### 10. Does the health route read customer or ticket records?

No. The health endpoints remain separate from the demo database records in this
phase. They report the service's status and configuration; they are not a ticket
API.

### 11. What is a data model?

A data model is a set of agreed forms for the information a system stores. For
example, a ticket form defines fields such as its number, customer, subject,
message, status, category, and severity.

### 12. What is a repository?

A repository is a small, focused interface for database operations. Code can ask
the ticket repository to find a ticket instead of writing database queries
throughout the application. This keeps storage details organized in one layer.

### 13. Why separate models, repositories, and services?

Each layer has a clear job. Models describe the records, repositories perform
database operations, and services coordinate work such as loading demo records.
Keeping those jobs separate reduces duplication and makes each piece easier to
test or change.

### 14. How does sample data get into the database?

At startup or through `scripts/seed.py`, the bootstrap service reads JSON records
and Markdown knowledge articles. It validates their basic structure and routes
the records through repositories. The records are inserted inside a database
transaction.

## Data model

### 15. What did P2-1 add?

P2-1 added the SQLAlchemy models for the application's 16 record types and the
fixed ticket category list. It established the fields, IDs, timestamps, and
relationships that both SQLite and PostgreSQL need to support.

### 16. What are the 16 record types?

They are profiles, customers, subscriptions, workspaces, products, tickets,
ticket messages, support articles, incidents, workflow runs, workflow events,
resolution actions, approval requests, escalations, customer memory, and audit
logs.

### 17. Why define ticket categories centrally?

A central category list prevents cases from being split across slightly
different labels such as “billing,” “Billing,” and “billings.” The ten allowed
categories are `login_issue`, `billing`, `api_failure`,
`workspace_permissions`, `storage_quota`, `integration`, `feature_request`,
`account`, `security`, and `other`.

### 18. What happens if the product needs a new ticket category?

The category must first be added to the canonical list in
`backend/app/schemas/common.py`. Tests and any dependent rules or UI code should
then be updated to recognize it.

### 19. Why use UUIDs?

A UUID is a widely usable identifier that is unlikely to collide with another
record's identifier. The models store UUIDs as 36-character strings so the same
application model can work with SQLite and PostgreSQL.

### 20. Why use portable database types?

The project wants the same application model to work in a local demo and a
hosted database. It therefore uses portable types such as JSON and string IDs
rather than database-specific types such as PostgreSQL-only JSONB or native UUID
columns.

### 21. Are IDs always generated the same way?

No. Regular model-created records receive UUIDs from the model's default. The
sample JSON fixtures use stable UUID values, while knowledge-article IDs are
generated consistently from each article's slug. That makes the demo article
IDs repeatable.

### 22. Why do the models include created and updated timestamps?

They provide a basic record of when an item was created and last changed.
PostgreSQL also has a shared update trigger so the database updates `updated_at`
when a row changes.

### 23. How are records connected?

Foreign keys express relationships. For example, a ticket points to a customer,
and a ticket message points to a ticket. This lets the database reject invalid
references instead of accepting a ticket connected to a nonexistent customer.

### 24. Are the demo ticket values classified by the AI?

No. The sample tickets have fixture category and severity values for the demo.
Later workflow code may update those values when it processes a ticket. Phase 2
does not run that workflow.

## Repositories and database connections

### 25. What did P2-3 add?

P2-3 added the async database engine and session setup, a shared base repository,
and specialized repositories for the different record groups. It gave callers a
consistent way to create, find, list, update, delete, and count records.

### 26. What is the difference between a base repository and a specialized one?

The base repository contains common operations used by many record types. A
specialized repository builds on it and can add queries that only make sense for
its domain, such as finding a ticket by ticket number.

### 27. What is a database session?

A database session is a temporary working conversation with the database. Code
uses it to perform a related set of reads and writes. The session can commit the
work as a unit or roll it back if something fails.

### 28. Do repositories commit their own changes?

No. Repository methods add or update records and flush them so database errors
can be detected, but they do not decide when to commit. The caller owns the
transaction boundary. This lets a service group multiple related records into
one all-or-nothing operation.

### 29. What is the difference between SQLite and PostgreSQL here?

SQLite is the lightweight database used for local development and offline
tests. PostgreSQL is the planned hosted database. The project keeps the models
portable so the application can use the same record definitions with either.

### 30. How does the application choose a database?

It reads `DATABASE_URL` from its settings. The database module creates an async
engine for that URL and provides sessions through a shared session factory.

### 31. What does the SQLite foreign-key setting do?

SQLite does not enforce foreign keys by default in every configuration. The
database module enables that check for each SQLite connection so local tests
catch missing customer or ticket references similarly to PostgreSQL.

### 32. Does application startup create PostgreSQL tables?

No. The application creates tables through `create_tables()` only for SQLite.
PostgreSQL is expected to be prepared through the numbered database migrations.

## PostgreSQL schema, migrations, and security

### 33. What did P2-2 add?

P2-2 added the PostgreSQL schema, row-level security policies, and two numbered
migrations. The first migration creates the schema; the second adds database
access rules.

### 34. What is a migration?

A migration is a numbered instruction for changing a database in a repeatable
order. It makes it easier to understand which schema changes have been applied.
Once a migration has been applied to a shared database, the project rule is to
add a later migration rather than rewrite the old one.

### 35. What is row-level security?

Row-level security, or RLS, lets the database apply access rules to records. In
this design, authenticated support roles can read eligible application records.
Profiles have a more restrictive rule so users can read their own profile and
admins can read profiles.

### 36. What can the browser do directly to the hosted database?

The browser is not given the backend's privileged service-role credential. The
PostgreSQL policies grant authenticated users read access according to the
policies, while privileged database operations are intended to go through the
trusted backend service.

### 37. Is RLS the same as the application's role checks?

No. RLS is a database protection layer. Application role checks are a separate
layer that controls which API actions a viewer, agent, or admin may perform.
Phase 2 prepares the database policies; full API authentication and role
enforcement belong to a later phase.

### 38. Are the PostgreSQL migrations already applied to the cloud?

No. The schema, policies, and migration files exist in the repository and have
been checked locally. They have not been applied to a live PostgreSQL or
Supabase account.

### 39. Why have both SQLAlchemy models and `schema.sql`?

The SQLAlchemy models describe records to the Python application. `schema.sql`
is the PostgreSQL-specific database setup script. Keeping both lets the
application code stay portable while still having explicit DDL for the hosted
database.

### 40. How do you help keep the models and SQL schema consistent?

The project has schema parity tests that compare the model tables and columns
with the PostgreSQL schema. These tests catch drift locally; they do not replace
applying and testing migrations against a real PostgreSQL server.

## Demo records and bootstrap

### 41. What sample data is included?

The demo has 8 fictional customers, 13 tickets, 13 initial customer messages,
15 knowledge articles, 3 profiles, 8 subscriptions, 8 workspaces, 4 products,
and 3 incidents.

### 42. Is the sample data real customer information?

No. It is fictional demonstration data. Sample customer email addresses use the
reserved `.example.test` domain.

### 43. What does “idempotent bootstrap” mean?

It means the setup can be run repeatedly without inserting a second copy of the
same demo records. The service checks the fixture records before deciding to
load them.

### 44. What happens if the database contains some data, but not the full demo
set?

The bootstrap reports a partial-database error instead of mixing the fixtures
into the existing data. The seed operation itself uses one transaction, so a
failure during insertion rolls back the batch rather than leaving half of it
committed.

### 45. What happens if `DEMO_MODE` is false?

Application startup still creates SQLite tables when the configured database is
SQLite, but it does not load the demo records. The standalone seed script
requires demo mode and reports an error if it is disabled.

### 46. What does `make seed` do?

It runs `scripts/seed.py` directly without starting the web server. The script
uses the same settings, SQLite table setup, and bootstrap service used by
application startup.

### 47. Why generate `database/seed.sql`?

It provides a SQL version of the demo records for PostgreSQL setup. The file is
generated from the same fixtures, and a test checks that it remains current.

### 48. Are previous resolutions included in the seeded database?

No. `previous_resolutions.json` is kept as a fixture for later similar-case
features. There is no separate previous-resolutions table in the Phase 2 data
model, so that file is not inserted into the database.

### 49. Does loading the sample data call an AI model or send customer messages?

No. The bootstrap reads local files and writes records to the configured
database. It does not call an AI model, send emails, issue refunds, or contact
real customers.

## Testing and validation

### 50. How did you test the bootstrap?

Tests use a temporary SQLite database. They check the expected fixture counts,
the relationship between ticket `CD-1002` and its customer, repeated startup,
disabled demo mode, partial database handling, and generated SQL freshness.

### 51. How do the tests avoid a cloud account?

The test harness sets offline settings before importing the application and
uses a temporary SQLite database. The database behavior can therefore be tested
without cloud credentials or a live PostgreSQL server.

### 52. How was Phase 2 validated locally?

The full offline test suite reported 44 passing tests. Ruff and `uv lock --check`
also passed. The seed script was run twice against a temporary SQLite database;
the first run loaded the demo set and the second reported that no changes were
needed.

### 53. Was the Makefile target itself tested on this machine?

GNU Make was not installed, so the `make seed` wrapper could not be invoked
locally. Its underlying `scripts/seed.py` command was run twice against a
temporary database to verify the behavior.

### 54. Was the PostgreSQL DDL tested on a live server?

No. The schema and generated seed file were checked locally, including model
parity and seed freshness tests. A live PostgreSQL or Supabase run remains
unvalidated.

## Design and reflection questions

### 55. Why not let every application module write SQL directly?

That would spread database details across the codebase and make changes harder
to maintain. Repositories provide one consistent boundary for database
operations and let services coordinate higher-level work.

### 56. Why use one transaction for demo loading?

The demo records are related. For example, tickets need customers and messages
need tickets. A single transaction ensures they are loaded together or rolled
back together if an error occurs.

### 57. Why reject a partially populated database instead of filling the missing
rows?

The service cannot safely assume that existing records are demo fixtures or that
they match the current fixture version. Refusing to mix data is safer and makes
the problem visible for an operator to resolve.

### 58. What is the main trade-off between SQLite and PostgreSQL?

SQLite is simple and convenient for local demos and tests. PostgreSQL is designed
for hosted use and adds database access controls. Supporting both requires
portable models and separate setup methods: table creation for local SQLite and
migrations for PostgreSQL.

### 59. What would you extend in the next phase?

I would build the ticket and customer API services on top of these repositories,
then add authentication and authorization. Later knowledge and workflow
components can use the same stored records.

### 60. What is the most important limitation to mention honestly?

The PostgreSQL setup is prepared but has not been deployed or run against a live
cloud account. Phase 2 also has no Docker deployment, ticket API, or AI
workflow; it provides the persistence foundation for those later capabilities.

## Quick facts to remember

- **Phase 2 goal:** define and prepare persistent support data.
- **Record types:** 16 SQLAlchemy models and corresponding PostgreSQL tables.
- **Categories:** ten canonical ticket categories.
- **Demo fixtures:** 8 customers, 13 tickets, 13 messages, 15 knowledge articles.
- **Local database:** SQLite; tables are created at startup.
- **Hosted database plan:** PostgreSQL schema, RLS policies, and migrations 0001
  and 0002.
- **Database access:** through the repository layer and async sessions.
- **Bootstrap:** demo-mode only, transactional, repeat-safe, rejects partial data.
- **Testing:** 44 offline tests passed locally; GNU Make and live PostgreSQL were
  unavailable for validation.
- **Not yet implemented:** ticket API, full authentication, AI workflow, Docker
  deployment, and live cloud deployment.

## Related Phase 2 material

- [Phase 2 explanation](../explain_codebase/phase2_explained.md)
- [Phase 2 system design evolution](../design_evolution/Phase2_Project_System_Design_Evolution.md)
- [Phase 2 infrastructure design evolution](../Infra_design_evolution/Phase2_Infra_design_evolution.md)
- [Phase 2 implementation plan](../../PLAN_PHASE.md)

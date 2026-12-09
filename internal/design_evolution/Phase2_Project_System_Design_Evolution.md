# Phase 2 — Project System Design Evolution

## Purpose

This document shows how CloudDesk's design grew during Phase 2, from a service
that had no persistent support records into an application with a portable data
model, database access layer, database security design, and repeatable demo data.
Each checkpoint represents the design after the named subtask.

Phase 2 provides the information foundation for later ticket and AI features. It
does not yet provide the ticket API, agent authentication, or an AI workflow.

## Starting point — before Phase 2

At the end of Phase 1, CloudDesk could start as a FastAPI service, answer health
checks, log requests, and run offline tests. It did not yet have a working,
organized place to keep customer and ticket records.

```mermaid
flowchart LR
    Caller["Browser, monitor, or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS"]
    CORS --> API["FastAPI service"]
    API --> Health["Health routes"]
    API --> Logs["Structured logs"]
    Tests["Offline tests"] --> API
```

**Design at this point:** a service could start and be checked, but it could not
reliably save and retrieve support data between runs.

## Checkpoint 1 — P2-1: SQLAlchemy entities and category enum

P2-1 defined the shape of the information CloudDesk needs to remember:

- Sixteen record types describe profiles, customers, subscriptions, workspaces,
  products, tickets, messages, knowledge articles, incidents, workflow activity,
  approvals, escalations, memory, and audit history.
- Shared fields, such as a record ID and timestamps, are defined consistently.
- Ticket categories use one approved list of ten values instead of allowing
  inconsistent free-form labels.
- IDs and data types are chosen to work with both SQLite and PostgreSQL.

At this checkpoint, these are blueprints. The application has not yet been given
the complete database setup and record-access flow.

```mermaid
flowchart LR
    Models["SQLAlchemy data blueprints<br/>16 record types"] --> Fields["Defined fields and relationships"]
    Categories["Approved ticket category list<br/>10 choices"] --> TicketModel["Ticket blueprint"]
    Fields --> SQLite["SQLite-compatible types"]
    Fields --> Postgres["PostgreSQL-compatible types"]
```

**Design change:** the project moved from an unstructured idea of “store some
data” to named record types with agreed fields and relationships.

## Checkpoint 2 — P2-2: PostgreSQL schema, RLS, and migrations

P2-2 added the hosted database design:

- `schema.sql` translates the data blueprints into PostgreSQL tables, indexes,
  relationships, and update timestamps.
- The row-level security policies define which authenticated roles can read
  records. Profile records have a narrower self-or-admin read rule.
- The privileged service role is intended for backend use, not the browser.
- Numbered migrations apply the schema first and the access rules second.

These are instructions for a hosted PostgreSQL database. The migration files
make the intended setup order visible and repeatable. They were checked locally
but were not applied to a live PostgreSQL or Supabase account.

```mermaid
flowchart LR
    Models["SQLAlchemy data blueprints"] --> Schema["PostgreSQL schema"]
    Schema --> M1["Migration 0001<br/>create tables"]
    Policies["Row-level security policies"] --> M2["Migration 0002<br/>apply access rules"]
    M1 --> HostedDB["PostgreSQL database"]
    M2 --> HostedDB
    AuthRoles["Authenticated support roles"] --> ReadPolicy["Read policy"]
    ReadPolicy --> HostedDB
    Backend["Trusted backend service"] --> WriteAccess["Privileged service access"]
    WriteAccess --> HostedDB
```

**Design change:** the data blueprint now had a hosted form, an access-control
plan, and a safe order for applying database changes.

## Checkpoint 3 — P2-3: Repository layer

P2-3 connected the data blueprints to actual database operations:

- A shared database module creates async database connections and sessions.
- SQLite connections enforce foreign-key relationships, so a ticket cannot
  silently point to a missing customer.
- A base repository provides common operations such as create, find, list,
  update, delete, and count.
- Specialized repositories organize access to customers, tickets, workflows,
  profiles, products, articles, and the other record types.
- Repositories flush changes but leave the transaction boundary to the caller.

This is similar to having trained filing clerks: application code asks a
repository for a record rather than writing database instructions in many places.
The same repository pattern can use the configured SQLite or PostgreSQL
connection.

```mermaid
flowchart LR
    Caller["Application code or tests"] --> DomainRepo["Focused repository"]
    DomainRepo --> BaseRepo["Shared repository operations"]
    BaseRepo --> Session["Database session"]
    Session --> SQLite["SQLite"]
    Session --> Postgres["PostgreSQL"]
    Models["Data blueprints"] --> DomainRepo
```

**Design change:** record storage became a reusable application capability,
separated from the details of individual tables and database connections.

## Checkpoint 4 — P2-4: Sample data and demo bootstrap

P2-4 made the database useful for demonstrations and later development:

- Fictional JSON files provide profiles, customers, subscriptions, workspaces,
  products, incidents, tickets, and initial ticket messages.
- Fifteen Markdown knowledge articles contain YAML metadata and article text.
- On startup, SQLite tables are created when needed. When `DEMO_MODE=true`, the
  bootstrap service checks for the complete fixture set and loads it if the
  database is empty.
- All fixture records are inserted in one transaction. Repeated startup skips
  a complete set; a partially populated database is reported rather than mixed
  with a second set of demo data.
- `make seed` runs the same bootstrap without starting the web server.
- A generator creates `database/seed.sql` from the demo records for PostgreSQL
  setup.
- `previous_resolutions.json` remains a fixture for later similar-case features;
  it is not inserted into a database table in this phase.

The demo contains 8 customers, 13 tickets, 13 initial messages, and 15 knowledge
articles, plus the related profiles, subscriptions, workspaces, products, and
incidents. The data is fictional.

```mermaid
flowchart LR
    Startup["Application startup"] --> Mode{"DEMO_MODE enabled?"}
    Mode -->|No| Ready["Continue without demo loading"]
    Mode -->|Yes| Bootstrap["Demo bootstrap service"]
    Json["JSON files used for seeding<br/>not previous_resolutions.json"] --> Bootstrap
    Articles["Knowledge article files"] --> Bootstrap
    Bootstrap --> Check{"Complete fixture set already present?"}
    Check -->|Yes| Skip["Skip: no duplicates"]
    Check -->|No, database empty| Repos["Repositories"]
    Check -->|No, partial data| Error["Report partial database"]
    Repos --> Store["Configured database"]
    Json --> Generator["Seed SQL generator"]
    Articles --> Generator
    Generator --> PostgresSQL["database/seed.sql"]
```

**Design change:** CloudDesk could now prepare its own local demo database from
version-controlled fictional records, without loading duplicate or partial demo
sets on repeated starts.

## End-of-Phase-2 design

At the end of Phase 2, the design has three connected parts:

1. **Data definition:** models define the records and allowed ticket categories.
2. **Data access:** repositories provide a consistent way for application code
   and tests to read and write records.
3. **Database setup:** SQLite can be prepared locally at startup; PostgreSQL has
   a schema, security rules, and migrations. Demo fixtures can be loaded
   repeatably when demo mode is enabled.

The web service still exposes health routes rather than a full ticket API.
Repositories and stored records are the foundation for the support APIs,
knowledge retrieval, and workflow that come later.

```mermaid
flowchart TB
    subgraph Runtime["CloudDesk service at the end of Phase 2"]
        Caller["Browser, monitor, or API client"] --> RequestID["Request-ID middleware"]
        RequestID --> CORS["CORS"]
        CORS --> API["FastAPI service"]
        API --> Health["Health routes"]
        API --> Logs["Structured logs"]
        API --> Lifespan["Application startup"]
        Lifespan --> SQLiteSetup["Create tables when using SQLite"]
        Lifespan --> DemoCheck["Bootstrap when DEMO_MODE=true"]
        SampleData["Seed JSON and Markdown<br/>not previous resolutions"] --> DemoCheck
        DemoCheck --> Repositories["Repositories"]
        SQLiteSetup --> Repositories
        Repositories --> DB["Configured SQLite or PostgreSQL"]
        API -. "future ticket and customer services" .-> Repositories
        RequestID -. "request context" .-> Logs
    end

    subgraph HostedSetup["Hosted PostgreSQL setup"]
        Models["Data blueprints"] --> Migration1["Migration 0001: schema"]
        Migration1 --> Migration2["Migration 0002: access policies"]
        Migration2 --> DB
        Backend["Trusted backend service"] --> DB
    end
```

## What this design deliberately leaves for later

Phase 2 stores and organizes data, but it does not yet include:

- login and role enforcement on API requests;
- ticket and customer endpoints;
- knowledge article search or indexing;
- AI investigation, diagnosis, or resolution;
- refund approval or other workflow actions; or
- a deployment to PostgreSQL or another cloud provider.

The PostgreSQL scripts describe the hosted design, but they have only been
validated locally; they have not been applied to a real account.

## One-minute explanation

> “Phase 1 gave CloudDesk a working service, but it did not yet have a reliable
> way to remember customer and ticket information. In Phase 2, I defined the
> records the system needs, created a consistent layer for saving and finding
> them, and prepared both a local database setup and a hosted PostgreSQL design.
> I also added fictional demo customers, tickets, messages, and knowledge
> articles. The app checks before loading that data, so restarting it does not
> create duplicates. This phase gives future ticket APIs and AI workflows a
> dependable data foundation; it does not claim that the hosted database has
> already been deployed.”

## Source map

- P2-1: [`entities.py`](../../backend/app/models/entities.py),
  [`common.py`](../../backend/app/schemas/common.py)
- P2-2: [`schema.sql`](../../database/schema.sql),
  [`rls_policies.sql`](../../database/rls_policies.sql),
  [`migrations/`](../../database/migrations/)
- P2-3: [`database.py`](../../backend/app/core/database.py),
  [`repositories/`](../../backend/app/repositories/)
- P2-4: [`seed_service.py`](../../backend/app/services/seed_service.py),
  [`sample_data/`](../../sample_data/),
  [`seed.py`](../../scripts/seed.py),
  [`generate_seed_sql.py`](../../scripts/generate_seed_sql.py),
  [`seed.sql`](../../database/seed.sql)
- Phase acceptance notes: [`PLAN_PHASE.md`](../../PLAN_PHASE.md)

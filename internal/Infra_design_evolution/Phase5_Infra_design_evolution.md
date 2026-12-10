# Phase 5 — Infrastructure Design Evolution

## Scope and implementation status

This document follows Phase 5's knowledge-component wiring from the end of
Phase 4 through P5-1, P5-2, P5-3, and P5-4.

**Phase 5 does not add Dockerfiles, Docker Compose, or a Docker network.** The
implemented backend runs as a Python/Uvicorn process. The diagrams below show
the application components and their request/data routes, not containers.
There is no Compose service DNS name, container port mapping, or private Docker
bridge network implemented or validated in this phase.

P5-1 prepares knowledge articles and passages. P5-2 adds vector-store
implementations. P5-3 adds hybrid retrieval and caching. P5-4 wires the
ingestion command, knowledge API, and application lifecycle. P5-4 is validated
locally on `feature/rag-ingest-api` and has not yet been merged.

## Starting point — end of Phase 4

At the start of Phase 5, the FastAPI process already had its request pipeline
and ticket/customer routes. The database could hold `support_articles` rows,
and demo data came from Markdown articles, but there was no knowledge API or
search index.

```mermaid
flowchart LR
    Caller["Browser or API client"] --> RequestID["Request-ID middleware"]
    RequestID --> CORS["CORS middleware"]
    CORS --> Limit["Rate-limit middleware"]
    Limit --> Audit["Audit middleware"]
    Audit --> API["FastAPI process"]
    API --> TicketRoutes["Ticket routes"]
    API --> CustomerRoutes["Customer routes"]
    TicketRoutes --> DB["Configured SQLite or PostgreSQL"]
    CustomerRoutes --> DB
    Files["Markdown support articles"] --> Seed["Demo data loader"]
    Seed --> Articles["support_articles records"]
    Articles --> DB
    API -. "knowledge routes not connected" .-> Knowledge["Article search"]
```

The HTTP middleware order stays
**Request-ID → CORS → rate limit → audit → FastAPI**. The first three phases
created infrastructure used by every later route; Phase 5 adds knowledge
components inside the existing FastAPI process rather than creating another
web server.

## P5-1 — Article loading and chunking

P5-1 added a repeatable content-preparation path:

- Markdown files are read and their YAML details and article bodies are
  validated.
- A stable identifier and source path are attached to each article.
- Text is separated by headings and divided into passages of about 900
  characters with 150 characters of overlap.
- Demo seeding uses the same article loader to populate the database.

This is local file processing. It does not open a new network connection or
make the prepared passages searchable yet.

```mermaid
flowchart TB
    Files["sample_data/knowledge_base/*.md"] --> Loader["Load and validate article files"]
    Loader --> Records["Article metadata and content"]
    Records --> Seed["Demo seed process"]
    Seed --> DB["support_articles table"]
    Records --> Headings["Separate text at headings"]
    Headings --> Chunks["Build labeled passages"]
    Chunks --> Ready["Prepared in-process data<br/>not indexed yet"]
```

**Wiring change:** the same article source could now feed both the article
database and a consistent passage format for later search components.

## P5-2 — Vector-store options

P5-2 added a common interface between the application and its vector storage:

- The **in-memory store** keeps passages in the backend process. It suits
  offline development and tests and requires no separate service.
- The **Qdrant adapter** connects through the configured Qdrant URL when that
  store is selected.
- Fake embeddings turn passage text and questions into repeatable vectors for
  local use.

The application code calls the vector-store interface rather than directly
depending on one storage implementation.

```mermaid
flowchart LR
    Chunks["Prepared passages"] --> Embeddings["Fake embeddings"]
    Embeddings --> Factory["Configured vector-store factory"]
    Factory -->|VECTOR_STORE=memory| Memory["In-memory store<br/>inside backend process"]
    Factory -->|VECTOR_STORE=qdrant| QdrantClient["Qdrant client"]
    QdrantClient -. "configured URL; not used in local validation" .-> Qdrant["Qdrant service"]

    Question["Search question"] --> QueryVector["Create query vector"]
    QueryVector --> StoreInterface["Vector-store search interface"]
    StoreInterface -->|memory selected| Memory
    StoreInterface -->|Qdrant selected| QdrantClient
    Memory --> Hits["Ranked passage matches"]
    Qdrant --> Hits
```

**Wiring change:** the knowledge code gained a choice between a local
in-process store and a separately hosted vector service. The current embedding
provider is the offline fake; no live Qdrant service was used in validation.

## P5-3 — Hybrid retrieval and retrieval cache

P5-3 added the retrieval coordinator. It keeps a BM25 word index in the
backend process and uses the configured vector store for similarity matches.
Depending on the requested mode, it can use either path or combine both
rankings. A Redis client caches recent results for five minutes.

The rate-limit middleware and the retriever each create their own Redis client
from the shared settings. They use Redis for different purposes: request counts
versus retrieval results. If the Redis URL is empty or fake Redis is selected,
the client is an in-process fake rather than a Docker service.

```mermaid
flowchart TB
    Question["Search question"] --> Retriever["HybridRetriever<br/>inside backend"]
    Chunks["Prepared passages"] --> BM25["BM25 word index<br/>inside backend"]
    Chunks --> VectorStore["Configured vector store"]
    Retriever --> BM25
    Retriever --> VectorStore
    Retriever <--> Cache["Redis or fakeredis<br/>retrieval cache, 300 seconds"]
    BM25 --> Combine["Combine rankings<br/>hybrid mode uses RRF"]
    VectorStore --> Combine
    Combine --> Format["Prefer useful category/title matches<br/>keep one passage per article"]
    Format --> Evidence["Passages with citations"]
```

**Wiring change:** search became a reusable in-process service with two
retrieval sources and a cache. At this checkpoint it was not yet connected to a
knowledge HTTP route or an ingestion command.

## P5-4 — Knowledge API, ingestion command, and runtime lifecycle

P5-4 connected the RAG components to the existing backend and its operations:

- The knowledge router is mounted under `/api/v1/knowledge`.
- Article listing and detail routes use an async database session and the
  support-article repository.
- Search routes call the active retriever, which uses the BM25 index, vector
  store, and retrieval cache.
- Article reading and search require viewer-level access or higher;
  reindexing requires an administrator.
- The admin reindex route and `make ingest` command call the knowledge service
  to load files, synchronize article rows, recreate the vector index, and
  refresh the active retriever when the API is running.
- Application startup prepares the search runtime. Shutdown closes the
  retriever cache, vector-store client, rate-limit Redis client, and database
  engine.

The HTTP routes pass through the existing middleware chain. In particular,
the POST search and reindex routes also pass through audit middleware, which
records a summary for non-GET requests. The local `scripts/ingest.py` command
does not make an HTTP request or pass through API authentication; it is an
operator-run local process that uses the configured database and vector store.
Because it runs as a separate process, its default in-memory vector store is
discarded when the command exits. If Qdrant is selected, the vectors persist
there, but a running API still needs its own BM25 index and cache refreshed via
the admin route or an application restart.

```mermaid
flowchart TB
    subgraph RequestPath["HTTP request path in one Python process"]
        Caller["Browser or API client"] --> RequestID["Request-ID"]
        RequestID --> CORS["CORS"]
        CORS --> RateLimit["Rate-limit middleware"]
        RateLimit --> Audit["Audit middleware"]
        Audit --> FastAPI["FastAPI"]
        FastAPI --> KnowledgeAPI["Knowledge router"]
        KnowledgeAPI --> Role["JWT and minimum-role check"]
    end

    subgraph KnowledgeRoutes["Knowledge route destinations"]
        Role -->|viewer or higher: list/detail| KnowledgeService["Knowledge service"]
        Role -->|viewer or higher: search| KnowledgeService
        Role -->|admin only: reindex| KnowledgeService
        KnowledgeService --> ArticleRepo["Support-article repository"]
        ArticleRepo --> Session["Async database session"]
        Session --> SQL["SQLite or configured PostgreSQL"]
        KnowledgeService --> Retriever["Active hybrid retriever"]
        Retriever --> BM25["In-process BM25 index"]
        Retriever --> Store["In-memory or Qdrant vector store"]
        Retriever --> RetrievalCache["Retrieval Redis or fakeredis client"]
        RetrievalCache --> Retriever
    end

    subgraph RefreshPath["Reindex path"]
        Admin["Administrator"] -->|POST /reindex| KnowledgeAPI
        Operator["Local operator"] -->|make ingest| CLI["scripts/ingest.py"]
        CLI --> KnowledgeService
        Files["Markdown source articles"] --> Loader["Validate and create passages"]
        Loader --> KnowledgeService
        KnowledgeService -->|replace article records| ArticleRepo
        KnowledgeService -->|recreate and add passages| Store
        KnowledgeService -->|API process only: replace passage set| Retriever
        KnowledgeService -->|API process only: remove stale entries| RetrievalCache
    end

    Settings["DATABASE_URL, VECTOR_STORE,<br/>QDRANT_URL, REDIS_URL"] -. "select connections" .-> Session
    Settings -. "select store and cache clients" .-> Store
    Settings -. "select cache client" .-> RetrievalCache
    Settings -. "select rate-limit client" .-> RateLimit
```

The database and vector store serve different roles. SQL stores article
records that can be listed and opened. The vector store and in-process BM25
index serve passage search. The source Markdown files remain the content
authority used when rebuilding the library.

The local ingest command runs in a separate process. With `VECTOR_STORE=memory`
it creates and fills a temporary vector store that is discarded on exit; the
15-article/45-passage test run validates ingestion, not persistence across
processes. With Qdrant selected, the vectors persist in that service, but a
running API's BM25 index and retrieval cache remain local to that API process
until its admin reindex route is called or the process restarts.

## Current Phase 5 component wiring

At the end of Phase 5, the running design has three key paths:

1. **Incoming HTTP traffic** enters through request ID, CORS, rate limiting,
   audit, then FastAPI.
2. **Article browsing** uses the knowledge API, role check, service,
   repository, async SQLAlchemy session, and configured database.
3. **Knowledge search and reindexing** use the retriever and configured search
   resources. The operator command can run the reindex path directly without
   starting the API.

```mermaid
flowchart LR
    Staff["Support staff"] --> Edge["Request-ID → CORS → rate limit → audit"]
    Edge --> API["FastAPI knowledge API"]
    API --> Roles["Viewer+ read/search<br/>Admin reindex"]
    Roles --> ArticleService["Knowledge service"]
    ArticleService --> SQLRepo["Article repository"]
    SQLRepo --> DB["Configured SQL database"]
    ArticleService --> Retriever["Hybrid retriever"]
    Retriever --> WordIndex["BM25 index in backend memory"]
    Retriever --> Vectors["Memory store or Qdrant"]
    Retriever --> Cache["Redis/fakeredis cache"]
    Retriever --> Results["Cited evidence"]
    Results --> API
    API --> Staff

    Files["Markdown articles"] --> Reindex["Admin API or local make ingest"]
    Reindex --> ArticleService
    ArticleService -->|sync article rows| SQLRepo
    ArticleService -->|rebuild vectors| Vectors
    ArticleService -->|API process only: refresh BM25 and cache| Retriever
```

This diagram describes application routing, not Docker networking. In the
default local configuration, SQLite and the in-memory vector store run without
separate network services; Redis becomes fakeredis when its URL is empty. A
configured PostgreSQL, Redis, or Qdrant service is reached using its configured
connection details, but no such live external service was exercised for this
phase.

## Docker networking — future target, not implemented in Phase 5

No `Dockerfile` or Compose file exists in the repository at this phase. There
is therefore no active Docker network, container-to-container route, published
container port, or service DNS name such as `qdrant` to document as implemented.
The project architecture describes containers as a future deployment target;
that target must not be confused with the local Python process wiring above.

```mermaid
flowchart LR
    Browser["Browser"] -. "future published frontend port" .-> Frontend["Future Next.js container"]
    Frontend -. "future private network<br/>backend:8000" .-> Backend["Future FastAPI container"]
    Backend -. "future private network" .-> Redis["Future Redis service"]
    Backend -. "configured external or container endpoint" .-> Qdrant["Qdrant service"]
    Backend -. "configured database connection" .-> Database["SQLite or PostgreSQL"]
    Browser -. "no direct privileged connection" .-> Redis
    Browser -. "no direct service-role database connection" .-> Database
```

Dashed connections above are **planned only**. They are not active routes and
were not validated by starting Docker containers.

## Local test and ingestion wiring

The tests exercise API routes in process. They use temporary SQLite databases,
test-signed access tokens, fake Redis where needed, and the in-memory vector
store. This validates application-level routing without a container stack.

The ingestion command was run against a disposable SQLite database with the
in-memory vector store. It loaded 15 source articles and indexed 45 passages.
No live Qdrant service or cloud account was used.

```mermaid
flowchart LR
    Tests["Pytest API tests"] --> ASGI["In-process ASGI request"]
    ASGI --> App["Middleware and FastAPI routes"]
    App --> Override["Test database-session override"]
    Override --> TempDB["Temporary SQLite"]
    App --> TestToken["Locally signed test token"]
    App --> FakeRedis["Fake Redis clients"]
    App --> MemoryStore["In-memory vector store"]

    Operator["Ingest command validation"] --> CLI["scripts/ingest.py"]
    CLI --> TempDB2["Disposable SQLite"]
    CLI --> MemoryStore2["In-memory vector store"]
    CLI --> Summary["15 articles / 45 indexed passages"]
```

## What this design deliberately leaves for later

Phase 5 does not wire in:

- Dockerfiles, Compose services, container networks, or a reverse proxy;
- a configured trained embedding provider or language-model reranker;
- a live Qdrant deployment;
- the ticket investigation workflow or specialist agents; or
- a customer-facing article search interface.

The knowledge API provides a backend capability for authorized support staff
and later workflow components. It does not itself resolve a ticket or send a
customer reply.

## One-minute explanation

> “In Phase 5, I connected a searchable knowledge library to the existing
> backend. The article files are validated and split into passages; the system
> searches those passages with both word matching and vector matching, then
> returns citations to the original article. Article pages use the SQL
> database, while passage search uses the retriever, vector store, and a short
> Redis cache. The API routes run inside the same FastAPI process and use the
> existing request safeguards. There is also a local command for refreshing the
> article and search indexes. Docker networking is a future target, not
> something implemented or tested in this phase.”

## Source map

- Application and middleware wiring: [`main.py`](../../backend/app/main.py)
- Database sessions: [`database.py`](../../backend/app/core/database.py)
- Redis client selection and rate limiting:
  [`redis.py`](../../backend/app/core/redis.py) and
  [`rate_limit.py`](../../backend/app/middleware/rate_limit.py)
- Knowledge API and service:
  [`knowledge.py`](../../backend/app/api/knowledge.py) and
  [`knowledge_service.py`](../../backend/app/services/knowledge_service.py)
- Article parsing, vector store, and retrieval:
  [`chunking.py`](../../rag/chunking.py),
  [`vector_store.py`](../../rag/vector_store.py),
  [`retriever.py`](../../rag/retriever.py), and
  [`ingest.py`](../../rag/ingest.py)
- Local ingest command: [`ingest.py`](../../scripts/ingest.py)
- API tests and offline environment:
  [`test_knowledge_api.py`](../../tests/api/test_knowledge_api.py) and
  [`conftest.py`](../../tests/conftest.py)
- Project target architecture: [`ARCHITECTURE.md`](../../docs/ARCHITECTURE.md)
- Phase tasks: [`TASKS.md`](../../TASKS.md) and
  [`PLAN_PHASE.md`](../../PLAN_PHASE.md)
- Earlier infrastructure baselines:
  [`Phase3_Infra_design_evolution.md`](./Phase3_Infra_design_evolution.md) and
  [`Phase4_Infra_design_evolution.md`](./Phase4_Infra_design_evolution.md)

# Phase 5 — Project System Design Evolution

## Purpose

This document shows how CloudDesk's knowledge design grows during Phase 5:
from article records that staff could not search, to a working article library
that can retrieve and cite relevant passages. Each checkpoint shows the system
after a Phase 5 subtask.

Phase 5 builds on the database and article records established earlier. It
provides knowledge search for future ticket workflows; it does not yet connect
that search to an AI agent that investigates or resolves a ticket.

## Starting point — before Phase 5

Before Phase 5, CloudDesk already had Markdown knowledge articles and a
`support_articles` database table used by the demo data. The application could
store article details, but staff and later workflow components did not yet have
a searchable passage index or a knowledge search API.

```mermaid
flowchart LR
    Files["Markdown support articles"] --> Seed["Demo data loader"]
    Seed --> Articles["Article records"]
    Articles --> DB["Configured SQLite or PostgreSQL database"]

    Staff["Support staff"] --> API["FastAPI application"]
    API --> TicketRoutes["Ticket routes"]
    API --> CustomerRoutes["Customer routes"]
    TicketRoutes --> DB
    CustomerRoutes --> DB
    API -. "knowledge retrieval not available" .-> Search["Searchable article passages"]
```

**Design at this point:** CloudDesk had article records alongside its other
support data, but it had no way to break articles into useful passages, search
those passages, or return citations.

## Checkpoint 1 — P5-1: Knowledge articles and chunking

P5-1 established a consistent way to read and prepare the article files:

- The loader reads Markdown files and checks their required title, category,
  tags, summary, and body.
- It gives each article a stable identifier based on its slug.
- It keeps each article's source path and metadata.
- It splits the text at headings, then divides longer sections into passages
  of about 900 characters with 150 characters of overlap.
- Each passage retains its article and section details and starts with its
  article title and heading.
- Demo seeding reuses the same article loader rather than maintaining a second
  interpretation of the Markdown files.

The design now has a prepared article and passage format, but it does not yet
have a vector store or a retrieval service.

```mermaid
flowchart TB
    Markdown["Markdown articles<br/>with YAML details"] --> Loader["Validate and load articles"]
    Loader --> ArticleRecords["Stable article records"]
    ArticleRecords --> Seed["Demo database seeding"]
    Seed --> SQL["support_articles table"]

    ArticleRecords --> Headings["Separate sections by heading"]
    Headings --> Chunks["Create labeled passages<br/>900 characters, 150 overlap"]
    Chunks --> Ready["Prepared passages<br/>not searchable yet"]
```

**Design change:** article content became structured and consistently
divided. Later search components can work with passages without needing to
understand or repeatedly parse the original files.

## Checkpoint 2 — P5-2: Vector store and fake embeddings

P5-2 added a common interface for storing and searching article passages:

- The in-memory store supports offline demos and tests.
- A Qdrant adapter provides a persistent vector-store option.
- The factory selects a store from configuration, so the retrieval code can
  use the same operations with either implementation.
- A deterministic fake embedding method turns text into a normalized vector
  using hashed word tokens. It keeps local behavior repeatable and avoids a
  required model API key.

At this checkpoint, a query can be compared with stored passage vectors. The
retriever has not yet combined those results with word-based search or exposed
the capability through a knowledge API.

```mermaid
flowchart LR
    Articles["Validated articles"] --> Chunks["Labeled passages"]
    Chunks --> Embed["Offline fake embeddings"]
    Embed --> Interface["Common vector-store interface"]
    Interface --> Memory["In-memory store<br/>offline"]
    Interface --> Qdrant["Qdrant adapter<br/>configured option"]

    Query["Search question"] --> EmbedQuery["Create query vector"]
    EmbedQuery --> Interface
    Memory --> Matches["Ranked passage matches"]
    Qdrant --> Matches
```

**Design change:** the passage format gained pluggable storage and vector
similarity search. The fake embeddings are a development stand-in, not a
language model that understands meanings or synonyms. A live Qdrant service
was not used for local validation.

## Checkpoint 3 — P5-3: Hybrid retriever

P5-3 gave the knowledge pipeline a retriever that combines two complementary
search methods:

- **Word search** finds passages containing important words from the question.
- **Vector search** compares the question with passage vectors.
- **Combined search** joins the two rankings using reciprocal rank fusion,
  then applies small category and title-match preferences.
- The retriever returns at most one passage from each article and formats the
  results with a title, excerpt, score, and citation.
- Redis caches recent search results for five minutes.

This was a retrieval component, not yet a complete API feature. It could be
used by later agent code, but browsing articles and rebuilding the index were
not yet available as knowledge API operations.

```mermaid
flowchart TB
    Question["Search question"] --> Mode{"Requested search mode"}
    Mode -->|word or combined| BM25["Word-based search<br/>BM25"]
    Mode -->|vector or combined| Vector["Vector similarity search"]
    Passages["Prepared article passages"] --> BM25
    Passages --> Vector
    BM25 --> Merge["Combine and rank candidates<br/>combined mode uses RRF"]
    Vector --> Merge
    Merge --> Preference["Category and title preferences"]
    Preference --> Unique["Keep the best passage<br/>per article"]
    Unique --> Cite["Add article and section citation"]
    Cite --> Result["Evidence results"]
    Result <--> Cache["Redis cache<br/>5-minute lifetime"]
```

**Design change:** there was now one retrieval entry point for word, vector,
and combined search. Search results carried their source details, making them
useful as evidence instead of returning unreferenced text.

## Checkpoint 4 — P5-4: Ingest command and knowledge API

P5-4 connected article preparation and retrieval to the running application:

- `GET /api/v1/knowledge/articles` lists articles and supports text and category
  filters.
- `GET /api/v1/knowledge/articles/{id}` returns an article and its full
  content.
- `POST /api/v1/knowledge/search` returns evidence from the retriever.
- `POST /api/v1/knowledge/reindex` reloads the Markdown source, synchronizes
  article records, recreates the vector index, updates the active retriever,
  and clears stale search-cache entries.
- Article reading and search require a viewer-level role or higher. Reindexing
  requires an administrator.
- `make ingest` runs the reindex operation from the command line.
- The application initializes the search runtime at startup and closes its
  resources at shutdown.

The command and API use the same knowledge service for reindexing. The API
version updates the running retriever as well as the database and vector store;
the command-line version refreshes the database and store without starting an
API process.

```mermaid
flowchart TB
    subgraph Sources["Knowledge sources"]
        Files["Markdown articles"]
        ArticleDB["support_articles table"]
    end

    subgraph Refresh["Rebuild the library"]
        Admin["Administrator"] -->|POST reindex| API["Knowledge API"]
        Operator["Operator"] -->|make ingest| CLI["Ingest command"]
        API --> Service["Knowledge service"]
        CLI --> Service
        Files --> Load["Load, validate, and chunk"]
        Load --> Service
        Service -->|synchronize| ArticleDB
        Service -->|recreate and add passages| Store["Memory or Qdrant vector store"]
        Service -->|replace passage set| Retriever["Active hybrid retriever"]
        Service -->|clear old results| Cache["Redis retrieval cache"]
    end

    subgraph Search["Serve knowledge requests"]
        Staff["Viewer, agent, or admin"] -->|list or open| API
        Staff -->|search| API
        API -->|article details| ArticleDB
        API -->|question| Retriever
        Retriever --> SearchStore["Vector search + word search"]
        SearchStore --> Evidence["Ranked passages with citations"]
        Evidence --> Staff
    end

    Startup["Application startup"] -->|load corpus and prepare| Retriever
    Shutdown["Application shutdown"] -->|close resources| Retriever
```

**Design change:** knowledge retrieval became a protected application
capability with an explicit refresh path. The source files remain the content
authority; the database supports article browsing, and the vector/word indexes
support passage search.

## Current design — after P5-1 through P5-4

The Phase 5 design has two connected paths:

1. **Refresh path:** article files are validated and chunked, article records
   are synchronized, and the search index is rebuilt.
2. **Question path:** the API sends a question to the retriever, which combines
   word and vector search, ranks the matches, and returns cited evidence.

```mermaid
flowchart LR
    subgraph RefreshPath["Refresh: source files to searchable library"]
        Files["Markdown articles"] --> Loader["Validate and chunk"]
        Loader --> ArticleDB["Article records in SQL"]
        Loader --> Store["In-memory or Qdrant vector store"]
        Loader --> Retriever["BM25 word index"]
        Reindex["Admin API or make ingest"] --> Loader
        Reindex --> Store
        Reindex --> CacheClear["Clear cached search results"]
    end

    subgraph RequestPath["Request: staff question to cited answer"]
        Staff["Authorized staff"] --> API["Knowledge API"]
        API -->|browse or open| ArticleDB
        API -->|search| Retriever
        Retriever -->|vector matches| Store
        Retriever -->|word matches| BM25["BM25 index"]
        Store --> Combine["Combine rankings and prefer<br/>category/title matches"]
        BM25 --> Combine
        Cache["Redis cache<br/>5 minutes"] <--> Combine
        Combine --> Evidence["Distinct article passages<br/>with citations"]
        Evidence --> API
        API --> Staff
    end
```

This design keeps source articles, article records, vector storage, word-based
retrieval, and HTTP endpoints in separate components. That separation lets the
storage implementation change without rewriting the API or retrieval rules.

## What this design deliberately leaves for later

Phase 5 does not:

- connect search to the ticket investigation workflow or specialist agents;
- use a trained embedding model or claim that the offline fake embeddings
  understand synonyms;
- include a configured language-model reranker; the retriever only accepts an
  optional injected reranker;
- deploy or validate against a live Qdrant service; or
- make customer-facing policy decisions or send customer replies.

The search API can return cited evidence for later workflow components, but
Phase 5 alone does not turn that evidence into a ticket resolution.

## Validation and delivery status

The full offline test suite passed **99 tests**. Ruff and `uv lock --check`
passed, and Pylance reported no diagnostics in the checked changed Python files.
The ingest script was exercised against a disposable SQLite database with the
in-memory vector store: it loaded 15 articles and indexed 45 passages. No live
Qdrant service or cloud account was used.

P5-1 through P5-3 are merged into `development`. P5-4 is implemented and
validated locally on `feature/rag-ingest-api`, but has not yet been merged.

## One-minute explanation

> “At the beginning of Phase 5, CloudDesk could store support articles but
> could not search their contents. I built a pipeline that checks each article,
> divides it into labeled passages, and prepares those passages for search.
> The retriever looks for both matching words and similar word patterns,
> combines the results, and returns citations so staff can check the original
> article. I then connected it to protected knowledge endpoints and added a
> command for rebuilding the index. The current demo works offline with
> lightweight fake embeddings; it is a foundation for a later AI ticket
> workflow, not an automatic resolver by itself.”

## Source map

- P5-1 article loading and chunking: [`chunking.py`](../../rag/chunking.py)
- P5-2 vector stores and fake embeddings: [`vector_store.py`](../../rag/vector_store.py)
- P5-3 retrieval and citations: [`retriever.py`](../../rag/retriever.py)
- P5-4 ingestion logic and command: [`ingest.py`](../../rag/ingest.py) and
  [`ingest.py`](../../scripts/ingest.py)
- P5-4 API and service: [`knowledge.py`](../../backend/app/api/knowledge.py) and
  [`knowledge_service.py`](../../backend/app/services/knowledge_service.py)
- API contract and TypeScript types:
  [`API_CONTRACT.md`](../../docs/API_CONTRACT.md) and
  [`types.ts`](../../frontend/lib/types.ts)
- Phase tasks: [`TASKS.md`](../../TASKS.md) and
  [`PLAN_PHASE.md`](../../PLAN_PHASE.md)

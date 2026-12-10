# Phase 5 Interview Q&A — CloudDesk Knowledge Pipeline

This question bank covers Phase 5: loading support articles, dividing them
into passages, indexing those passages, combining search methods, returning
citations, and exposing the knowledge API and reindex command. Answers start
with the practical purpose and include implementation details for technical
follow-ups.

Phase 5 makes support guidance searchable. It does not yet connect search to
the ticket-resolution workflow, make decisions about tickets, or send customer
replies.

## A short opening answer

> “In Phase 5, I built a searchable library of CloudDesk's support articles.
> The system validates each article, divides it into labeled passages, and
> indexes those passages so staff can search by words or word patterns. It
> combines the search results and returns citations to the original article and
> section. I added protected knowledge endpoints and a way to rebuild the
> index. The current demo works offline with fake embeddings; it is evidence
> retrieval for a later AI workflow, not an automatic ticket resolver.”

## Product and scope

### 1. What is CloudDesk?

CloudDesk is a planned support-resolution platform for agents at a fictional
SaaS company. Phase 5 gives those agents a way to find relevant guidance in
CloudDesk's support articles.

### 2. What problem did Phase 5 solve?

Before Phase 5, the application could store article records but could not
search the contents as useful passages. Phase 5 prepares article content,
indexes it, retrieves relevant excerpts, and points staff back to the source.

### 3. What did each Phase 5 subtask add?

- **P5-1:** a validated article loader and heading-aware chunking.
- **P5-2:** a common vector-store interface, an in-memory implementation, a
  Qdrant adapter, and deterministic fake embeddings.
- **P5-3:** keyword, vector, and combined retrieval with ranking, citations,
  and a short-lived Redis cache.
- **P5-4:** an ingestion command and protected knowledge API, plus application
  startup and shutdown wiring.

### 4. What can staff do with the Phase 5 API?

They can list and filter knowledge articles, open an article's full content,
and search for cited passages. An administrator can rebuild the article and
search indexes.

### 5. Which routes are implemented?

The knowledge routes are mounted under `/api/v1/knowledge`:

- `GET /articles` lists articles and accepts search and category filters.
- `GET /articles/{id}` returns an article and its full content.
- `POST /search` searches the passage index and returns evidence.
- `POST /reindex` reloads the Markdown sources and rebuilds the index.

The reindex route requires an administrator. The read and search routes require
at least the viewer role.

### 6. Who is the intended user?

Support agents and other authorized staff. Phase 5 does not add a
customer-facing knowledge portal or chat widget.

### 7. Does Phase 5 resolve tickets or reply to customers?

No. It returns support evidence that later workflow components can use. It
does not decide a ticket's resolution, execute actions, or contact a customer.

## Article loading and chunking

### 8. Where does the knowledge content come from?

The source of truth is the Markdown article collection under
[`sample_data/knowledge_base/`](../../sample_data/knowledge_base/). Each file
contains YAML details such as its title, category, tags, and summary, followed
by the article body.

### 9. Why validate the article files?

An article with missing details or empty content can produce poor or unusable
search results. The loader checks the required metadata and content and raises
an error for invalid input instead of silently indexing a broken article.

### 10. What is chunking?

Chunking divides a long article into smaller passages. Search can then return
the relevant section instead of forcing an agent or a later workflow to read
the entire article.

### 11. How are passages created?

The code first separates an article by its Markdown headings. Longer sections
are divided into windows of about 900 characters, with 150 characters of
overlap between neighboring windows. Each passage is prefixed with its article
title and section heading.

### 12. Why keep an overlap between passages?

It reduces the chance that an explanation split at a boundary will lose
important surrounding context. Some text appears in both neighboring
passages so each can still make sense when retrieved on its own.

### 13. Why split at headings before using fixed-size windows?

Headings usually indicate a change of topic or procedure. Splitting at them
first helps passages align with the article's structure; fixed-size windows
then keep long sections manageable.

### 14. Do article and passage IDs change on every ingestion?

No. The loader derives stable IDs from article slugs and passage positions
using UUID version 5. Rebuilding the index for unchanged files therefore
produces repeatable identifiers.

### 15. How many articles and passages are in the demo data?

The current sample set has 15 articles and produces 45 passages. These are the
current fixture counts, not limits on the system.

### 16. Does demo seeding use a separate article parser?

No. Demo seeding reuses the article loader, so the database seed and retrieval
pipeline interpret the same Markdown metadata and content consistently.

## Vector storage and embeddings

### 17. What does an embedding do?

An embedding turns text into a list of numbers. The vector store can compare
the question's numbers with passage numbers and rank passages that have
similar patterns.

### 18. What is the fake embedding implementation?

It tokenizes words, hashes each word into a vector position, assigns a signed
value, and normalizes the vector. The same text produces the same vector, so
local tests and demos are repeatable without a model API key.

### 19. Does the current fake embedding understand meaning or synonyms?

No. It is a lightweight development stand-in that reflects word patterns; it
does not understand language like a trained embedding model. The API's
`semantic` mode is the vector-search path, but its current fake embeddings
should not be presented as true semantic understanding.

### 20. Which vector stores are available?

The code provides an in-memory vector store and a Qdrant adapter. The
in-memory option is useful for offline development and tests. Qdrant is the
configured persistent-store option when a Qdrant URL is supplied.

### 21. Why define a vector-store interface?

It separates the retrieval code from the storage implementation. The
retriever uses a shared set of operations such as adding documents, searching,
counting, and recreating the collection. That keeps it from needing separate
business logic for memory and Qdrant.

### 22. Was Qdrant used in local validation?

No live Qdrant service was used. The Qdrant adapter has mock-based tests; the
API and ingestion validation used the in-memory store. No cloud account was
used.

### 23. Is a real embedding provider already wired in?

No. The current vector-store factory supports the fake embedding provider.
A real provider would need to be implemented and configured, and the index
would need to be rebuilt with that provider before use.

## Retrieval and citations

### 24. What is keyword search?

It searches for important words in the question and article passages. The
implementation uses BM25, a ranking method that gives weight to how useful a
word is in a passage and across the collection.

### 25. What is vector or similarity search?

It compares the question vector with passage vectors and ranks close matches.
With the current fake embeddings, this is a word-pattern comparison, not
human-like understanding of meaning.

### 26. What is hybrid search?

Hybrid search combines the keyword and vector rankings. This gives the system
two ways to find a passage: exact or overlapping words and similar word
patterns.

### 27. How are the two rankings combined?

The implementation uses reciprocal rank fusion (RRF), with `k=60`. In plain
language, a passage gets credit for appearing near the top of either list, and
passages that rank well in both lists are likely to move upward.

### 28. What happens after the initial ranking?

The retriever applies small category and title-match preferences, optionally
accepts an injected reranker, keeps at most one result per article, and formats
the result as evidence. No language-model reranker is configured in the
current application runtime.

### 29. What is included in a citation?

Each evidence result includes an ID, title, source reference, excerpt, score,
article URL, and article ID. A source may look like
`kb://mfa-account-recovery#protect-the-account`, which identifies the article
and section.

### 30. Why return citations instead of only a generated answer?

The system can show where a support recommendation came from. Staff can check
the source article, and later workflow components can use retrieved evidence
to ground a proposed answer. Phase 5 itself does not generate that answer.

### 31. Can search filter by category?

Yes. The search request accepts an optional category, and the retriever passes
that filter to vector search and applies it to its keyword results.

### 32. Is every result a separate article?

The retriever returns at most one passage from each article. If several
passages from the same article match, it keeps the best-ranked one.

### 33. How is retrieval caching handled?

The retriever caches results in Redis for 300 seconds. Cache keys include the
mode, category, result count, and normalized question. Reindexing through the
running API replaces the retriever's passages and clears old `rag:*` cache
entries.

## API, authorization, and operations

### 34. Which data store powers article browsing versus search?

Article listing and full article details come from the SQL `support_articles`
table through a repository. Passage search uses the retriever, BM25 index,
vector store, and retrieval cache. The two stores have different purposes:
record lookup versus passage ranking.

### 35. What happens during application startup?

The application creates tables when SQLite is selected, loads demo records
when demo mode is enabled, and then initializes the knowledge runtime from the
Markdown corpus. If the vector store is empty, it adds the passages. It then
creates the retriever and its BM25 index.

### 36. What happens during shutdown?

The application closes the retriever's Redis client and vector-store client,
closes the rate-limit Redis client, and disposes the database engine.

### 37. How does reindexing work through the API?

An administrator calls `POST /api/v1/knowledge/reindex`. The service reloads
and validates the Markdown files, synchronizes article records by slug,
recreates the configured vector store, adds the new passages, refreshes the
running retriever, and removes stale retrieval-cache entries. The response
reports the number of indexed passages.

### 38. What does `make ingest` do?

It runs [`scripts/ingest.py`](../../scripts/ingest.py) locally. The script
creates SQLite tables when needed, creates the configured vector store, calls
the same knowledge service reindex operation, prints article and passage
counts, and closes its database and vector-store resources.

### 39. Does the ingest command go through the API's role checks?

No. It is a local operator command, not an HTTP request. It uses the
environment's configured database and vector store directly, so access to the
machine and its configuration must be controlled appropriately.

### 40. What is an important difference between the CLI and API reindex paths?

The API reindex path can update the running API process's in-memory BM25 index
and retrieval cache. The CLI runs in a separate process. With the default
in-memory vector store, its vector index disappears when the process exits.
With Qdrant, vectors persist, but a running API still needs its own BM25 index
and cache refreshed through the admin API or by restarting it.

### 41. Does Phase 5 add Docker networking?

No. There are no Dockerfiles or Compose files in the repository at this phase.
The backend runs as a Python/Uvicorn process. The in-memory store and fake
Redis need no separate network service; configured Qdrant, Redis, or
PostgreSQL connections use their configured URLs. Container wiring is a
future deployment task.

### 42. Is the knowledge API frontend complete?

The API contract and TypeScript knowledge types are present, but Phase 5 does
not add a customer-facing search page or complete knowledge UI. The primary
deliverable is a backend capability for authorized staff and future workflow
components.

## Architecture and design decisions

### 43. Why keep source Markdown files if articles are also in SQL?

The Markdown files are the editable content source. SQL records support
listing and opening article details through the API. The index is derived
search data and can be rebuilt from the source files.

### 44. Why not store only vectors?

Vectors are optimized for finding similar passages, not for returning a
complete, browsable article record. SQL provides article metadata and full
content; the vector store and BM25 index provide passage search.

### 45. How does the design support offline development?

The default setup can use SQLite, the in-memory vector store, deterministic
fake embeddings, and fake Redis. This lets tests exercise the pipeline without
cloud credentials or external data services.

### 46. What are the main limitations to be honest about?

- Fake embeddings do not provide true semantic understanding.
- No live Qdrant service or cloud account was used in validation.
- No trained embedding provider or language-model reranker is configured.
- The CLI's in-memory vector index is temporary because it runs in its own
  process.
- The ticket-resolution workflow and a knowledge user interface are later
  work.

### 47. How was Phase 5 validated?

The full offline test suite passed **99 tests**. Tests cover article
preparation, vector-store behavior, retrieval modes and citations, API access
and validation, and admin-only reindexing. Ruff and `uv lock --check` passed.
The ingest script was also run against a disposable SQLite database with the
in-memory store; it loaded 15 articles and indexed 45 passages. PyJWT emitted
the existing warning that the local test key is shorter than its recommended
HS256 length.

P5-1 through P5-3 are merged into `development`. P5-4 is validated locally on
`feature/rag-ingest-api` and is pending merge.

## Additional technical follow-ups

### 48. What are the search request defaults and limits?

The query is required and must contain non-whitespace text. `top_k` defaults to
5 and is limited to 1–20. The mode defaults to `hybrid` and may be `keyword`,
`semantic`, or `hybrid`; the category filter is optional.

### 49. Does Phase 5 provide a sign-in screen or demo login?

No. The knowledge routes enforce the existing JWT role checks, but Phase 5
does not add sign-in or token issuing. A caller must already have a valid
access token with the required application role.

### 50. Is the search score a confidence or probability?

No. It is a ranking score used to order candidate passages. It should not be
presented as the probability that a passage is correct or that a proposed
answer is true.

### 51. Are the SQL update and vector-index rebuild one atomic operation?

No. Article replacement runs in a database transaction, but the vector store
is a separate system and does not participate in that transaction. A failure
between those operations could leave the two stores temporarily out of sync.
The current design does not implement a distributed transaction or recovery
queue; after addressing the underlying failure, an operator can rerun the
reindex operation.

## A one-minute answer

> “Phase 5 turned CloudDesk's support articles into a searchable knowledge
> pipeline. I validate the Markdown files, split them into passages with
> headings and source details, and index them for both word matching and
> vector similarity search. Hybrid search combines those rankings and returns
> citations so a human can verify the source. I exposed article and search
> routes with viewer-level access and restricted reindexing to administrators.
> The feature is tested offline using fake embeddings and an in-memory store;
> live Qdrant, Docker deployment, and the later ticket-resolution workflow are
> not included in this phase.”

## Source map

- P5-1 article loading and chunking: [`chunking.py`](../../rag/chunking.py)
- P5-2 vector stores and fake embeddings:
  [`vector_store.py`](../../rag/vector_store.py)
- P5-3 retrieval and citations: [`retriever.py`](../../rag/retriever.py)
- P5-4 ingestion: [`ingest.py`](../../rag/ingest.py) and
  [`ingest.py`](../../scripts/ingest.py)
- P5-4 knowledge API and service:
  [`knowledge.py`](../../backend/app/api/knowledge.py) and
  [`knowledge_service.py`](../../backend/app/services/knowledge_service.py)
- API contract and frontend types:
  [`API_CONTRACT.md`](../../docs/API_CONTRACT.md) and
  [`types.ts`](../../frontend/lib/types.ts)
- Tests: [`test_knowledge_api.py`](../../tests/api/test_knowledge_api.py),
  [`test_retriever.py`](../../tests/rag/test_retriever.py), and
  [`test_vector_store.py`](../../tests/rag/test_vector_store.py)
- Phase tasks: [`TASKS.md`](../../TASKS.md) and
  [`PLAN_PHASE.md`](../../PLAN_PHASE.md)

# Phase 5 Explained: CloudDesk's Searchable Knowledge Library

## What Phase 5 accomplishes

Phase 5 gives CloudDesk a searchable library of support guidance. Instead of
asking an agent to search through whole documents by hand, the system prepares
the articles, finds the most useful passages for a question, and returns those
passages with a reference to their source.

Think of a well-organized reference room:

- The **articles** are the books on the shelves.
- **Chunking** divides each article into smaller, labeled passages.
- The **search index** is the catalogue that helps find the right passages.
- The **retriever** is the librarian who searches the catalogue in more than one
  way and combines the best matches.
- The **citation** tells the support agent which article and section to check.

This phase makes the guidance findable. It does not itself investigate tickets,
decide a resolution, or send a reply to a customer.

## A simple picture of the system

```mermaid
flowchart LR
    Files["Support articles in Markdown"] --> Read["Check article details and content"]
    Read --> Split["Divide articles into labeled passages"]
    Split --> Index["Build search indexes"]
    Index --> Memory["Offline in-memory search"]
    Index --> Qdrant["Qdrant vector-store option"]

    Staff["Support staff"] --> API["Knowledge API"]
    API --> Search["Search the article passages"]
    Search --> Words["Match important words"]
    Search --> Similarity["Find similar wording"]
    Words --> Combine["Combine and rank matches"]
    Similarity --> Combine
    Combine --> Evidence["Return useful passages and citations"]
    Evidence --> Staff
```

In everyday terms, CloudDesk takes the support articles, checks that each one
has the expected information, and files its smaller passages in a searchable
catalogue. When staff ask a question, CloudDesk looks for both matching words
and similar wording, combines those results, and returns the strongest matches.

## How an article becomes searchable

1. **The source articles are maintained as Markdown files.** Each file includes
   information such as its title, category, tags, and short summary, followed
   by the article text.
2. **CloudDesk checks the article before using it.** It reports problems such
   as missing required article information, invalid article data, or empty
   content instead of silently indexing a broken file.
3. **The article is divided into smaller passages.** CloudDesk first respects
   the article's headings, then divides longer sections into passages of about
   900 characters. Neighboring passages share about 150 characters so that an
   important point is less likely to be split away from its context.
4. **Each passage keeps its source details.** It retains the article's title,
   category, section heading, and stable identifiers. The passage starts with
   the article title and section heading so a short excerpt still has context.
5. **The passages are put into a search index.** In offline development,
   CloudDesk can search in memory without connecting to a separate vector
   database. A Qdrant-backed vector-store option is also implemented.

The current sample library contains 15 articles and produces 45 passages when
ingested. Those counts describe the sample set, not a limit on future articles.

## How a search finds useful guidance

When an authorized staff member asks a question, CloudDesk can search in one of
three modes:

- **Word search:** looks for important words shared by the question and article
  passages.
- **Similarity search:** compares number-based representations of the question
  and passages to find overlapping word patterns.
- **Combined search:** uses both approaches and combines their rankings. This is
  the default because it uses both kinds of match.

CloudDesk then gives preference to relevant categories and article titles,
removes duplicate results from the same article, and returns a short list. Each
result includes the passage, a score, and a citation such as
`kb://mfa-account-recovery#protect-the-account`. The citation lets a human check
the article and section rather than relying on an unsupported answer.

**A note about the current demo:** the number-based representations use a
repeatable, lightweight fake embedding method so tests and demos work offline.
It is a development stand-in that reflects word patterns; it does not
understand meaning or synonyms like a trained language model. Qdrant support is
implemented, but no live Qdrant service was used for local validation.

## How staff use the knowledge API

The API makes the library available to the rest of the application:

- **Browse articles** by searching their title, summary, or content and
  optionally filtering by category.
- **Open one article** to see its full content.
- **Search for guidance** and receive relevant passages with citations.
- **Rebuild the library index** after article files have changed.

Reading and searching require a valid viewer-level access pass; agents and
administrators also qualify. Rebuilding the index requires an administrator.
That operation reloads the Markdown files, synchronizes the article records,
recreates the configured vector index, and clears cached search results.

The command `make ingest` runs the same reindexing work from the project
directory. At application startup, CloudDesk prepares the search runtime and
closes its resources during shutdown.

## How Phase 5 fits into the larger product

Phase 5 supplies a dependable way to find support guidance. Later workflow
components can ask this library for evidence while investigating a ticket and
use the citations to ground a proposed answer. The knowledge service itself
does not decide what to do with a ticket or contact a customer.

## The main project pieces

| Project piece | What it does | Plain-language explanation |
|---|---|---|
| [`knowledge_base/`](../../sample_data/knowledge_base/) | Holds the Markdown support articles. | The books in the reference room. |
| [`chunking.py`](../../rag/chunking.py) | Checks article files and divides them into labeled passages. | The person who labels useful sections and puts them into smaller folders. |
| [`vector_store.py`](../../rag/vector_store.py) | Defines the search-store interface, in-memory store, Qdrant store, and offline fake embeddings. | The catalogue and shelves where searchable passages are kept. |
| [`retriever.py`](../../rag/retriever.py) | Searches by words and similarity, combines rankings, and formats citations. | The librarian who finds and cites the most relevant passages. |
| [`ingest.py`](../../rag/ingest.py) | Loads articles, creates passages, and rebuilds the vector index. | The process that refreshes the catalogue from the source books. |
| [`knowledge_service.py`](../../backend/app/services/knowledge_service.py) | Coordinates article records, search, and reindexing. | The coordinator between the API, article files, and search catalogue. |
| [`knowledge.py`](../../backend/app/api/knowledge.py) | Exposes article, search, and reindex operations to authorized callers. | The front desk for the knowledge library. |
| [`catalog.py`](../../backend/app/repositories/catalog.py) | Reads, searches, and synchronizes support-article database records. | The filing clerk for article details. |
| [`ingest.py`](../../scripts/ingest.py) and [`Makefile`](../../Makefile) | Provide the command-line ingestion task. | The refresh button an operator can run from the project. |
| [`test_knowledge_api.py`](../../tests/api/test_knowledge_api.py), [`test_retriever.py`](../../tests/rag/test_retriever.py), and [`test_vector_store.py`](../../tests/rag/test_vector_store.py) | Check API permissions, citations, retrieval, and index behavior. | Rehearsal checks for the librarian and catalogue. |

## How Phase 5 is checked

The tests run offline with local test data. They check article browsing and
search, role permissions, request validation, citations, retrieval modes, cache
expiry, and rebuilding the article and vector indexes. The full local test suite
passed **99 tests**. Ruff and the dependency lockfile check also passed.

The ingestion command was exercised against a disposable SQLite database using
the in-memory search store. It loaded 15 articles and indexed 45 passages. No
live Qdrant service or cloud account was used.

## What is complete and what remains

- **P5-1:** Article loading, validation, stable identifiers, and chunking are
  implemented.
- **P5-2:** The in-memory and Qdrant vector-store options and offline fake
  embeddings are implemented.
- **P5-3:** Word, similarity, and combined retrieval with ranking and citations
  are implemented.
- **P5-4:** The ingestion command and knowledge API are implemented and
  validated locally.

Phase 5 is complete locally on `feature/rag-ingest-api`; P5-4 has not yet been
merged into the development branch. Connecting to a live Qdrant deployment was
not part of local validation.

## Interview-ready explanation

> “In Phase 5, I built a searchable library of CloudDesk's support articles.
> The system checks each article, divides it into labeled passages, and builds
> an index so support staff can find guidance using matching words and word
> patterns. It combines those matches and returns useful excerpts with citations
> back to the original article and section. Staff can browse and search the
> library, while only an administrator can rebuild its index. The feature runs
> offline for testing; its current fake embeddings are a development stand-in,
> and no live Qdrant service was used. This phase provides evidence for later
> ticket workflows, but it does not itself resolve tickets or reply to customers.”

## Files behind this explanation

- Article loading and chunking: [`chunking.py`](../../rag/chunking.py)
- Vector stores and fake embeddings: [`vector_store.py`](../../rag/vector_store.py)
- Retrieval and citations: [`retriever.py`](../../rag/retriever.py)
- Ingestion logic and command: [`ingest.py`](../../rag/ingest.py) and [`ingest.py`](../../scripts/ingest.py)
- Knowledge API and service: [`knowledge.py`](../../backend/app/api/knowledge.py) and [`knowledge_service.py`](../../backend/app/services/knowledge_service.py)
- Contract and frontend data types: [`API_CONTRACT.md`](../../docs/API_CONTRACT.md) and [`types.ts`](../../frontend/lib/types.ts)
- Phase tasks: [`TASKS.md`](../../TASKS.md) and [`PLAN_PHASE.md`](../../PLAN_PHASE.md)

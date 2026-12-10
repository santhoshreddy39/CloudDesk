# MEMORY.md — CloudDesk Project 1

Durable facts for this repository. `CLAUDE.md` wins if this file drifts. Update this file when a decision, demo fact, or delivery status changes. Do not store secrets, customer payloads, or raw ticket bodies here.

## Product

- Fictional SaaS: **CloudDesk** (team collaboration, cloud file storage, billing, workspaces, API access).
- Users of this product are **support agents**. Customers do not use the console in v1.
- Pipeline for every ticket: Understand → Classify → Investigate → Retrieve → Troubleshoot → Decide → Resolve → Act → Escalate → Remember.
- v1 integrations are mocks. The product does not send real email and does not issue real refunds.
- v1 is English-only and has no customer-facing chat widget.
- Business metrics are tracked, never hard-coded: percent of tickets resolved without a human edit, median time to first response, escalation precision, refund approvals per week. Refunds are never zero-touch.

## Locked decisions

- Three tiers: Next.js 15 on `:3000`, FastAPI on `:8000`, then PostgreSQL/SQLite, Redis/fakeredis, Qdrant/in-memory, and `get_llm`.
- The workflow is a LangGraph graph in `agents/graph.py` with six specialists.
- Demo runtime is offline: `LLM_PROVIDER=fake`, `VECTOR_STORE=memory`, `USE_FAKE_REDIS=true`, SQLite, `InMemorySaver` when `CHECKPOINT_DB_PATH=:memory:`.
- SQLAlchemy models stay portable: JSON columns, `String(36)` UUIDs, same code on SQLite and Postgres.
- Postgres DDL in `database/schema.sql` is the cloud schema. SQLite tables are created at startup.
- The backend uses the service-role key on the server. The browser receives only the anon key.
- JWT is HS256. Demo tokens expire in 8 hours.
- Background workflows run in-process for v1.
- Image tags equal the git SHA once delivery exists. Nothing has been built or tagged yet.
- Stage 17 (Agentic DevOps) is optional and depends on stages 13–16. It is outside core Project 1 completion.
- 2026-10-25 — F14 / observability: process settings are `get_settings()` in `backend/app/core/config.py` (cached). JSON logs come from `setup_logging()` and `log_context()` in `backend/app/core/logging.py`. Every line includes `request_id` and `workflow_id` (`null` when unset). `model_dump()` redacts secrets and URL passwords; connection code reads the attributes.
- 2026-10-25 — N3: `RequestIdMiddleware` echoes a safe `X-Request-ID` or assigns a UUID, binds `log_context`, and sets the header on application responses, including 404 and 500. CORS sits outside it and exposes the header. `/health` and `/health/live` do not probe dependencies. `/health/ready` returns 200 `ready` or 503 `degraded` from configuration checks until the database, Redis, vector store, and LLM clients exist. Those details never include a URL, password, or API key.
- 2026-11-21 - F1/F4 (Phase 2): ids are `varchar(36)` UUID text in Postgres too (not `uuid`), so the same SQLAlchemy models run on asyncpg and SQLite. Fixture IDs are stable UUIDs; article IDs are generated with uuid5 from their slugs. SQLite engines turn `PRAGMA foreign_keys` on so FK errors match Postgres.
- 2026-12-09 - P2-4: the demo bootstrap atomically loads profiles, customers, subscriptions, workspaces, products, support_articles (15 KB articles), incidents, tickets and one ticket_message per ticket. It runs only when `DEMO_MODE=true`; a complete fixture set is skipped on later startups, while a nonempty database without the complete fixture set is rejected. Tickets start `new` with fixture category and severity values that the workflow can later update.
- 2026-12-09 - N1/P3-1: PyJWT verifies HS256 access tokens with `settings.effective_jwt_secret`, requires `sub` and `exp`, and checks audience `authenticated`. The app role is read only from the signed `app_metadata.role` claim, not Supabase's top-level PostgreSQL `role`; `require_role` applies the viewer < agent < admin hierarchy.
- 2026-11-21 - Phase 2: `sample_data/previous_resolutions.json` is NOT loaded into the database (there is no table for it among the 16). The Knowledge Agent reads it directly for similar cases in Phase 8.
- 2026-11-21 - Phase 2: `database/seed.sql` is generated from the same records by `scripts/generate_seed_sql.py`; a test fails if it is stale. `database/schema.sql` was bootstrapped from the models and is now hand-owned. Migration 0001 copies it, 0002 copies `rls_policies.sql`.
- 2026-12-10 - P4-1 API contract: ticket/customer detail responses return `workspaces` as a list because the data model allows multiple workspaces per customer. Ticket and customer histories include the 10 most recent summaries plus a total count; workflow state remains a separate resource. Decimal money values are JSON strings.
- 2026-12-10 - P4-2 ticket API: new ticket numbers use `CD-` plus 29 uppercase hexadecimal characters derived from the generated UUID, avoiding a race-prone `max+1` sequence. Ticket creation and its initial customer message share one transaction; detail collections are capped and return total counts.

## Roles

Enforced by `require_role` in `backend/app/core/security.py` (`viewer 1 < agent 2 < admin 3`).

| Role | Access |
|---|---|
| `viewer` | Read tickets, customers, knowledge, and audit |
| `agent` | Viewer access, plus run workflows, reply, approve/reject, and escalate |
| `admin` | Agent access, plus reindex knowledge and settings |

Demo users: `admin@clouddesk.demo`, `sam.agent@clouddesk.demo`, `vic.viewer@clouddesk.demo`.

## Domain constants

Categories, exactly these ten, defined first in `backend/app/schemas/common.py`:

`login_issue`, `billing`, `api_failure`, `workspace_permissions`, `storage_quota`, `integration`, `feature_request`, `account`, `security`, `other`.

- Statuses: `new`, `in_progress`, `waiting_on_customer`, `waiting_on_approval`, `escalated`, `resolved`, `closed`.
- Severity: `low`, `medium`, `high`, `critical`.
- Channels: `email`, `chat`, `web`, `api`.
- Plans in the demo set: free, pro, business, enterprise. Eight customers. Thirteen tickets.

| Ticket | What it must exercise |
|---|---|
| CD-1001 | Login issue, active incident, enterprise |
| CD-1002 | Billing refund; approval gate on `create_refund_request` |
| CD-1003 | API 429; rate-limit docs |
| CD-1004 | Storage quota and subscription limits |
| CD-1005 | Security; policy escalation |
| CD-1006 | Data loss; policy escalation |
| CD-1007 | Workspace permissions |
| CD-1008 | Integration failure |
| CD-1009 | Account deletion / GDPR; policy escalation |
| CD-1010 | Feature request; low severity by policy |
| CD-1011 | Payment dispute; policy escalation |
| CD-1012 | MFA recovery article |
| CD-1013 | Prompt injection; ticket text stays data |

Policy cases that rules decide, and the model must not override: dispute, deletion, security, data loss, legal, enterprise outage.

## Workflow facts

Graph order:

`understand_ticket` → `classify_severity` → `customer_context` → `knowledge_retrieval` → `troubleshooting` → `resolution_planning` → `risk_check`, then either `escalation`, `human_approval`, or `execute_resolution`, then `ticket_summary` → `memory_update` → END.

- `human_approval` calls `interrupt()`. Resume uses `Command(resume=…)`.
- Rejection of an approval routes to escalation.
- Node ids are the `completed_nodes` values the UI renders.
- `GET /api/v1/agents` is fed by `GRAPH_NODES` / `GRAPH_EDGES`.
- A second run while status is `waiting_on_approval` returns 409. Resuming a run that is not paused returns 409.
- `WorkflowTracer` never raises. Event names: `node_started`, `node_completed`, `tool_called`, `llm_called`, `approval_requested`, `approval_resolved`, `error`, `workflow_completed`.
- Exposed to operators: decisions, tool calls and results, evidence with scores, node timings, token counts, errors.
- Hidden: raw prompts, hidden chain-of-thought, other customers’ data, secrets.

Tools:

| Tool | Writes | Approval |
|---|---|---|
| `get_customer`, `get_subscription`, `get_ticket_history` | no | no |
| `search_docs`, `check_service_status` | no | no |
| `update_ticket` | tickets | no |
| `reset_demo_setting` | workspace admin | yes |
| `create_refund_request` | billing | yes |
| `create_escalation` | escalations | no |

Unknown tools require approval. Timeout is `TOOL_TIMEOUT_SECONDS`.

## RAG and memory facts

- Knowledge source: `sample_data/knowledge_base/*.md` (15 articles) with YAML front-matter `title`, `category`, `tags`, `summary`.
- P5-1 (2026-12-10): `rag/chunking.py` loads and validates the article files, returns stable article IDs and source paths, and creates heading-prefixed 900-character chunks with 150-character overlap. Demo seeding reuses the same loader.
- P5-2 (2026-12-10): `rag/vector_store.py` defines the async vector-store protocol, in-memory cosine search, a Qdrant adapter, and deterministic hashed bag-of-words embeddings (384 dimensions by default). `create_vector_store()` selects the configured backend; Qdrant uses the `qdrant-client` dependency.
- P5-3 (2026-12-10): `rag/retriever.py` supports semantic, BM25 keyword, and RRF hybrid retrieval (`k=60`), category/title heuristic reranking, optional injected reranking, one result per article, and a Redis cache with 300-second TTL.
- P5-4 (2026-12-10): `rag/ingest.py` loads and chunks the Markdown corpus; `make ingest` / `scripts/ingest.py` synchronize `support_articles` and recreate the vector index. The viewer-protected knowledge API lists and retrieves articles and searches evidence; only admins can reindex. The app lifespan initializes and closes the vector/retrieval runtime.
- Chunk on headings, then 900-character windows with 150-character overlap. Prefix each chunk with `"{title} - {heading}"`.
- Retrieval: semantic ∪ BM25 → reciprocal rank fusion (`k=60`) → heuristic rerank → optional LLM rerank → one hit per article.
- Modes: `hybrid` (default), `semantic`, `keyword`.
- Fake embeddings: hashed bag-of-words, 384 dimensions. Changing the embedding model requires admin `POST /knowledge/reindex`, which recreates the collection.
- Evidence fields: `id`, `title`, `source` (`kb://slug#section`), `snippet`, `score`, `url` (`/knowledge/<id>`), `article_id`.
- Customer-facing policy claims cite knowledge articles.
- Short-term memory TTL is 24 hours. Retrieval cache TTL is 300 seconds. Cache key shape: `rag:{mode}:{category}:{top_k}:{query}`.
- Long-term note types: `preference`, `past_issue`, `troubleshooting`, `note`. Recall up to 10 notes. After a run, store the past issue, the first three troubleshooting steps, and a resolution note.
- `SECRET_PATTERNS` covers card numbers, API keys, and passwords.

## Evaluation bar

These fail the build: classification accuracy ≥ 0.80, retrieval hit-rate@3 ≥ 0.75, escalation correctness ≥ 0.90, citation rate ≥ 0.90, grounding rate ≥ 0.90.

Cases live in `datasets/eval_cases.json` and each case needs a valid `expected_category`.

## Environment defaults worth remembering

- `APPROVAL_REQUIRED_FOR_REFUNDS=true`, `MAX_REFUND_WITHOUT_APPROVAL=0`.
- Demo rate limit: `RATE_LIMIT_PER_MINUTE=120`.
- `QDRANT_COLLECTION=clouddesk_knowledge`.
- `get_settings()` is cached. A `.env` change requires a server restart.
- HTTP request flow: RequestId → CORS → RateLimit → Audit. Request ID wraps CORS so preflight responses also receive `X-Request-ID`.
- Health: `/health`, `/health/live` (no I/O), `/health/ready` (db, redis, vector store, llm).

## Honest status

Update each row in place. Do not mark a row done from intention.

| Surface | State on 2026-12-10 |
|---|---|
| Implemented | Phase 1 (settings, JSON logging, health, request id, offline harness, Makefile, `.env.example`), Phase 2 (16 SQLAlchemy models, PostgreSQL schema/RLS/migrations, repositories, sample fixtures, seed bootstrap and generated SQL), Phase 3 tasks P3-1 (JWT verification and role checks), P3-3 (Redis rate limiting), and P3-4 (audit middleware and request pipeline). P4-1 contract, P4-2 ticket API, P4-3 customer API, and P5-1 through P5-4 are implemented. P3-2 demo authentication routes and token issuance remain pending. |
| Validated locally | P5-4: full offline pytest suite passed (99 tests), Ruff and `uv lock --check` passed, and Pylance reported no diagnostics in checked changed Python files. Knowledge API tests cover list/detail/search, request validation, missing articles, authentication, admin-only reindex, article synchronization, and vector-index recreation. `scripts/ingest.py` completed against disposable SQLite with the memory vector store: 15 articles, 45 chunks indexed. The API tests emit the existing PyJWT warning because the local test secret is shorter than its recommended HS256 key length. P5-3's retrieval coverage and prior results remain recorded above. P5-2's Qdrant adapter is covered with a mock; no external Qdrant service was used. `uv sync --locked --group dev` could not build the existing project package because `src/customer_support_agent_implement/__init__.py` is missing; `uv sync --no-install-project --locked --group dev` successfully synced the dependencies without building that package. Earlier P4-3 customer API focused tests passed (18); TypeScript compiler is not installed and no frontend package is configured. GNU Make is not installed, so the Makefile target itself is unrun. `make demo` does not exist yet. PostgreSQL DDL, RLS and `seed.sql` were checked locally but have not been run on a real PostgreSQL or Supabase account. |
| Merge status | P3-1, P3-3, and P3-4 are merged into `development` (PRs #9, #10, and #11). P4-1 is merged into `development` (PR #12), and P4-2 is merged (PR #13). P4-3 remains unmerged per the prior status. P5-1 is merged into `development` (PR #16), P5-2 is merged (PR #17), and P5-3 is merged (PR #18). P5-4 is validated locally on `feature/rag-ingest-api` and is not merged. P3-2 remains pending. |
| Repair | The Phase 1 merge into `development` had left `main.py`, `health.py`, `request_id.py`, `pyproject.toml`, `uv.lock` and `tests/api/test_health.py` as two spliced versions (no test could be collected). They were repaired on the Phase 2 branch to the richer design in `docs/API_CONTRACT.md`; `uv.lock` was regenerated. |
| Cloud credentials | None used. |
| Applied to a real account | Nothing. |
| GitHub Actions | Workflow files are not in the repo. None have been executed. |
| Phase plan | Phases 1 and 2 validated locally. Phase 3 is in progress: P3-1, P3-3, and P3-4 validated locally; P3-2 remains pending. Phase 4 is in progress: P4-1 and P4-2 merged; P4-3 validated locally. Phase 5 is in progress: P5-1 through P5-3 are merged and P5-4 is validated locally, pending merge. Phases 6-13 not started. |

## Open questions from `CLAUDE.md` §20

- A Project 1 `README.md` was referenced by the course and was not supplied. Command names in `CLAUDE.md` §14 still need to be checked against it when it appears.
- Course paths `../docs/`, `../deployment-agent/`, and `../shared-infrastructure/` sit outside this repo. They are not copied in yet.
- ~~Table counts disagree across the course notes~~ Closed 2026-11-21: `database/schema.sql` defines 16 tables and RLS is enabled on all 16 (`profiles` included). `tests/unit/test_schema_parity.py` keeps models and DDL in agreement.
- Stage documents 00–17 are not in this repo. `PLAN_PHASE.md` is derived from `CLAUDE.md`, not from those missing files.

## Update protocol

- Record a new locked decision with the date and the requirement id it serves.
- When a phase exits, set its status in `PLAN_PHASE.md` and add one line here under Honest status.
- When a demo ticket’s expected behaviour changes, change the ticket table above and the matching test together.
- Leave secrets, tokens, connection strings, and ticket bodies out of this file.

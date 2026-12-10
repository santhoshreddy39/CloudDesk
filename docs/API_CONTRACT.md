# Project 1 - Backend API Contract (v1)

This document defines the v1 contract and records implementation status. Health,
ticket, customer, and knowledge routes are implemented. The P3-2
demo-login/token-issuing route remains pending.

Base URL: `http://localhost:8000` (frontend env `NEXT_PUBLIC_API_URL`). All
routes below are prefixed with `/api/v1` except the health routes. Protected
routes require `Authorization: Bearer <jwt>` and the role stated by their
section. Every HTTP response carries `X-Request-ID`. A caller-supplied value is
echoed when it is one ASCII value of 1-128 characters from
`A-Za-z0-9._:-`; otherwise the server generates a UUID. CORS exposes
`X-Request-ID`.

Errors use `{ "detail": string }`. Common statuses are `401` for missing or
invalid authentication, `403` for insufficient role, `404` for a missing
resource, `422` for invalid request values, `429` for rate limiting, and `503`
when the rate-limit store is unavailable. Route implementations must preserve
this response envelope when normalizing validation errors.

## Health (no prefix, no auth)
| Method | Path | Response |
|---|---|---|
| GET | `/health` | 200 `{status:"ok", service, version, environment}` |
| GET | `/health/live` | 200 `{status:"alive"}`. No dependency I/O. |
| GET | `/health/ready` | 200 `{status:"ready", checks:{database, redis, vector_store, llm}}` when every check is `ok`. 503 `{status:"degraded", checks:...}` otherwise. Each check is `{status:"ok"|"error", detail?}`. Details never include URLs, passwords, or API keys. |

## Auth
| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/auth/demo-login` | `{email?: string, role?: "admin"|"agent"|"viewer"}` | `{access_token, token_type:"bearer", user: User}` (only when `DEMO_MODE=true`) |
| GET | `/auth/me` | – | `User` |

`User = { id, email, full_name, role, avatar_url? }`

## Dashboard
`GET /dashboard/summary` → `{ open_tickets, resolved_today, pending_approvals, escalations_open, avg_resolution_minutes, by_severity:{low,medium,high,critical}, by_category:{[category]:number}, recent_tickets: TicketSummary[], agent_activity: WorkflowEvent[] }`

## Tickets
| Method | Path | Notes |
|---|---|---|
| GET | `/tickets?status=&severity=&search=&page=1&page_size=20` | `TicketListResponse`; default order is `created_at` descending, then `id` ascending |
| POST | `/tickets` | `TicketCreateRequest` → **201** `Ticket` (also creates the first customer `ticket_messages` row; does **not** start the workflow) |
| GET | `/tickets/{id}` | `TicketDetail`; `{id}` is the ticket UUID, not its human-readable ticket number |
| POST | `/tickets/{id}/run` | starts the LangGraph workflow (background task). **202** `{ workflow_id, status:"running" }`. **409** when the ticket is already `waiting_on_approval` |
| GET | `/tickets/{id}/workflow` | `WorkflowState` (latest run) |
| GET | `/tickets/{id}/events` | `WorkflowEvent[]` (node transitions, tool calls, timings) |
| POST | `/tickets/{id}/reply` | body `{ body: string, internal?: boolean }` → `TicketMessage` (sends the final/edited reply; role `agent`) |
| POST | `/tickets/{id}/request-info` | body `{ questions: string[] }` → `TicketMessage` and ticket status `waiting_on_customer` |
| POST | `/tickets/{id}/escalate` | body `{ reason, priority?: "normal"|"urgent" }` → `Escalation` |
| PATCH | `/tickets/{id}` | body `{ status?, severity?, assigned_to? }` → `Ticket` |

Mutating ticket routes (`POST /tickets`, `/run`, `/reply`, `/request-info`, `/escalate`, and `PATCH`) require role `agent` or `admin`. A `viewer` receives **403**.
The read-only ticket and customer routes require at least role `viewer`.

`GET /tickets` accepts optional exact `status` and `severity` filters and a
case-insensitive partial `search` over ticket number, subject, and body.
`search` is limited to 200 characters. `page` starts at 1; `page_size` defaults
to 20 and is limited to 100. Invalid enum values, page numbers, or page sizes
return **422**. A ticket or referenced customer that does not exist returns
**404**. The create request defaults
`channel` to `email`; `subject` must contain 1-500 non-whitespace characters,
and `body` must contain at least one non-whitespace character. The server
assigns the ticket ID, ticket number, status, severity, and timestamps.

Ticket creation and its initial customer message are one transaction. If the
customer ID is unknown or either write fails, the request must not leave a
ticket without its initial message. Creating a ticket does not run the AI
workflow or send an outbound email or notification.
New tickets start with status `new`, severity `medium`, no category, no
escalation required, and approval status `not_required`. The initial message
uses role `customer`, the customer's name as `author_name`, the submitted body,
`internal: false`, and an empty attachment list.

Types:
```ts
type UUID = string
type ISODateTime = string
type DecimalString = string
type TicketStatus = "new"|"in_progress"|"waiting_on_customer"|"waiting_on_approval"|"escalated"|"resolved"|"closed";
type Severity = "low"|"medium"|"high"|"critical";
type TicketChannel = "email"|"chat"|"web"|"api";
type Category = "login_issue"|"billing"|"api_failure"|"workspace_permissions"|"storage_quota"|"integration"|"feature_request"|"account"|"security"|"other";
type ApprovalStatus = "not_required"|"pending"|"approved"|"rejected";

TicketCreateRequest = { customer_id: UUID, subject: string, body: string, channel?: TicketChannel }
TicketListResponse = { items: TicketSummary[], total: number, page: number, page_size: number }
TicketSummary = { id: UUID, ticket_number: string, subject: string, status: TicketStatus, severity: Severity, category: Category|null, customer_id: UUID, customer_name: string, channel: TicketChannel, created_at: ISODateTime, updated_at: ISODateTime, escalation_required: boolean, approval_status: ApprovalStatus }
Ticket = TicketSummary & { body: string, assigned_to: UUID|null, resolved_at: ISODateTime|null, tags: string[] }
TicketMessage = { id: UUID, ticket_id: UUID, role: "customer"|"agent"|"system"|"ai", author_name: string, body: string, internal: boolean, attachments: {name: string, url: string, size: number}[], created_at: ISODateTime }
TicketDetail = Ticket & { messages: TicketMessage[], messages_total: number, customer: Customer, subscription: Subscription|null, workspaces: Workspace[], workspaces_total: number, history: TicketSummary[], history_total: number }
```

`TicketDetail.messages` contains up to the 100 most recent messages in
chronological order; `messages_total` gives the full count.
`TicketDetail.workspaces` contains up to the 100 most recently created
workspaces; `workspaces_total` gives the full count.
`TicketDetail.history` contains up to the 10 most recent tickets for the same
customer, excluding the current ticket, and `history_total` gives the total
number of matching prior tickets. Workflow state, events, actions, and
escalations are separate workflow resources; they are not duplicated in this
Phase 4 ticket response. `customer_name` is joined from the customer record;
`category` is `null` until classification supplies one. New tickets use the
defaults documented above. `UUID` is a UUID-formatted string and `ISODateTime`
is an ISO 8601 timestamp. Monetary decimal values are JSON strings to avoid
floating-point precision loss.

## Workflow state (what the right-hand panel renders)
```ts
WorkflowState = {
  workflow_id, ticket_id, status: "running"|"waiting_for_approval"|"completed"|"failed"|"escalated",
  current_node: string|null,
  completed_nodes: string[],            // ordered e.g. ["understand_ticket","classify_severity",...]
  classification: { category: Category, intent: string, summary: string, confidence: number } | null,
  severity: Severity | null,
  severity_reason: string | null,
  customer_context: { customer: Customer, subscription: Subscription|null, workspace: Workspace|null, previous_tickets: TicketSummary[], memory_notes: string[] } | null,
  retrieved_docs: Evidence[],           // { id, title, source, snippet, score, url?, article_id? }
  previous_cases: { ticket_number, subject, resolution_summary, similarity }[],
  diagnosis: { problem: string, probable_causes: string[], troubleshooting_steps: string[], confidence: number } | null,
  resolution_plan: { summary: string, customer_response: string, internal_notes: string, actions: PlannedAction[] } | null,
  actions: ResolutionAction[],          // executed / pending actions
  risk: { level: "low"|"medium"|"high", reasons: string[] } | null,
  escalation_required: boolean,
  escalation_reason: string|null,
  approval_status: "not_required"|"pending"|"approved"|"rejected",
  approval_request_id: string|null,
  final_response: string|null,
  ticket_summary: string|null,
  errors: string[],
  started_at, finished_at?, duration_ms?, token_usage: { prompt_tokens, completion_tokens, total_tokens, estimated_cost_usd }
}
PlannedAction = { tool: string, arguments: object, requires_approval: boolean, description: string }
ResolutionAction = { id, ticket_id, tool, arguments: object, status: "planned"|"pending_approval"|"approved"|"executed"|"rejected"|"failed", result: object|null, requires_approval, created_at, executed_at? }
WorkflowEvent = { id, workflow_id, ticket_id, event_type: "node_started"|"node_completed"|"tool_called"|"llm_called"|"approval_requested"|"approval_resolved"|"error"|"workflow_completed", node: string|null, tool: string|null, message: string, duration_ms: number|null, payload: object, created_at }
```

## Approvals (human-in-the-loop)
| Method | Path | Notes |
|---|---|---|
| GET | `/approvals?status=pending` | `ApprovalRequest[]` |
| GET | `/approvals/{id}` | `ApprovalRequest` |
| POST | `/approvals/{id}/approve` | body `{ note?: string }` → resumes the paused workflow; returns `{ approval: ApprovalRequest, workflow: WorkflowState }` (role `admin` or `agent`). **409** when the run is not paused |
| POST | `/approvals/{id}/reject` | body `{ note?: string }` → resumes workflow on the rejection branch (escalates). **409** when the run is not paused. A `viewer` receives **403** on approve and reject |

`ApprovalRequest = { id, ticket_id, ticket_number, workflow_id, action: PlannedAction, risk_level, reason, requested_by: "ai", status: "pending"|"approved"|"rejected", decided_by?, decision_note?, created_at, decided_at? }`

## Customers
| Method | Path |
|---|---|
| GET | `/customers?search=&page=1&page_size=20` → `CustomerListResponse` |
| GET | `/customers/{id}` → `CustomerDetail`; `{id}` is the customer UUID |

```ts
type CustomerStatus = "active"|"trial"|"past_due"|"churned";
type SubscriptionPlan = "free"|"pro"|"business"|"enterprise";
CustomerListResponse = { items: Customer[], total: number, page: number, page_size: number }
Customer = { id: UUID, name: string, email: string, company: string, plan_name: SubscriptionPlan|null, status: CustomerStatus, created_at: ISODateTime, updated_at: ISODateTime, region: string, lifetime_value: DecimalString }
Subscription = { id: UUID, customer_id: UUID, plan: SubscriptionPlan, seats: number, status: string, renews_at: ISODateTime|null, mrr: DecimalString, storage_quota_gb: number, storage_used_gb: number, api_rate_limit: number }
Workspace = { id: UUID, customer_id: UUID, name: string, member_count: number, storage_used_gb: number, integrations: string[], sso_enabled: boolean }
CustomerDetail = Customer & { subscription: Subscription|null, workspaces: Workspace[], workspaces_total: number, tickets: TicketSummary[], tickets_total: number }
```

Customer search is a case-insensitive partial match over name, email, and
company and is limited to 200 characters. Pagination uses the same page
defaults and maximum as tickets. A missing customer returns **404**.
`plan_name` is derived from the customer's subscription and is `null` when no
subscription exists. Decimal money fields
(`lifetime_value` and `mrr`) are serialized as strings.
`CustomerDetail.workspaces` contains up to the 100 most recently created
workspaces; `workspaces_total` gives the full count. `CustomerDetail.tickets`
contains up to the 10 most recent tickets for that customer; `tickets_total`
reports the full count.

The Phase 4 customer endpoint does not return customer-memory notes. The memory
service and its privacy safeguards are added in a later phase.

## Knowledge base
| Method | Path |
|---|---|
| GET | `/knowledge/articles?search=&category=` → `Article[]` (viewer+) |
| GET | `/knowledge/articles/{id}` → `Article & { content }` (viewer+) |
| POST | `/knowledge/search` body `{ query, top_k?: 5, mode?: "hybrid"|"semantic"|"keyword", category?: Category }` → `{ results: Evidence[], mode, took_ms }` (viewer+) |
| POST | `/knowledge/reindex` → `{ indexed: number }` (admin only) |

`Article = { id, slug, title, category, tags: string[], summary, updated_at }`

Article listing supports a case-insensitive partial match over title, summary,
and content, and an exact category filter. Search queries must contain 1-2000
non-whitespace characters; `top_k` is between 1 and 20. Search category filters
apply to both semantic and keyword retrieval. Reindexing reloads the Markdown
source files, synchronizes the article table, recreates the configured vector
collection, and returns the number of indexed chunks. It requires the `admin`
role; all other knowledge routes require at least `viewer`.

## Escalations
| Method | Path |
|---|---|
| GET | `/escalations?status=` → `Escalation[]` |
| PATCH | `/escalations/{id}` body `{ status: "open"|"acknowledged"|"resolved", note? }` |

`Escalation = { id, ticket_id, ticket_number, reason, priority, status, created_by: "ai"|"human", assigned_team, created_at, resolved_at? }`

## Agents (observability page)
`GET /agents` → `{ agents: AgentInfo[], graph: { nodes: {id,label}[], edges: {source,target,label?}[] }, recent_runs: WorkflowState[], stats: { runs_total, runs_completed, runs_failed, avg_duration_ms, total_tokens, total_estimated_cost_usd } }`
`AgentInfo = { name, role, description, tools: string[], last_run_at?, runs: number, avg_duration_ms: number }`

## Audit
`GET /audit?page=&page_size=&actor=&action=` → `{ items: AuditLog[], total }`
`AuditLog = { id, actor, actor_type: "user"|"agent"|"system", action, resource_type, resource_id, details: object, request_id, created_at }`

## Settings
`GET /settings` → `{ demo_mode, environment, llm: {llm_provider, llm_model, embedding_provider, embedding_model, api_key_configured, tracing}, vector_store, redis: "real"|"fake", database: "sqlite"|"postgres", approval_policy: { refunds_require_approval, max_refund_without_approval, approval_required_tools: string[] } }`
`GET /mcp/tools` → `{ tools: {name, description, requires_approval}[] }` (MCP server introspection, optional)

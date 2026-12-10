export type UUID = string;
export type ISODateTime = string;
export type DecimalString = string;

export type TicketChannel = "email" | "chat" | "web" | "api";
export type TicketStatus =
  | "new"
  | "in_progress"
  | "waiting_on_customer"
  | "waiting_on_approval"
  | "escalated"
  | "resolved"
  | "closed";
export type Severity = "low" | "medium" | "high" | "critical";
export type Category =
  | "login_issue"
  | "billing"
  | "api_failure"
  | "workspace_permissions"
  | "storage_quota"
  | "integration"
  | "feature_request"
  | "account"
  | "security"
  | "other";
export type ApprovalStatus = "not_required" | "pending" | "approved" | "rejected";
export type CustomerStatus = "active" | "trial" | "past_due" | "churned";
export type SubscriptionPlan = "free" | "pro" | "business" | "enterprise";
export type TicketMessageRole = "customer" | "agent" | "system" | "ai";
export type KnowledgeSearchMode = "hybrid" | "semantic" | "keyword";

export interface ApiErrorResponse {
  detail: string;
}

export interface TicketCreateRequest {
  customer_id: UUID;
  subject: string;
  body: string;
  channel?: TicketChannel;
}

export interface TicketListParams {
  status?: TicketStatus;
  severity?: Severity;
  search?: string;
  page?: number;
  page_size?: number;
}

export interface CustomerListParams {
  search?: string;
  page?: number;
  page_size?: number;
}

export interface KnowledgeArticle {
  id: UUID;
  slug: string;
  title: string;
  category: Category;
  tags: string[];
  summary: string;
  updated_at: ISODateTime;
}

export interface KnowledgeArticleDetail extends KnowledgeArticle {
  content: string;
}

export interface KnowledgeArticleListParams {
  search?: string;
  category?: Category;
}

export interface KnowledgeEvidence {
  id: UUID;
  title: string;
  source: string;
  snippet: string;
  score: number;
  url: string;
  article_id: UUID;
}

export interface KnowledgeSearchRequest {
  query: string;
  top_k?: number;
  mode?: KnowledgeSearchMode;
  category?: Category;
}

export interface KnowledgeSearchResponse {
  results: KnowledgeEvidence[];
  mode: KnowledgeSearchMode;
  took_ms: number;
}

export interface KnowledgeReindexResponse {
  indexed: number;
}

export interface TicketSummary {
  id: UUID;
  ticket_number: string;
  subject: string;
  status: TicketStatus;
  severity: Severity;
  category: Category | null;
  customer_id: UUID;
  customer_name: string;
  channel: TicketChannel;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  escalation_required: boolean;
  approval_status: ApprovalStatus;
}

export interface Ticket extends TicketSummary {
  body: string;
  assigned_to: UUID | null;
  resolved_at: ISODateTime | null;
  tags: string[];
}

export interface TicketAttachment {
  name: string;
  url: string;
  size: number;
}

export interface TicketMessage {
  id: UUID;
  ticket_id: UUID;
  role: TicketMessageRole;
  author_name: string;
  body: string;
  internal: boolean;
  attachments: TicketAttachment[];
  created_at: ISODateTime;
}

export interface Customer {
  id: UUID;
  name: string;
  email: string;
  company: string;
  plan_name: SubscriptionPlan | null;
  status: CustomerStatus;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  region: string;
  lifetime_value: DecimalString;
}

export interface Subscription {
  id: UUID;
  customer_id: UUID;
  plan: SubscriptionPlan;
  seats: number;
  status: string;
  renews_at: ISODateTime | null;
  mrr: DecimalString;
  storage_quota_gb: number;
  storage_used_gb: number;
  api_rate_limit: number;
}

export interface Workspace {
  id: UUID;
  customer_id: UUID;
  name: string;
  member_count: number;
  storage_used_gb: number;
  integrations: string[];
  sso_enabled: boolean;
}

export interface TicketDetail extends Ticket {
  messages: TicketMessage[];
  messages_total: number;
  customer: Customer;
  subscription: Subscription | null;
  workspaces: Workspace[];
  workspaces_total: number;
  history: TicketSummary[];
  history_total: number;
}

export interface CustomerDetail extends Customer {
  subscription: Subscription | null;
  workspaces: Workspace[];
  workspaces_total: number;
  tickets: TicketSummary[];
  tickets_total: number;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export type TicketListResponse = PaginatedResponse<TicketSummary>;
export type CustomerListResponse = PaginatedResponse<Customer>;

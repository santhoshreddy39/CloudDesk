from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from app.schemas.common import (
    ApprovalStatus,
    Category,
    CustomerStatus,
    Severity,
    SubscriptionPlan,
    TicketChannel,
    TicketMessageRole,
    TicketStatus,
)
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


class ResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ApiErrorResponse(BaseModel):
    detail: str


class TicketCreateRequest(BaseModel):
    customer_id: UUID
    subject: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    ]
    body: Annotated[str, StringConstraints(min_length=1)]
    channel: TicketChannel = TicketChannel.EMAIL

    @field_validator("body")
    @classmethod
    def body_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Ticket body must not be blank")
        return value


class TicketListQuery(BaseModel):
    status: TicketStatus | None = None
    severity: Severity | None = None
    search: str | None = Field(default=None, max_length=200)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class CustomerListQuery(BaseModel):
    search: str | None = Field(default=None, max_length=200)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class CustomerResponse(ResponseSchema):
    id: UUID
    name: str
    email: str
    company: str
    plan_name: SubscriptionPlan | None = None
    status: CustomerStatus
    created_at: datetime
    updated_at: datetime
    region: str
    lifetime_value: Decimal


class SubscriptionResponse(ResponseSchema):
    id: UUID
    customer_id: UUID
    plan: SubscriptionPlan
    seats: int
    status: str
    renews_at: datetime | None
    mrr: Decimal
    storage_quota_gb: float
    storage_used_gb: float
    api_rate_limit: int


class WorkspaceResponse(ResponseSchema):
    id: UUID
    customer_id: UUID
    name: str
    member_count: int
    storage_used_gb: float
    integrations: list[str]
    sso_enabled: bool


class TicketSummaryResponse(ResponseSchema):
    id: UUID
    ticket_number: str
    subject: str
    status: TicketStatus
    severity: Severity
    category: Category | None
    customer_id: UUID
    customer_name: str
    channel: TicketChannel
    created_at: datetime
    updated_at: datetime
    escalation_required: bool
    approval_status: ApprovalStatus


class TicketResponse(TicketSummaryResponse):
    body: str
    assigned_to: UUID | None = None
    resolved_at: datetime | None
    tags: list[str]


class TicketAttachmentResponse(BaseModel):
    name: str
    url: str
    size: int = Field(ge=0)


class TicketMessageResponse(ResponseSchema):
    id: UUID
    ticket_id: UUID
    role: TicketMessageRole
    author_name: str
    body: str
    internal: bool
    attachments: list[TicketAttachmentResponse]
    created_at: datetime


class TicketDetailResponse(TicketResponse):
    messages: list[TicketMessageResponse]
    messages_total: int = Field(ge=0)
    customer: CustomerResponse
    subscription: SubscriptionResponse | None
    workspaces: list[WorkspaceResponse]
    workspaces_total: int = Field(ge=0)
    history: list[TicketSummaryResponse]
    history_total: int = Field(ge=0)


class CustomerDetailResponse(CustomerResponse):
    subscription: SubscriptionResponse | None
    workspaces: list[WorkspaceResponse]
    workspaces_total: int = Field(ge=0)
    tickets: list[TicketSummaryResponse]
    tickets_total: int = Field(ge=0)


class TicketListResponse(BaseModel):
    items: list[TicketSummaryResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)


class CustomerListResponse(BaseModel):
    items: list[CustomerResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)


class KnowledgeArticleListQuery(BaseModel):
    search: str | None = Field(default=None, max_length=200)
    category: Category | None = None


class KnowledgeArticleResponse(ResponseSchema):
    id: UUID
    slug: str
    title: str
    category: Category
    tags: list[str]
    summary: str
    updated_at: datetime


class KnowledgeArticleDetailResponse(KnowledgeArticleResponse):
    content: str


class KnowledgeSearchRequest(BaseModel):
    query: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
    ]
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["hybrid", "semantic", "keyword"] = "hybrid"
    category: Category | None = None


class KnowledgeEvidenceResponse(BaseModel):
    id: UUID
    title: str
    source: str
    snippet: str
    score: float
    url: str
    article_id: UUID


class KnowledgeSearchResponse(BaseModel):
    results: list[KnowledgeEvidenceResponse]
    mode: Literal["hybrid", "semantic", "keyword"]
    took_ms: int = Field(ge=0)


class KnowledgeReindexResponse(BaseModel):
    indexed: int = Field(ge=0)

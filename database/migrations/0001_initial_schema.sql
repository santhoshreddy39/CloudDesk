CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

CREATE TABLE public.profiles (
    id VARCHAR(36) PRIMARY KEY,
    email VARCHAR(255) NOT NULL UNIQUE,
    full_name VARCHAR(255) NOT NULL,
    role VARCHAR(32) NOT NULL DEFAULT 'viewer',
    avatar_url VARCHAR(2048),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.customers (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    company VARCHAR(255) NOT NULL DEFAULT '',
    status VARCHAR(32) NOT NULL DEFAULT 'active',
    region VARCHAR(100) NOT NULL DEFAULT '',
    lifetime_value NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.subscriptions (
    id VARCHAR(36) PRIMARY KEY,
    customer_id VARCHAR(36) NOT NULL UNIQUE
        REFERENCES public.customers(id) ON DELETE CASCADE,
    plan VARCHAR(32) NOT NULL,
    seats INTEGER NOT NULL DEFAULT 1,
    status VARCHAR(32) NOT NULL DEFAULT 'active',
    renews_at TIMESTAMP WITH TIME ZONE,
    mrr NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    storage_quota_gb FLOAT NOT NULL DEFAULT 0,
    storage_used_gb FLOAT NOT NULL DEFAULT 0,
    api_rate_limit INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.workspaces (
    id VARCHAR(36) PRIMARY KEY,
    customer_id VARCHAR(36) NOT NULL
        REFERENCES public.customers(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    member_count INTEGER NOT NULL DEFAULT 0,
    storage_used_gb FLOAT NOT NULL DEFAULT 0,
    integrations JSON NOT NULL DEFAULT '[]'::json,
    sso_enabled BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.products (
    id VARCHAR(36) PRIMARY KEY,
    slug VARCHAR(120) NOT NULL UNIQUE,
    name VARCHAR(255) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category VARCHAR(100) NOT NULL,
    monthly_price NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    features JSON NOT NULL DEFAULT '[]'::json,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.tickets (
    id VARCHAR(36) PRIMARY KEY,
    ticket_number VARCHAR(32) NOT NULL UNIQUE,
    customer_id VARCHAR(36) NOT NULL REFERENCES public.customers(id),
    subject VARCHAR(500) NOT NULL,
    body TEXT NOT NULL,
    channel VARCHAR(32) NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'new',
    severity VARCHAR(32) NOT NULL DEFAULT 'medium',
    category VARCHAR(64),
    summary TEXT,
    assigned_to VARCHAR(36) REFERENCES public.profiles(id),
    tags JSON NOT NULL DEFAULT '[]'::json,
    escalation_required BOOLEAN NOT NULL DEFAULT false,
    approval_status VARCHAR(32) NOT NULL DEFAULT 'not_required',
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE INDEX ix_tickets_customer_created
    ON public.tickets (customer_id, created_at);
CREATE INDEX ix_tickets_status_severity
    ON public.tickets (status, severity);

CREATE TABLE public.ticket_messages (
    id VARCHAR(36) PRIMARY KEY,
    ticket_id VARCHAR(36) NOT NULL
        REFERENCES public.tickets(id) ON DELETE CASCADE,
    role VARCHAR(32) NOT NULL,
    author_name VARCHAR(255) NOT NULL,
    body TEXT NOT NULL,
    internal BOOLEAN NOT NULL DEFAULT false,
    attachments JSON NOT NULL DEFAULT '[]'::json,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE INDEX ix_ticket_messages_ticket_created
    ON public.ticket_messages (ticket_id, created_at);

CREATE TABLE public.support_articles (
    id VARCHAR(36) PRIMARY KEY,
    slug VARCHAR(160) NOT NULL UNIQUE,
    title VARCHAR(500) NOT NULL,
    category VARCHAR(64) NOT NULL,
    tags JSON NOT NULL DEFAULT '[]'::json,
    summary TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    source VARCHAR(2048),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.incidents (
    id VARCHAR(36) PRIMARY KEY,
    title VARCHAR(500) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status VARCHAR(32) NOT NULL DEFAULT 'investigating',
    severity VARCHAR(32) NOT NULL DEFAULT 'medium',
    affected_services JSON NOT NULL DEFAULT '[]'::json,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.workflow_runs (
    id VARCHAR(36) PRIMARY KEY,
    workflow_id VARCHAR(36) NOT NULL UNIQUE,
    ticket_id VARCHAR(36) NOT NULL
        REFERENCES public.tickets(id) ON DELETE CASCADE,
    status VARCHAR(32) NOT NULL DEFAULT 'running',
    current_node VARCHAR(100),
    state JSON NOT NULL DEFAULT '{}'::json,
    token_usage JSON NOT NULL DEFAULT '{}'::json,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    finished_at TIMESTAMP WITH TIME ZONE,
    duration_ms INTEGER,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.workflow_events (
    id VARCHAR(36) PRIMARY KEY,
    workflow_id VARCHAR(36) NOT NULL
        REFERENCES public.workflow_runs(workflow_id) ON DELETE CASCADE,
    ticket_id VARCHAR(36) NOT NULL
        REFERENCES public.tickets(id) ON DELETE CASCADE,
    event_type VARCHAR(64) NOT NULL,
    node VARCHAR(100),
    tool VARCHAR(100),
    message TEXT NOT NULL DEFAULT '',
    duration_ms INTEGER,
    payload JSON NOT NULL DEFAULT '{}'::json,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE INDEX ix_workflow_events_workflow_created
    ON public.workflow_events (workflow_id, created_at);

CREATE TABLE public.resolution_actions (
    id VARCHAR(36) PRIMARY KEY,
    ticket_id VARCHAR(36) NOT NULL
        REFERENCES public.tickets(id) ON DELETE CASCADE,
    workflow_id VARCHAR(36)
        REFERENCES public.workflow_runs(workflow_id) ON DELETE SET NULL,
    tool VARCHAR(100) NOT NULL,
    arguments JSON NOT NULL DEFAULT '{}'::json,
    status VARCHAR(32) NOT NULL DEFAULT 'planned',
    result JSON,
    requires_approval BOOLEAN NOT NULL DEFAULT false,
    executed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.approval_requests (
    id VARCHAR(36) PRIMARY KEY,
    ticket_id VARCHAR(36) NOT NULL
        REFERENCES public.tickets(id) ON DELETE CASCADE,
    workflow_id VARCHAR(36) NOT NULL
        REFERENCES public.workflow_runs(workflow_id) ON DELETE CASCADE,
    action JSON NOT NULL DEFAULT '{}'::json,
    risk_level VARCHAR(32) NOT NULL,
    reason TEXT NOT NULL,
    requested_by VARCHAR(32) NOT NULL DEFAULT 'ai',
    status VARCHAR(32) NOT NULL DEFAULT 'pending',
    decided_by VARCHAR(36) REFERENCES public.profiles(id),
    decision_note TEXT,
    decided_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.escalations (
    id VARCHAR(36) PRIMARY KEY,
    ticket_id VARCHAR(36) NOT NULL
        REFERENCES public.tickets(id) ON DELETE CASCADE,
    team VARCHAR(100) NOT NULL,
    reason TEXT NOT NULL,
    priority VARCHAR(32) NOT NULL DEFAULT 'normal',
    status VARCHAR(32) NOT NULL DEFAULT 'open',
    created_by VARCHAR(36) REFERENCES public.profiles(id),
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.customer_memory (
    id VARCHAR(36) PRIMARY KEY,
    customer_id VARCHAR(36) NOT NULL
        REFERENCES public.customers(id) ON DELETE CASCADE,
    memory_type VARCHAR(32) NOT NULL,
    content TEXT NOT NULL,
    source_ticket_id VARCHAR(36) REFERENCES public.tickets(id),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE public.audit_logs (
    id VARCHAR(36) PRIMARY KEY,
    actor_id VARCHAR(36) REFERENCES public.profiles(id),
    method VARCHAR(16) NOT NULL,
    path VARCHAR(2048) NOT NULL,
    status_code INTEGER NOT NULL,
    request_id VARCHAR(128) NOT NULL,
    details JSON NOT NULL DEFAULT '{}'::json,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now()
);

DO $$
DECLARE
    table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'profiles',
        'customers',
        'subscriptions',
        'workspaces',
        'products',
        'tickets',
        'ticket_messages',
        'support_articles',
        'incidents',
        'workflow_runs',
        'workflow_events',
        'resolution_actions',
        'approval_requests',
        'escalations',
        'customer_memory',
        'audit_logs'
    ]
    LOOP
        EXECUTE format(
            'CREATE TRIGGER %I BEFORE UPDATE ON public.%I '
            'FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()',
            'set_' || table_name || '_updated_at',
            table_name
        );
    END LOOP;
END;
$$;

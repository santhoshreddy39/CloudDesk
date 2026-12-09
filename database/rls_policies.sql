CREATE OR REPLACE FUNCTION public.has_app_role(allowed_roles TEXT[])
RETURNS BOOLEAN
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.profiles AS profile
        WHERE profile.id = auth.uid()::TEXT
          AND profile.role = ANY (allowed_roles)
    );
$$;

REVOKE ALL ON FUNCTION public.has_app_role(TEXT[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.has_app_role(TEXT[]) TO authenticated, service_role;
GRANT USAGE ON SCHEMA public TO authenticated, service_role;

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.profiles FROM anon, authenticated;
GRANT SELECT ON TABLE public.profiles TO authenticated;
GRANT ALL ON TABLE public.profiles TO service_role;

DROP POLICY IF EXISTS profiles_read_self_or_admin ON public.profiles;
CREATE POLICY profiles_read_self_or_admin
    ON public.profiles
    FOR SELECT
    TO authenticated
    USING (
        id = auth.uid()::TEXT
        OR public.has_app_role(ARRAY['admin']::TEXT[])
    );

DO $$
DECLARE
    table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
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
            'ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',
            table_name
        );
        EXECUTE format(
            'REVOKE ALL ON TABLE public.%I FROM anon, authenticated',
            table_name
        );
        EXECUTE format(
            'GRANT SELECT ON TABLE public.%I TO authenticated',
            table_name
        );
        EXECUTE format(
            'GRANT ALL ON TABLE public.%I TO service_role',
            table_name
        );
        EXECUTE format(
            'DROP POLICY IF EXISTS app_roles_read ON public.%I',
            table_name
        );
        EXECUTE format(
            'CREATE POLICY app_roles_read ON public.%I '
            'FOR SELECT TO authenticated '
            'USING (public.has_app_role(ARRAY[''viewer'', ''agent'', ''admin'']::TEXT[]))',
            table_name
        );
    END LOOP;
END;
$$;

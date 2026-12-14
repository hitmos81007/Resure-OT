-- ReSure-OT Sprint S4: User Profiles, Org Access Requests & Transactional Run/Report RPC

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL,
    designation TEXT NOT NULL,
    industry_sector TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS org_access_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    requested_role member_role NOT NULL DEFAULT 'engineer',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (org_id, user_id)
);

ALTER TABLE user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE org_access_requests ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "users_read_own_profile" ON user_profiles;
CREATE POLICY "users_read_own_profile" ON user_profiles
    FOR SELECT TO authenticated USING (user_id = auth.uid());

DROP POLICY IF EXISTS "users_read_own_access_requests" ON org_access_requests;
CREATE POLICY "users_read_own_access_requests" ON org_access_requests
    FOR SELECT TO authenticated USING (user_id = auth.uid() OR public.is_active_org_member(org_id));

-- Transactional persistence of validation_runs + reports in a single PostgreSQL transaction
CREATE OR REPLACE FUNCTION public.persist_validation_run_and_report_tx(
    p_run JSONB,
    p_report JSONB
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_run validation_runs%ROWTYPE;
    v_rep reports%ROWTYPE;
BEGIN
    INSERT INTO validation_runs (
        id, org_id, asset_id, artifact_id, artifact_sha256, baseline_id,
        requested_by, model_id, model_fingerprint, policy_version,
        scenario_ids, status, decision, stages_json, findings_json,
        started_at, finished_at
    ) VALUES (
        (p_run->>'id')::uuid,
        (p_run->>'org_id')::uuid,
        (p_run->>'asset_id')::uuid,
        (p_run->>'artifact_id')::uuid,
        p_run->>'artifact_sha256',
        NULLIF(p_run->>'baseline_id', '')::uuid,
        (p_run->>'requested_by')::uuid,
        p_run->>'model_id',
        p_run->>'model_fingerprint',
        p_run->>'policy_version',
        ARRAY(SELECT jsonb_array_elements_text(p_run->'scenario_ids')),
        p_run->>'status',
        p_run->>'decision',
        COALESCE(p_run->'stages_json', '[]'::jsonb),
        COALESCE(p_run->'findings_json', '[]'::jsonb),
        COALESCE((p_run->>'started_at')::timestamptz, now()),
        COALESCE((p_run->>'finished_at')::timestamptz, now())
    )
    RETURNING * INTO v_run;

    INSERT INTO reports (
        org_id, run_id, report_hash, report_json, signature, key_id
    ) VALUES (
        (p_report->>'org_id')::uuid,
        (p_report->>'run_id')::uuid,
        p_report->>'report_hash',
        p_report->'report_json',
        p_report->>'signature',
        p_report->>'key_id'
    )
    RETURNING * INTO v_rep;

    RETURN jsonb_build_object(
        'run_id', v_run.id,
        'report_id', v_rep.id
    );
END;
$$;

REVOKE ALL ON FUNCTION public.persist_validation_run_and_report_tx(JSONB, JSONB) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.persist_validation_run_and_report_tx(JSONB, JSONB) TO service_role;

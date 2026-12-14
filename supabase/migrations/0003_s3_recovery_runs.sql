-- ReSure-OT Sprint S3: Recovery Assurance Runs, Stages, Findings, Reports & Human Decisions

CREATE TABLE IF NOT EXISTS validation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    asset_id UUID NOT NULL,
    artifact_id UUID NOT NULL,
    baseline_id UUID REFERENCES baselines(id),
    model_id TEXT NOT NULL,
    model_fingerprint TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    scenario_ids TEXT[] NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'complete', 'failed', 'canceled')),
    decision TEXT CHECK (decision IN ('RECOMMENDED', 'REJECTED', 'INCONCLUSIVE')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    FOREIGN KEY (org_id, asset_id) REFERENCES assets(org_id, id) ON DELETE CASCADE,
    FOREIGN KEY (org_id, artifact_id) REFERENCES artifacts(org_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    run_id UUID UNIQUE NOT NULL REFERENCES validation_runs(id) ON DELETE CASCADE,
    report_hash TEXT NOT NULL CHECK (report_hash ~ '^[0-9a-f]{64}$'),
    report_json JSONB NOT NULL,
    signature TEXT NOT NULL,
    key_id TEXT NOT NULL REFERENCES trusted_keys(key_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS recovery_decisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    run_id UUID NOT NULL REFERENCES validation_runs(id) ON DELETE CASCADE,
    reviewer_id UUID NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approved_for_reviewed_recovery', 'declined')),
    rationale TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE validation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE recovery_decisions ENABLE ROW LEVEL SECURITY;

CREATE POLICY "members_read_org_runs" ON validation_runs
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

CREATE POLICY "members_read_org_reports" ON reports
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

CREATE POLICY "members_read_org_recovery_decisions" ON recovery_decisions
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

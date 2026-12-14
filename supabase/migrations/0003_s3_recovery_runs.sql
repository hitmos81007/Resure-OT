-- ReSure-OT Sprint S3: Recovery Assurance Runs, Reports & Human Decisions (Hardened)

CREATE TABLE IF NOT EXISTS validation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    asset_id UUID NOT NULL,
    artifact_id UUID NOT NULL,
    artifact_sha256 TEXT NOT NULL CHECK (artifact_sha256 ~ '^[0-9a-f]{64}$'),
    baseline_id UUID REFERENCES baselines(id),
    requested_by UUID NOT NULL,
    model_id TEXT NOT NULL,
    model_fingerprint TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    scenario_ids TEXT[] NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'complete', 'failed', 'canceled')),
    decision TEXT CHECK (decision IN ('RECOMMENDED', 'REJECTED', 'INCONCLUSIVE')),
    stages_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    findings_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    UNIQUE (org_id, id),
    FOREIGN KEY (org_id, asset_id) REFERENCES assets(org_id, id) ON DELETE CASCADE,
    FOREIGN KEY (org_id, artifact_id) REFERENCES artifacts(org_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    run_id UUID UNIQUE NOT NULL,
    report_hash TEXT NOT NULL CHECK (report_hash ~ '^[0-9a-f]{64}$'),
    report_json JSONB NOT NULL,
    signature TEXT NOT NULL,
    key_id TEXT NOT NULL REFERENCES trusted_keys(key_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (org_id, run_id) REFERENCES validation_runs(org_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS recovery_decisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    run_id UUID UNIQUE NOT NULL,
    reviewer_id UUID NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approved_for_reviewed_recovery', 'declined')),
    rationale TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (org_id, run_id) REFERENCES validation_runs(org_id, id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_validation_runs_org_asset ON validation_runs (org_id, asset_id, started_at DESC);

ALTER TABLE validation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE recovery_decisions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "members_read_org_runs" ON validation_runs;
CREATE POLICY "members_read_org_runs" ON validation_runs
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

DROP POLICY IF EXISTS "members_read_org_reports" ON reports;
CREATE POLICY "members_read_org_reports" ON reports
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

DROP POLICY IF EXISTS "members_read_org_recovery_decisions" ON recovery_decisions;
CREATE POLICY "members_read_org_recovery_decisions" ON recovery_decisions
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

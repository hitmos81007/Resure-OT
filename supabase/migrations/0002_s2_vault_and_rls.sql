-- ReSure-OT Sprint S2: Vault, Manifests, Approvals, Baselines, Dependencies, Audit & Storage RLS

-- Add composite unique keys on parent tables so child tables enforce cross-org integrity via composite FKs
ALTER TABLE assets ADD CONSTRAINT assets_org_id_id_unique UNIQUE (org_id, id);

-- Enable RLS on models and add read policy for authenticated users
ALTER TABLE models ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "authenticated_read_models" ON models;
CREATE POLICY "authenticated_read_models" ON models
    FOR SELECT TO authenticated USING (true);

-- Trusted keys: authenticated users can read active platform/org keys
DROP POLICY IF EXISTS "members_read_trusted_keys" ON trusted_keys;
CREATE POLICY "members_read_trusted_keys" ON trusted_keys
    FOR SELECT TO authenticated USING (
        org_id IS NULL OR EXISTS (
            SELECT 1 FROM memberships m
            WHERE m.org_id = trusted_keys.org_id AND m.user_id = auth.uid() AND m.status = 'active'
        )
    );

-- Helper function for RLS (fixed search_path)
CREATE OR REPLACE FUNCTION public.is_active_org_member(p_org_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public, auth
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.memberships m
        WHERE m.org_id = p_org_id
          AND m.user_id = auth.uid()
          AND m.status = 'active'
    );
$$;

REVOKE ALL ON FUNCTION public.is_active_org_member(UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.is_active_org_member(UUID) TO authenticated;

-- Versioned I/O mappings
CREATE TABLE IF NOT EXISTS io_mappings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    asset_id UUID NOT NULL,
    version TEXT NOT NULL,
    mapping_json JSONB NOT NULL,
    mapping_hash TEXT NOT NULL,
    approval_state TEXT NOT NULL DEFAULT 'pending_review'
        CHECK (approval_state IN ('pending_review', 'approved', 'rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (asset_id, version),
    UNIQUE (org_id, id),
    FOREIGN KEY (org_id, asset_id) REFERENCES assets(org_id, id) ON DELETE CASCADE
);

-- Recovery artifacts (immutable object_key; explicit lifecycle state)
CREATE TABLE IF NOT EXISTS artifacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    asset_id UUID NOT NULL,
    version_label TEXT NOT NULL,
    object_key TEXT UNIQUE NOT NULL,
    sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    byte_size BIGINT NOT NULL CHECK (byte_size > 0),
    format TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    uploader_id UUID NOT NULL,
    state TEXT NOT NULL DEFAULT 'uploaded'
        CHECK (state IN ('uploaded', 'inspected', 'pending_review', 'approved', 'rejected', 'archived')),
    inspection_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (asset_id, version_label),
    UNIQUE (org_id, id),
    FOREIGN KEY (org_id, asset_id) REFERENCES assets(org_id, id) ON DELETE CASCADE
);

-- Canonical signed artifact manifests (immutable)
CREATE TABLE IF NOT EXISTS artifact_manifests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    artifact_id UUID NOT NULL,
    schema_version TEXT NOT NULL,
    manifest_json JSONB NOT NULL,
    manifest_hash TEXT NOT NULL CHECK (manifest_hash ~ '^[0-9a-f]{64}$'),
    key_id TEXT NOT NULL REFERENCES trusted_keys(key_id),
    signature TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT 'artifact_manifest',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (org_id, id),
    FOREIGN KEY (org_id, artifact_id) REFERENCES artifacts(org_id, id) ON DELETE CASCADE
);

-- Artifact dependencies
CREATE TABLE IF NOT EXISTS dependencies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    artifact_id UUID NOT NULL,
    kind TEXT NOT NULL,
    identifier TEXT NOT NULL,
    required_version TEXT NOT NULL,
    expected_hash TEXT,
    required BOOLEAN NOT NULL DEFAULT true,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (org_id, artifact_id) REFERENCES artifacts(org_id, id) ON DELETE CASCADE
);

-- Independent approvals (append-only; no self-approval)
CREATE TABLE IF NOT EXISTS approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    artifact_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('approved', 'rejected')),
    rationale TEXT NOT NULL,
    policy_version TEXT NOT NULL DEFAULT 's2-v1',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (org_id, artifact_id) REFERENCES artifacts(org_id, id) ON DELETE CASCADE
);

-- Approved baseline history (at most one active baseline per asset)
CREATE TABLE IF NOT EXISTS baselines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    asset_id UUID NOT NULL,
    artifact_id UUID NOT NULL,
    manifest_id UUID NOT NULL,
    mapping_id UUID,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded')),
    approved_by UUID NOT NULL,
    approved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (org_id, asset_id) REFERENCES assets(org_id, id) ON DELETE CASCADE,
    FOREIGN KEY (org_id, artifact_id) REFERENCES artifacts(org_id, id) ON DELETE CASCADE,
    FOREIGN KEY (org_id, manifest_id) REFERENCES artifact_manifests(org_id, id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS baselines_one_active_per_asset
    ON baselines (asset_id) WHERE status = 'active';

-- Extend audit_events for tamper-evident hash chaining
ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS seq BIGSERIAL;
ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS prev_hash TEXT;
ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS event_hash TEXT;

-- Indexes on ownership, status, and time
CREATE INDEX IF NOT EXISTS idx_artifacts_org_asset_state ON artifacts (org_id, asset_id, state, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_manifests_org_artifact ON artifact_manifests (org_id, artifact_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_approvals_org_artifact ON approvals (org_id, artifact_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_baselines_org_asset ON baselines (org_id, asset_id, status, approved_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_events_org_time ON audit_events (org_id, created_at DESC);

-- Enable RLS on all tenant-owned S2 tables (default deny)
ALTER TABLE io_mappings ENABLE ROW LEVEL SECURITY;
ALTER TABLE artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE artifact_manifests ENABLE ROW LEVEL SECURITY;
ALTER TABLE dependencies ENABLE ROW LEVEL SECURITY;
ALTER TABLE approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE baselines ENABLE ROW LEVEL SECURITY;

-- Scoped SELECT policies only (mutations go through RBAC-enforced backend API; no direct client UPDATE/DELETE on manifests/approvals/baselines/audit)
CREATE POLICY "members_read_org_io_mappings" ON io_mappings
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

CREATE POLICY "members_read_org_artifacts" ON artifacts
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

CREATE POLICY "members_read_org_manifests" ON artifact_manifests
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

CREATE POLICY "members_read_org_dependencies" ON dependencies
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

CREATE POLICY "members_read_org_approvals" ON approvals
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

CREATE POLICY "members_read_org_baselines" ON baselines
    FOR SELECT TO authenticated USING (public.is_active_org_member(org_id));

-- Private Storage bucket: recovery-artifacts (non-public)
INSERT INTO storage.buckets (id, name, public)
VALUES ('recovery-artifacts', 'recovery-artifacts', false)
ON CONFLICT (id) DO UPDATE SET public = false;

-- Storage RLS: active org members can only read objects under org/<org_id>/...
DROP POLICY IF EXISTS "org_members_read_recovery_artifacts" ON storage.objects;
CREATE POLICY "org_members_read_recovery_artifacts" ON storage.objects
    FOR SELECT TO authenticated
    USING (
        bucket_id = 'recovery-artifacts'
        AND split_part(name, '/', 1) = 'org'
        AND split_part(name, '/', 2) ~ '^[0-9a-fA-F-]{36}$'
        AND public.is_active_org_member(split_part(name, '/', 2)::uuid)
    );

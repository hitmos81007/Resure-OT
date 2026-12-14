-- Sprint S6 Mandatory Security Correction:
-- Revoke PUBLIC/anon/authenticated execution on privileged SECURITY DEFINER RPCs,
-- grant exclusively to service_role, add advisory lock for concurrent onboarding,
-- and enforce active admin membership inside review_org_access_request_tx.

-- 1. Harden onboard_private_org_tx with per-user advisory lock
CREATE OR REPLACE FUNCTION public.onboard_private_org_tx(
  p_user_id UUID,
  p_full_name TEXT,
  p_designation TEXT,
  p_industry_sector TEXT,
  p_org_name TEXT,
  p_org_slug TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_existing_org UUID;
  v_existing_role TEXT;
  v_org RECORD;
  v_mem RECORD;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext(p_user_id::text));

  SELECT org_id, role INTO v_existing_org, v_existing_role
  FROM public.memberships
  WHERE user_id = p_user_id AND status = 'active'
  LIMIT 1;

  IF v_existing_org IS NOT NULL THEN
    SELECT * INTO v_org FROM public.organizations WHERE id = v_existing_org;
    IF v_org.slug = p_org_slug THEN
      SELECT * INTO v_mem FROM public.memberships WHERE user_id = p_user_id AND org_id = v_existing_org LIMIT 1;
      RETURN jsonb_build_object('organization', to_jsonb(v_org), 'membership', to_jsonb(v_mem), 'idempotent', true);
    END IF;
    RAISE EXCEPTION 'User already holds an active organization membership.' USING ERRCODE = 'P0001';
  END IF;

  INSERT INTO public.user_profiles (user_id, full_name, designation, industry_sector)
  VALUES (p_user_id, p_full_name, p_designation, p_industry_sector)
  ON CONFLICT (user_id) DO UPDATE
    SET full_name = EXCLUDED.full_name,
        designation = EXCLUDED.designation,
        industry_sector = EXCLUDED.industry_sector;

  INSERT INTO public.organizations (name, slug)
  VALUES (p_org_name, p_org_slug)
  RETURNING * INTO v_org;

  INSERT INTO public.memberships (org_id, user_id, role, status)
  VALUES (v_org.id, p_user_id, 'admin', 'active')
  RETURNING * INTO v_mem;

  RETURN jsonb_build_object('organization', to_jsonb(v_org), 'membership', to_jsonb(v_mem), 'idempotent', false);
END;
$$;

-- 2. Harden review_org_access_request_tx with explicit admin membership verification
CREATE OR REPLACE FUNCTION public.review_org_access_request_tx(
  p_org_id UUID,
  p_request_id UUID,
  p_reviewer_id UUID,
  p_decision TEXT,
  p_assigned_role TEXT,
  p_rationale TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_req RECORD;
  v_mem RECORD;
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM public.memberships m
    WHERE m.org_id = p_org_id
      AND m.user_id = p_reviewer_id
      AND m.role = 'admin'
      AND m.status = 'active'
  ) THEN
    RAISE EXCEPTION 'Reviewer must be an active administrator of the organization.' USING ERRCODE = '42501';
  END IF;

  IF p_decision NOT IN ('approved', 'rejected') THEN
    RAISE EXCEPTION 'Invalid access request decision.' USING ERRCODE = 'P0001';
  END IF;

  IF p_decision = 'approved' AND p_assigned_role NOT IN ('engineer', 'reviewer', 'approver') THEN
    RAISE EXCEPTION 'Assigned role must be engineer, reviewer, or approver.' USING ERRCODE = 'P0001';
  END IF;

  SELECT * INTO v_req
  FROM public.org_access_requests
  WHERE id = p_request_id AND org_id = p_org_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Access request not found in organization.' USING ERRCODE = 'P0001';
  END IF;

  IF v_req.status <> 'pending' THEN
    RAISE EXCEPTION 'Access request has already been reviewed.' USING ERRCODE = 'P0001';
  END IF;

  IF v_req.user_id = p_reviewer_id THEN
    RAISE EXCEPTION 'Self-approval of access requests is prohibited.' USING ERRCODE = 'P0001';
  END IF;

  UPDATE public.org_access_requests
  SET status = p_decision,
      reviewed_by = p_reviewer_id,
      reviewed_at = NOW(),
      assigned_role = CASE WHEN p_decision = 'approved' THEN p_assigned_role ELSE NULL END,
      review_rationale = p_rationale
  WHERE id = p_request_id
  RETURNING * INTO v_req;

  IF p_decision = 'approved' THEN
    INSERT INTO public.memberships (org_id, user_id, role, status)
    VALUES (p_org_id, v_req.user_id, p_assigned_role, 'active')
    ON CONFLICT (org_id, user_id) DO UPDATE
      SET role = EXCLUDED.role,
          status = 'active'
    RETURNING * INTO v_mem;
  END IF;

  RETURN jsonb_build_object(
    'request', to_jsonb(v_req),
    'membership', CASE WHEN p_decision = 'approved' THEN to_jsonb(v_mem) ELSE NULL END
  );
END;
$$;

-- 3. Strictly revoke PUBLIC/anon/authenticated and grant ONLY to service_role
REVOKE ALL ON FUNCTION public.persist_validation_run_and_report_tx(JSONB, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.persist_validation_run_and_report_tx(JSONB, JSONB) TO service_role;

REVOKE ALL ON FUNCTION public.onboard_private_org_tx(UUID, TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.onboard_private_org_tx(UUID, TEXT, TEXT, TEXT, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.review_org_access_request_tx(UUID, UUID, UUID, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.review_org_access_request_tx(UUID, UUID, UUID, TEXT, TEXT, TEXT) TO service_role;

-- Ensure RLS helper is_active_org_member is not executable by anon or PUBLIC directly
REVOKE ALL ON FUNCTION public.is_active_org_member(UUID) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.is_active_org_member(UUID) TO authenticated, service_role;

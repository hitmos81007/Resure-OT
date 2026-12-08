# ReSure-OT | Backend Schema, API & Security Contract
Implementation plan, not applied database. Use explicit SQL migrations in `supabase/migrations/`, verify in disposable test environment first. UUID primary keys, timestamptz UTC, created_at defaults, FK constraints, indexes on ownership/status/time. `org_id` on every tenant-owned table; composite FK or equivalent integrity constraints prevent cross-org relationships. Never trust org_id or role supplied by client. Use server-derived identity and membership. Public demo separate scoped session, not a privileged global account.

## 1. Core relational schema
| Table | Key columns / constraints |
|---|---|
| organizations | id, name, slug unique, created_at |
| memberships | org_id, user_id FK auth.users, role enum engineer/reviewer/approver/admin, status; PK(org_id,user_id) |
| assets | id, org_id, label, adapter_type, runtime_version, connector_ref (secret ref only), model_id, status, last_checked_at; unique(org_id,label) |
| models | id, dataset_name, network_code, dataset_version, model_hash, manifest_json, license_ref, source_url; immutable version metadata |
| io_mappings | id, org_id, asset_id, version, mapping_json, mapping_hash, approval_state; unique(asset_id,version) |
| artifacts | id, org_id, asset_id, version_label, object_key unique, sha256, byte_size, format, source_kind, source_ref, uploader_id, state, metadata_json; unique(asset_id,version_label) or explicit version conflict policy |
| artifact_manifests | id, org_id, artifact_id, schema_version, manifest_bytes/object_key, manifest_hash, key_id, signature, purpose, created_at; immutable versioned records |
| trusted_keys | id/key_id, org_id or explicitly scoped platform demo, public_key, purpose, validity, revoked_at; never private key in DB |
| approvals | id, org_id, artifact_id, actor_id, action, rationale, policy_version, created_at; append-only; no self-approval |
| baselines | id, org_id, asset_id, artifact_id, manifest_id, mapping_id, status, approved_by, approved_at; partial unique active per asset; history retained |
| dependencies | id, org_id, artifact_id, kind, identifier, required_version, expected_hash, required boolean, metadata_json |
| policy_sets | id, org_id, model_id, version, rules_json, policy_hash, provenance, state; independent of candidate; approved immutable versions |
| scenarios | id, model_id, profile_ref, scenario_hash, input_bounds_json, assumptions_json, supported boolean; vetted definitions |
| incidents | id, org_id, asset_id, created_by, title, state, description, created_at |
| validation_runs | id, org_id or demo_session_id (exclusive), incident_id nullable, asset_id, artifact_id, baseline_id, policy_id, model_id, mapping_id, scenario_ids, parameters_json, input_hash, idempotency_key, status, decision nullable, started_at, finished_at, error_code, runtime_version, engine_versions; scoped unique idempotency |
| run_stages | id, run_id, stage_name, attempt, status, started_at, finished_at, result_json; unique(run_id,stage_name,attempt) |
| findings | id, run_id, check_id, severity, status, evidence_ref, observed_json, expected_json, message, remedy_code, remedy_text |
| trace_artifacts | id, run_id, object_key, sha256, mime_type, sample_count, schema_version, units_json, source_metadata |
| reports | id, run_id unique, report_hash, object_key, signature, key_id, schema_version, created_at; canonical report bytes immutable |
| recovery_decisions | id, org_id, run_id, reviewer_id, decision, rationale, created_at; records human decision only |
| audit_events | id, org_id or demo_session_id, seq, actor_id nullable, action, resource_type/id, outcome, correlation_id, metadata_json, prev_hash, event_hash, created_at; append-only application permissions |
| demo_sessions | id, token_hash, expires_at, request_count, active_jobs, state; server-only; no raw token persisted |

For initial sprint implement only needed tables and migrations; no pretend rows. Avoid premature massive schema. Use immutable artifact object keys such as `org/<uuid>/assets/<uuid>/artifacts/<uuid>/<sha256>.zip`; no overwrite. Private storage buckets `recovery-artifacts`, `validation-evidence`; public demo sample downloads explicitly curated and scoped. Tenant rows and object policies checked independently. Deletion/retention policy explicit; no raw user uploads in GitHub. For lab fixture catalog use separate read-only server registry of artifact hashes, not publicly editable DB flags.

## 2. API contract (versioned `/api/v1`)
| Method/path | Purpose |
|---|---|
| GET `/health` | Liveness only |
| GET `/health/ready` | Actual dependency readiness, unavailable states; redact internals |
| GET `/capabilities` | Verified feature availability with provenance/time |
| GET/POST `/assets` | List/create authorized lab assets |
| GET `/assets/{id}/status` | Real connector probe (admin-configured address) |
| GET `/models` | Verified model metadata and supported scenarios |
| POST `/models/{id}/solve` | Bounded benchmark solve; authenticated or demo quota; actual output |
| GET/POST `/assets/{id}/artifacts` | List or stream authorized artifact |
| GET `/artifacts/{id}` | Scoped metadata and trusted manifest status |
| GET `/artifacts/{id}/download` | Scoped download or short-lived signed storage URL |
| POST `/artifacts/{id}/inspect` | Integrity/completeness/format checks, no execution |
| POST `/artifacts/{id}/approve` | Reviewer approval, transactionally signed manifest and baseline promotion if requested |
| POST `/compare` | Scoped candidate/baseline semantic comparison |
| GET/POST `/incidents` | Incident management |
| POST `/runs` | Create scoped job with vetted candidate/scenario, idempotency key; returns 202 + run ID |
| GET `/runs/{id}` | Persisted state, stages, findings and decision |
| POST `/runs/{id}/cancel` | Scoped cancellation |
| GET `/runs/{id}/trace` | Bounded actual trace points or authorized artifact download |
| POST `/runs/{id}/ws-ticket` | Short-lived job-scoped WebSocket ticket |
| WS `/ws/runs/{id}` | Actual job events; auth and scope checked |
| GET `/runs/{id}/report` | Signed report metadata / download |
| POST `/runs/{id}/decision` | Authorized human decision only; server rejects failed mandatory checks |
| GET `/audit` | Authorized filtered audit history |
| POST `/demo/session` | Expiring session, per-session/IP rate limits |
| GET `/demo/catalog` | Vetted public artifact/scenario metadata |
| POST `/demo/integrity` | Bounded upload/hash against trusted sample reference; NEVER compile/run |
| POST `/demo/runs` | Only server allowlisted artifact IDs/hashes and bounded inputs |
| POST `/verify/report` | Bounded verification of signed bytes against trusted public key registry; no code execution |

Names are design contracts, implement incrementally. OpenAPI docs and shared frontend types must reflect actual routes. Errors: 401 unauth, 403 forbidden, 404 for inaccessible resource where suitable, 409 state/idempotency conflict, 413 size, 422 format/range, 429 quota, 503 dependency unavailable. Structured error `{code,message,correlation_id}`; no stack traces/secrets.

## 3. Auth, RLS and storage
Verify Supabase access JWT via supported JWKS/issuer/audience for project (or appropriate official verification for legacy key); reject expired/wrong issuer/audience, do not just decode. Membership checked server-side on all requests. RLS enabled and default deny for all tenant tables; `auth.uid()` membership functions carefully scoped and tested, security-definer only if needed with fixed search_path and grants. Restrict privileged worker/service keys to backend; service role bypasses RLS, so explicit scoped checks mandatory. Public demo uses separate session authorization, never service role in browser. Store no private signing key in browser/DB. CORS exact production/local allowed origins; no wildcard with credentials. CSRF protections where cookies used. Private bucket policies check membership and object ownership; short-lived downloads.

## 4. Job contract
Worker claims queued jobs atomically (`FOR UPDATE SKIP LOCKED` or verified equivalent), heartbeat/lease, one sandbox job per runtime, max runtime and resource quotas, cancellation, cleanup/reset. Persist stages and bounded traces. If worker crashes, mark inconclusive or requeue only if safe and idempotent; no stale PASS. Input hash includes artifact/baseline/model/mapping/policy/scenario/engine version and canonical parameters. Actual final report records run IDs, stage evidence, policy coverage, unknowns, result and signature. Repeat runs are distinct with identical inputs recorded. Report signing occurs after finalized evidence transaction; no signing of untrusted client report. Append audit event for decisions, key changes and approvals, prevent normal role updates/deletes. Hash chain only tamper-evident under stated trust, not proof against full privileged compromise.

## 5. Environment variables (examples, not secrets)
Frontend: `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, `VITE_API_BASE_URL`.
API/worker: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (or supported server secret key), `DATABASE_URL` (if direct DB used), `SUPABASE_JWT_ISSUER`, `SUPABASE_JWT_AUDIENCE`, `ALLOWED_ORIGINS`, `SIGNING_KEY_ID`, `SIGNING_PRIVATE_KEY_B64`, `OPENPLC_OPERATIONAL_URL`, `OPENPLC_SANDBOX_URL`, runtime auth credentials or secret references, `OPENPLC_CA_PATH` or verified trust configuration, `MODBUS_HOST`, `MODBUS_PORT`, `SIMBENCH_CODE`, `DEMO_ENABLED`, `DEMO_MAX_JOBS`, `JOB_TIMEOUT_SECONDS`.
Never commit `.env`, database URLs, JWTs, provider keys or private signing keys. Redact terminal/report outputs. Use separate local and deployed keys. Supabase publishable key is designed for browser use with RLS, not service role. Generate keys locally with secure library; do not ask user to paste secret into chat. Verify provider-specific env names in actual implementation.

## 6. Minimum security test matrix
Cross-org read/write/object access, missing/expired token, unauthorized approval and self-approval, stale signed backup, unknown signer, altered bytes, manifest asset replay, missing dependency, ZIP size/path/duplicate rejection, public execution denial, concurrent job limits, worker timeout, tampered report, audit permissions, no secrets in client bundle/GitHub. Capture real counts and logs. Direct API tests plus browser tests; do not infer RLS correctness from UI.

# ReSure-OT | Technical Requirements Document
Read PRD first. All versions, APIs and integration assumptions must be verified against the installed build. This is a specification, not completed code.

## 1. Locked stack
| Layer | Choice |
|---|---|
| Data / electrical physics | SimBench + pandapower |
| Controller | OpenPLC Runtime v4 + OpenPLC Editor v4, IEC 61131-3 Structured Text |
| Industrial I/O | Modbus TCP + PyModbus |
| Backend | Python + FastAPI, Pydantic, Python Cryptography |
| Frontend | React + TypeScript + Vite, Tailwind CSS, shadcn/ui, React Flow, Recharts |
| Persistence | Supabase PostgreSQL, Supabase Auth, private Supabase Storage, RLS/RBAC |
| Live status | WebSockets (authenticated), REST fallback for job status |
| Trust | SHA-256, Ed25519, canonical signed manifests, append-only audit evidence |
| Analysis | Structured parsing and semantic diff, deterministic Python policy engine |
| Isolation | Docker, private networks, fixed sandbox workers |
| Quality | Pytest, Playwright, TypeScript checks, lockfiles, GitHub |
| Deployment | Vercel frontend + Railway backend/worker where supported |

## 2. Repository convention
```
resure-ot/
  01_PRD.md ... 06_Implementation_Plan.md
  README.md                 # generated during first sprint
  .gitignore
  .env.example              # placeholders, never secrets
  apps/web/                 # Vite, React
  services/api/              # FastAPI routes/auth/job API
  services/worker/           # queue, policy, cryptography, reports
  services/ot_bridge/        # OpenPLC REST / Modbus adapter and model coupling
  lab/                       # compose, network definition, policies, vetted PLC projects
  lab/artifacts/             # small licensed/self-authored test ZIPs only
  lab/scenarios/             # pinned profile slices and controlled test definitions
  supabase/migrations/       # explicit numbered migrations, seed lab metadata
  shared/contracts/          # typed API shapes / schema version
  scripts/                   # smoke tests, preflight, verify report, dataset manifest
  tests/                     # integration and security tests
  reports/                   # sanitized sprint reports and actual test evidence
```
Keep dataset caches, generated builds, runtime credentials and raw logs outside public git. Retain permitted source programs and reproducibility metadata. Pin versions after a compatibility smoke test, not arbitrary unverified dependencies.

## 3. Architecture and trust boundaries
Operational lab: actual OpenPLC v4 running approved ST program; pandapower network uses SimBench topology and time series. Private Modbus bridge passes simulated measurements and receives actual controller outputs. ReSure-OT adapter collects authorized project/deployment artifacts via supported editor export or verified REST workflow, not via Modbus. Approved baseline is independently signed outside runtime. Recovery sandbox: separate OpenPLC instance, separate model copy and I/O, no control path to operational instance. API schedules fixed workers; results are persisted and streamed to UI. Security decisions are deterministic, fail closed.

No raw Modbus, PLC REST, compiler or Docker socket exposed publicly. No host mounts, privileged flags, unrestricted code execution, production credentials or shared writable workspaces for recovery execution. A public API must never start arbitrary containers or run user-submitted native code. Fixed pre-vetted artifacts only; uploads allowed for bounded non-executing hash/manifest inspection. Fixed worker serializes sandbox access and resets per job. Use network allowlists, quotas, memory/CPU/time ceilings and explicit sandbox reset; if isolation cannot be demonstrated, disable remote execution rather than claim it works. Treat compiler and ZIP input as untrusted, even if only used internally. Do not expose runtime logs containing secrets.

## 4. OpenPLC v4 integration gate
Upstream docs describe an editor-generated ZIP (`program.zip`) containing generated sources, authenticated HTTPS upload and compilation status, runtime control and monitoring. Exact endpoints and auth payloads are version-dependent. Read the installed release documentation/source before coding. Record release/commit, container digest, REST methods, auth, TLS CA/fingerprint setup, I/O mapping and observed responses (redacted). Do not blindly use v3 endpoints, generic ST ZIPs or assume runtime exports source. Use Editor v4 for actual source project, compile/export/deploy; preserve exact uploaded bytes and source reference in vault. If export is unavailable, capture from authorized controlled upload workflow and mark provenance accordingly. Human may need to install editor, create/export project and approve credentials. Never substitute a fake runtime.

Minimum gate: real runtime healthy; actual editor artifact accepted; compile succeeds; start succeeds; read actual I/O; stop/reset sandbox; second independent runtime verified. Modbus plugin support and register mappings must be measured, with documented address base, types, scaling and update latency. Use only authorized lab read/write I/O required for co-simulation. Respect runtime cycle timing; do not claim hard real-time synchronization.

## 5. SimBench + pandapower
Install SimBench and pandapower in isolated Python env (start with Python 3.12 if package compatibility passes). SimBench package includes benchmark networks and profiles. Choose a small supported LV/MV case using `simbench.collect_all_simbench_codes()` if available in installed version, then `simbench.get_simbench_net(code)`; inspect actual API and `net.profiles`. Candidate code to verify: `1-LV-rural1--0-sw`; do not hardcode unverified code as a success. Verify load-flow convergence using `pandapower.runpp(net)` and report actual buses, branches and profile availability. If bundled data unavailable, download only from official dataset page, verify license, integrity and paths, log provenance. No mandatory manual download if package works. Freeze exact network ID, package versions, input profile slice and hashes. Derive normal/peak time slices from actual profile data; label any controlled test perturbation. Retain model and scenario metadata. No fake "hospital" labels unless a documented lab mapping is clearly described.

## 6. Co-simulation method
1. Initialize a clean network copy and known lab controller state. Bind supported measurements/output channels explicitly to asset IDs, types and units.
2. Apply benchmark load/generation profile for time step. Solve power flow. If unsolved or data nonfinite, return inconclusive unless a defined independent policy specifically detects a known invalid state.
3. Map measured virtual inputs to PLC via PyModbus; wait for bounded observable controller update, record actual output values and timestamps. Verify mapping with integration tests; avoid stale values.
4. Apply only modeled supervisory output changes to virtual network, solve again, record voltage/loading/connected load and controller response. Iterate at discrete steps with timeouts and bounded convergence. Capture before/after values, solver status, program hash and scenario metadata.
5. Independent policy evaluates required invariants, not a candidate's self-reported PASS. Compare candidate and approved baseline under identical initial state, profiles and policy version. Any unsupported behavior is inconclusive.

Use a narrow supervisory use case such as approved load-management behavior under benchmark operating profiles, with rules documented and reviewed as lab assumptions. pandapower steady-state power flow does not validate electrical transients, protective relay timing, electromagnetic dynamics or full plant safety. Never present an assumed threshold as a real utility setting. Avoid production-specific control logic or real grid attack instructions. Record units (kW/MW, kV, per-unit, percentages) and prevent silent scaling mistakes.

## 7. Artifact and decision pipeline
Bounded streaming upload -> archive metadata safety checks -> exact bytes hash -> signed manifest verification with trusted key registry -> asset/baseline/version/dependency checks -> structured parser/diff -> eligibility decision -> isolated compile/run (vetted lab artifacts only) -> co-simulation -> policy findings -> signed report -> human review. Signed lab artifact provenance and engineering approval are distinct. Authenticated-but-unsafe candidate may be evaluated in controlled test-only path with an independent policy; it must never be promoted based solely on signature. Mandatory integrity failure stops execution. Maintain `PASS_DEFINED_CHECKS`, `REJECT`, `REVIEW_REQUIRED`, `INCONCLUSIVE`; no pass on timeout or missing evidence.

Crypto: use SHA-256 over exact bytes and canonical UTF-8 JSON manifest (sorted keys, fixed separators, schema version, no ambiguous floats; use explicit decimal strings for measurements where signed). Ed25519 keys held server-side outside repository, key IDs and trusted public keys versioned; distinguish revocation/unknown signer. Sign digest plus bound asset/version/approval/policy/dependency metadata; separate approval, artifact and report contexts to prevent replay. Do not let client or candidate select trusted keys. Verify signature with trusted public key and digest with constant-time comparison where appropriate. Store final report bytes and signature; provide standalone verification script using trusted public key. Hash cannot establish original truth without trusted reference; app-layer audit chain not immutable against privileged DB admins, external anchoring a later improvement.

Archive validation: max upload 10 MiB initially (configurable), max entries 200, max expanded 50 MiB, no absolute/traversal paths, symlink/device entries, nested archives or duplicate normalized paths, reject unsafe/unsupported artifacts. For public judge, no extraction/execution of arbitrary uploads; bounded inspection only. Record detected missing files via expected manifest; parser supports declared ST/config subset, mark unknown syntax rather than pretending full semantic equivalence.

## 8. Data and API
See `05_Backend_Schema.md`. Job lifecycle queued/running/complete/failed/canceled, stages separately recorded; final decision independent. Idempotency and bounded jobs, per-session ownership. WebSocket auth via short-lived scoped ticket obtained through authenticated API (avoid long-lived JWT in URLs/logs); reconnect with REST status, ownership check. Job timeout and cleanup; restart marks abandoned runs inconclusive. No fake streaming. Structured logs with correlation ID, no secrets. Use typed schemas across API/frontend.

## 9. Deployment topology
Vercel serves static Vite web app, never PLC or Python worker. Railway target hosts FastAPI public HTTPS endpoint plus private worker and private runtime services (verify compatible image, ports, resource/time limits and private networking); no nested Docker requirement or Docker socket. Local Docker Compose proves isolated lab first. Deploy fixed pre-vetted runtime services, not arbitrary dynamic containers. Hosted runtime compatibility is unverified; if blocked, deploy honest API/cryptography/benchmark functionality, show lab execution status and actual local evidence separately, retain stable web URL. Do not silently replace runtime with mock. If provider cannot meet isolation, remote simulation must remain disabled pending a compatible private Linux host; request user decision before changing hosting plan or incurring cost.

## 10. Verification and references
Tests: cryptographic tamper, wrong asset/signer, revoked key, stale version, missing files, archive limit, auth/RLS cross-tenant, duplicate jobs, timeout/no data, unsupported format, actual runtime compile/start/read/stop, repeatable profile run, baseline vs vetted candidate, signed report verification, public no-arbitrary-execution path and browser E2E. Preserve observed commands, exit codes, versions and sanitized logs. No skipping failures or fabricating results.

Official reference links (checked for relevant capabilities; exact local runtime still unverified):
- OpenPLC runtime: https://github.com/Autonomy-Logic/openplc-runtime
- OpenPLC API: https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/API.md
- Compilation: https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/COMPILATION_FLOW.md
- Docker: https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/DOCKER.md
- Editor integration: https://github.com/Autonomy-Logic/openplc-runtime/blob/main/docs/EDITOR_INTEGRATION.md
- Editor/product downloads: https://autonomylogic.com/
- SimBench: https://simbench.de/en/download/datasets/ ; https://simbench.readthedocs.io/en/stable/networks.html ; https://simbench.readthedocs.io/en/stable/profiles.html
- pandapower: https://www.pandapower.org/
- NIST OT backup guidance: https://csrc.nist.gov/pubs/sp/1339/final ; https://csrc.nist.gov/pubs/sp/800/82/r3/final
- CEA regulations: https://cea.nic.in/regulations-category/453c606b-9cf8-4da4-a9a8-656c9aa16c8f?lang=en
- Railway private networking: https://docs.railway.com/networking/private-networking ; https://railway.com/guides/docker-compose
- Vercel Vite: https://vercel.com/docs/frameworks/frontend/vite
- Supabase: https://supabase.com/docs/guides/auth ; https://supabase.com/docs/guides/database/postgres/row-level-security

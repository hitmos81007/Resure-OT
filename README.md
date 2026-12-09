# ReSure-OT

**Industrial Cyber-Physical Recovery Assurance Platform**  
*Don't just restore. Restore with confidence.*

> **Notice:** Controlled benchmark lab — not connected to a production grid.

## Capability Matrix (Sprint S0.1)

| Capability | Status | Scope & Notes |
|---|---|---|
| FastAPI Health, Readiness & Capabilities | **Implemented & Verified** | Distinguishes `api_status` from `recovery_readiness: partial_foundation_only`. |
| SimBench + `pandapower` AC Power Flow | **Implemented & Verified** | `1-LV-rural1--0-sw` (15 buses, 13 lines); weighted peak profile, bounded scaling, deterministic `model_fingerprint` and `result_hash`. |
| SHA-256 + Ed25519 Non-Executing Verifier | **Implemented & Verified** | Bounded ZIP safety (`<=10 MiB`, `<=200` entries, no traversal/symlinks/nested archives), persistent `SIGNING_PRIVATE_KEY_B64` in hosted envs. |
| React + TypeScript + Vite UI | **Implemented & Verified** | Wired to live API endpoints with `AbortController` timeouts and stale-result clearing. |
| OpenPLC Runtime v4 Docker Lab | **Local Docker Verified** | `v4.4.0` (`sha256:b9f9ba...`) verified locally; isolated `resure-op-net` & `resure-sandbox-net` (`internal: true`). Editor v4 program & Modbus loop in **Sprint S1**. |
| Supabase Auth, RLS & Artifact Vault | **Planned (Sprint S2)** | Initial SQL migration in `supabase/migrations/0001_initial_foundation.sql`; not yet applied or wired to API auth. |
| Job Queue, Policy Engine & Signed Reports | **Planned (Sprint S3)** | Scheduled after S1 co-simulation and S2 vault. |

## Environment Variables (Railway & Vercel)

### Railway Backend (`services/api/Dockerfile`)
- `ENVIRONMENT=production`
- `REQUIRE_PERSISTENT_SIGNING_KEY=true`
- `SIGNING_KEY_ID=resure-ot-lab-key-1`
- `SIGNING_PRIVATE_KEY_B64=<32-byte raw Ed25519 private key in base64>` (generate locally; never commit)
- `ALLOWED_ORIGINS=https://<your-vercel-domain>.vercel.app`
- `DEMO_ENABLED=true`
- `RATE_LIMIT_REQUESTS_PER_MINUTE=30`
- `MAX_CONCURRENT_SOLVES=2`
- `SOLVE_TIMEOUT_SECONDS=15.0`

### Vercel Frontend (`apps/web`)
- `VITE_API_BASE_URL=https://<your-railway-domain>.up.railway.app`

> **Security:** Never expose OpenPLC REST (`8443`/`8444`) or Modbus TCP (`502`/`503`) ports publicly.

## Local Quickstart

```bash
# Backend
uv sync --frozen --extra dev
uv run uvicorn services.api.main:app --reload --port 8000

# Frontend
cd apps/web
npm install
npm run dev
```

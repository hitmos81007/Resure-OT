# ReSure-OT — Cyber-Physical OT Backup & Recovery Assurance Platform

ReSure-OT verifies the cryptographic provenance, completeness, semantic configuration changes, and cyber-physical grid behaviour of OpenPLC v4 control backups against SimBench/pandapower benchmark models before authorized human recovery approval.

> **Laboratory Scope Notice:** ReSure-OT is a controlled cyber-physical laboratory platform using SimBench `1-LV-rural1--0-sw` steady-state AC power flow and OpenPLC Runtime v4.4.0. It does not certify production grid protection, transient stability, or universal PLC hardware compatibility, and never autonomously restores industrial equipment.

## Live Deployments & Repository
- **Frontend (Vercel):** https://web-wxmu.vercel.app
- **Backend API (Railway):** https://resure-ot-production.up.railway.app
- **Repository:** https://github.com/hitmos81007/Resure-OT

## Architecture
- **Frontend (`apps/web/`):** React 19, TypeScript, Vite, Tailwind CSS, React Flow (`@xyflow/react`), Recharts, Supabase Auth JS.
- **Backend API (`services/api/`):** FastAPI, Pydantic v2, Ed25519/SHA-256 (`cryptography`), PyJWT JWKS verification, Supabase PostgREST + Private Storage (`recovery-artifacts`).
- **OT Bridge (`services/ot_bridge/`):** OpenPLC Runtime v4 REST adapter + PyModbus TCP client (`OPENPLC_MODBUS_HOST`, `OPENPLC_MODBUS_PORT`, `OPENPLC_MODBUS_MW_BASE`).
- **Assurance & Policy Engine (`services/worker/`):** Non-executing OpenPLC v4 bundle inspection, ST/I/O semantic diffing, gated OpenPLC + SimBench closed-loop co-simulation, independent safety policies (`[0.94, 1.06]` pu voltage, `<= 85%` line loading, oscillation & telemetry freshness checks), and signed Ed25519 assurance reports.
- **Database (`supabase/migrations/0001`–`0006`):** Multi-tenant PostgreSQL schema with Row-Level Security (RLS) on all tenant tables and `service_role`-only `SECURITY DEFINER` transactional RPCs.

## Local Setup & Verification
### 1. Backend
```bash
uv sync --frozen
uv run uvicorn services.api.main:app --host 127.0.0.1 --port 8000
uv run pytest -v
```

### 2. Frontend
```bash
npm --prefix apps/web ci
npm --prefix apps/web run build
npm --prefix apps/web run dev
```

### 3. Isolated OpenPLC v4 Laboratory (Docker)
```bash
docker compose -f lab/docker-compose.yml up -d
uv run python -m scripts.verify_openplc_cosim
uv run python -m scripts.verify_s5_adversarial_live
```

## Demonstration Workflow
1. **Public Laboratory Demo** (`Explore Public Laboratory Demo` on landing page):
   - Verify an approved sample OpenPLC v4 bundle (`PASS_DEFINED_CHECKS`) or test 1-byte tampered rejection (`REJECT`).
   - Run SimBench `1-LV-rural1--0-sw` AC load-flow calculations across `baseline`, `peak_demand`, and `reduced_generation` with bus voltage charts and interactive React Flow topology.
   - Inspect recorded local OpenPLC safe (`RECOMMENDED`) and `450%` overload unsafe (`REJECTED`) evidence when hosted OpenPLC is unprovisioned.
2. **Authenticated Operator Workspace**:
   - Sign up (create a private laboratory organization or request access to an existing one), register assets, upload OpenPLC v4 `.zip` bundles, compare against active baselines, execute closed-loop assurance runs, inspect/verify/download Ed25519-signed reports, and record non-autonomous human recovery decisions.

## Hosted OpenPLC Options
1. **Dedicated Privately Networked Runner (Recommended):** Deploy the pinned OpenPLC v4.4.0 container on a Railway private network (`openplc-sandbox.railway.internal`, no public ingress/egress), serialized via backend job locking and `ALLOWLISTED_LAB_SHA256S`. Estimated cost: **\$5–\$15/month**.
2. **Local Docker Lab via Outbound-Only Job Relay:** Keep OpenPLC in local Docker and have a local worker poll an authenticated HTTPS job queue on Railway (outbound TLS only; no inbound ports opened). Cost: **\$0 cloud runner**, dependent on local workstation uptime.

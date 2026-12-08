# ReSure-OT

**Industrial Cyber-Physical Recovery Assurance Platform**  
*Don't just restore. Restore with confidence.*

> **Notice:** Controlled benchmark lab — not connected to a production grid.

## Architecture & Scope

ReSure-OT evaluates industrial control recovery artifacts before reconnection by combining:
1. **Cryptographic & Structural Verification**: SHA-256 exact-byte hashing, Ed25519 canonical signed manifests, archive safety bounds, and dependency/diff inspection.
2. **Isolated Controller Execution**: OpenPLC Runtime v4 (IEC 61131-3 Structured Text) in isolated lab containers.
3. **Cyber-Physical Co-Simulation**: SimBench benchmark distribution networks solved with `pandapower` coupled over Modbus TCP (`PyModbus`), evaluated by an independent Python policy engine.

## Repository Layout

```
resure-ot/
  01_PRD.md ... 06_Implementation_Plan.md   # Authoritative specs
  apps/web/                                 # Vite + React + TypeScript + Tailwind frontend
  services/api/                             # FastAPI backend (health, capabilities, model, crypto)
  services/worker/                          # Async job worker, policy engine, report signing
  services/ot_bridge/                       # OpenPLC REST & Modbus TCP / pandapower bridge
  lab/                                      # Docker Compose, vetted PLC artifacts, scenarios
  supabase/migrations/                      # PostgreSQL schema & RLS migrations
  shared/contracts/                         # Shared API schema definitions
  scripts/                                  # Preflight, smoke tests, report verification
  tests/                                    # Integration & security tests
  reports/                                  # Sprint verification reports
```

## Quickstart (Local Development)

### Backend (`services/api`)
Requires Python 3.12+ and `uv`.
```bash
uv sync
uv run uvicorn services.api.main:app --reload --port 8000
```

### Frontend (`apps/web`)
Requires Node.js LTS.
```bash
cd apps/web
npm install
npm run dev
```

## Current Status (Sprint S0)
See `reports/S00_report.md` for verified capabilities, open blockers, test results, and deployment URLs.

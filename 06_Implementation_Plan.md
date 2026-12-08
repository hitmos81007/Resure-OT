# ReSure-OT | 60-hour Implementation Plan & Antigravity Prompt Runbook
**Open this first for execution.** All six documents are authoritative. No code has been built by this starter pack. Keep scope fixed; updates to architecture require explicit user approval. Hours are focused engineering effort, not wall-clock promise. First 8 hours before PPT submission; finish remaining 52 before Round 1 deadline stated by user, target Dec 14 evening where feasible. No release tags or organizer-confirmation steps.

## 1. User prerequisites (start now, in parallel where possible)
| Item | User action | Blocks |
|---|---|---|
| Antigravity | Extract ZIP to local folder, open folder as workspace, allow terminal commands you understand | All development |
| Git/GitHub | Install Git, sign in, create empty `ReSure-OT` repo or allow Antigravity to create via authenticated GitHub CLI; set public/private as desired, public link for judges only after secret scan | Push/repo link |
| Docker Desktop / WSL2 | On Windows, enable virtualization/WSL2 and install Docker Desktop Linux containers; start it; verify `docker version` and `docker compose version` | Actual OpenPLC lab |
| OpenPLC Editor v4 | Install from official Autonomy Logic distribution; be ready for GUI export or license/account prompts if required; do not buy without approval | Actual editor-generated program artifacts |
| Python / uv | Python 3.12 + uv (reuse prior install if present), verify compatibility with SimBench/pandapower; agent pins compatible env | API/model |
| Node.js | Supported Node LTS satisfying current Vite requirements (verify installed engine range), npm | Frontend |
| Supabase | Create dedicated project; get project URL, publishable key, server secret/service role key and DB URL only if needed; add through local `.env`/provider secrets | Auth, DB, vault |
| Vercel | Sign in, connect GitHub, create project with `apps/web` root; use stable production URL | PPT demo URL |
| Railway | Sign in, create project if needed; review billing/limits, approve only necessary deployments/costs; configure backend and private runtime services as supported | Hosted backend/runtime |
| Network/disk | Stable internet, sufficient RAM/disk for Docker builds/data; check actual free space. Keep laptop on for local tests only | Integrations |

Links: https://git-scm.com/downloads ; https://docs.docker.com/desktop/setup/install/windows-install/ ; https://autonomylogic.com/ ; https://docs.astral.sh/uv/getting-started/installation/ ; https://nodejs.org/ ; https://supabase.com/dashboard ; https://vercel.com/ ; https://railway.com/ . Never send private keys/passwords into chat, repository or frontend. Agent can scaffold `.env.example`; user sets secrets privately. Do not use real utility files or credentials.

**SimBench manual download? Normally no.** Install `simbench` and `pandapower` into the project Python environment, verify a supported network with `get_simbench_net`, inspect its profile data, and run `runpp`. Package includes dataset. If package data missing, use https://simbench.de/en/download/datasets/ (record version/license/checksum; no unofficial source). OpenPLC uses actual editor artifacts, not supplied by SimBench. Antigravity should generate a safe lab program/project through verified Editor v4 workflow; GUI steps may need you. Download only official images, verify digest/version. Check prerequisites before full installation; parallel independent downloads when sensible, no repeated failed installs.

## 2. Time allocation and gates
| Sprint | Cumulative hours | Focus | Required gate |
|---|---:|---|---|
| S0 | 0–8 | Technical foundation + initial deployment | Repo, real model/crypto API functionality and public truthful UI; OpenPLC feasibility evidence or explicit blocker |
| S1 | 8–18 | Real OpenPLC + SimBench co-simulation | Actual artifact compiled/executed and observable closed loop; isolated second runtime |
| S2 | 18–28 | Secure vault, auth, approvals, comparison | Exact artifact round-trip, trusted manifests, RLS and diff/completeness tests |
| S3 | 28–40 | Recovery assurance engine | Real candidate execution, independent policy, alternative selection, signed report |
| S4 | 40–50 | Full frontend and judge workflow | Actual API-driven views, independent demo and bounded inputs, no fabricated statuses |
| S5 | 50–56 | Test/evidence hardening | Reproducible holdout suite, security checks, measured results, isolation review |
| S6 | 56–60 | Final deployment and presentation proof | Stable URL verified externally, README, report, screenshots/video, remaining limitations |

Critical path: OpenPLC artifact -> actual I/O -> co-simulation -> secure isolated recovery -> judge workflow. If S0 deployment time is tight, prioritize one real function and accessible web/backend rather than full UI. If S1 fails, no pretend replacement; isolate blocker, use supported version/authorized export, or request user action. Defer readiness scheduling, decorative UI and advanced ranking before cutting core verification. Budget overrun report required; no silent omissions.

## 3. Global execution protocol for every Antigravity prompt
Copy this protocol with each sprint prompt (or instruct Antigravity to read this file and apply it). Inspect existing files, Git status and prior reports; do not reinitialize or delete working code. Read all six docs. Plan small verifiable substeps. Use actual terminal commands and capture exit codes. Keep changes scoped, pin dependencies, no secret leakage, no live infrastructure. Run tests as code changes; do not claim completion from generated code alone.

### Blocker/time control
- Before install/build/deploy check current versions, disk, network, running services, port conflicts and existing caches. Reuse healthy setup; do not reinstall blindly. Run independent tasks in parallel only where safe. Prefer deterministic CLI, lockfiles and official docs.
- Bound ordinary terminal commands to ~2–3 minutes, dependency installs/builds to ~10 minutes with visible logs/heartbeats (longer only if progressing and justified). On Windows use PowerShell process wait/timeout or tool timeout; on Linux use `timeout` where available. Never kill unrelated user processes. Log command, elapsed time, exit code and last relevant sanitized output. Avoid silent endless polling.
- If stuck for 5 minutes without progress, inspect logs, process state, dependency/network/permissions. Try one evidence-based fix, then one alternative supported path; stop repeating identical commands. If >15 minutes on one blocker, record cause, impact, attempted fixes, specific user action and proceed with independent tasks. Critical gate remains blocked until actually resolved; no fake PASS. These are working thresholds, not guaranteed completion.
- If a command requires GUI, login, credentials, billing, device permissions or a user approval, surface immediately in **Your action required** with exact steps and blocked task. Do not wait in terminal or automate around authentication. Never run unreviewed remote scripts with elevated privileges. Never expose ports, credentials or disable TLS/security just to unblock.
- Use meaningful commits after verified milestones; push when Git authenticated. No release tags. Before push, scan secrets, review diff, include tests/docs; do not force push or commit generated caches. Record branch/commit SHA and actual repo URL in report. If push not authorized, report exact command needed.

### End-of-sprint report (mandatory, `reports/SXX_report.md`)
```
Sprint / actual elapsed effort / timestamp:
Goal and scope:
Git branch, commit SHA(s), push status, repository URL:
1. Completed & runtime-verified (command, observed result, evidence path):
2. Implemented but not runtime-verified:
3. Pending / deferred with reason:
4. Test results (commands, pass/fail/skip counts, exit codes):
5. Integration evidence (versions, actual API/PLC/model outputs, trace/report hashes):
6. Blockers (elapsed, root cause, fixes attempted, remaining impact):
7. Security review (secret scan, auth/isolation, residual risks):
8. Deployment (actual URLs, health, external browser check, current capabilities):
9. YOUR ACTION REQUIRED (step-by-step, what it blocks; NONE if genuinely none):
10. MANUAL VERIFICATION FOR MOHIT (URLs, exact actions, expected actual evidence):
11. Next sprint recommendations and estimated remaining effort:
```
Do not place credentials, access tokens, internal PLC addresses or personal data in reports. Include observed failures and test exclusions. User pastes report in chat; assistant reviews against repository when accessible, checks commits/files/tests, requests manual frontend/backend checks only as needed, then issues next prompt. Do not automatically start next sprint without review. Manual user actions distinct from agent tasks.

## 4. Copy-paste prompts (execute sequentially after review)
### S0 — First 8 hours / bootstrap + early deployed foundation
```text
Act as senior full-stack and OT-security engineer for ReSure-OT. Read 01_PRD.md through 06_Implementation_Plan.md. Apply global execution protocol and report template. Build S0 only; no fake integrations or unapproved stack changes. Inspect existing workspace/tool versions first. Use 8h effort cap and reserve final 60–90 min for actual deployment/docs. 0–1h: git/monorepo, .gitignore/.env.example, preflight, dependency versions and README. 1–3h: actual OpenPLC v4 Docker runtime smoke and editor-generated artifact workflow; verify REST auth, compilation, I/O and document GUI requirements. If blocked after bounded diagnostics, immediately report user action and continue independent work. 3–4.5h: SimBench + pandapower import a supported small network, run actual power flow and capture provenance and calculated outputs; implement basic bridge spike only if runtime verified. 4.5–6h: FastAPI health/readiness/capabilities, bounded signed sample integrity check with real Ed25519+SHA256, actual model endpoint; minimal Supabase migration/auth if available. 6–7h: Vite React interface wired to actual health/model/integrity endpoints, truthful status for pending features; no hardcoded outcomes. 7–8h: deploy backend on Railway if supported, Vercel frontend with public backend URL, test external URL, CORS, secret scan, build and smoke tests. Commit/push meaningful milestones. If runtime not ready for hosted deployment, expose actual supported API features only and mark runtime unavailable; do not simulate its success. Do not expose PLC endpoints. Create reports/S00_report.md with actual commands/results, blocker timing, user prerequisites, repo and deployment links, manual browser steps, and completed vs pending capabilities. Stop after report; await review.
```
### S1 — Hours 8–18 / industrial integration
```text
Read six source-of-truth docs and S00_report. Apply global protocol; fix critical unresolved S0 integration blockers first, no silent changes. Pin actual OpenPLC Runtime v4 image/version, editor-generated program ZIP, verified authenticated REST and Modbus I/O mapping. Require actual compilation/start/read/stop and separate sandbox runtime; no fabricated artifacts. Import selected SimBench network and real profile slices, hash metadata, build PyModbus bridge and pandapower discrete closed loop; actual PLC outputs affect virtual model, calculate and record traces. Use one narrow supervisory lab use case, explicit units and independent assumed lab policies; do not claim transient/protection certification. Test baseline replay, peak profile, reset and timeout/nonconvergence behavior; validate I/O with observed data. Keep runtime private and credentials isolated. Add tests, actual evidence files, meaningful commits/push. Time cap 10h; report blocker attempts and user actions. Produce reports/S01_report.md, stop for review.
```
### S2 — Hours 18–28 / security data plane
```text
Read docs and previous reports, apply global protocol. Implement scoped Supabase migrations, auth verification, RBAC/RLS, private storage and artifact capture from authorized editor export/controlled upload. Exact bytes hash, signed canonical manifest, trusted key registry, independent review and baseline version history, audit events. Support archive bounds/validation, completeness/dependencies and structured ST/config comparison for verified subset; unknown formats are inconclusive. Test tamper, wrong asset/signer, missing files, stale versions, self-approval, cross-tenant access, storage policies and secret handling. Provide actual API endpoints and minimal UI hooks; no production control. Commit/push, report real tests and user setup blockers in reports/S02_report.md. 10h cap; stop after report.
```
### S3 — Hours 28–40 / core recovery engine
```text
Read six docs and previous reports, apply global protocol. Implement real job orchestration, scoped idempotency, private fixed sandbox, allowlisted lab artifacts, no arbitrary public code. Run integrity/compatibility/completeness checks before eligible actual OpenPLC isolated execution; use actual SimBench/pandapower co-simulation and independent policy across supported scenarios. Preserve baseline vs candidate under identical conditions, actual stage events, findings and trace hashes. Implement evidence-grounded remedies, alternative candidate ranking only after mandatory checks, canonical signed report and standalone verifier. Demonstrate approved, tampered, stale, missing dependency and authentic-but-unsafe vetted lab candidate; distinguish lab signer from approval. No PASS on timeout/missing data. Automated tests and real integration evidence, secret scan, commit/push. 12h cap; report limits, failures and user actions in reports/S03_report.md; stop for review.
```
### S4 — Hours 40–50 / product frontend and judge mode
```text
Read docs/reports, apply global protocol. Build actual API-driven React/Tailwind/shadcn operator workspace, vault, diff, readiness, incident, recovery lab, stage timeline, React Flow benchmark topology, Recharts actual traces, findings/remedies and signed reports. Public demo uses expiring scoped sessions, quotas, allowlisted vetted artifacts and bounded scenarios; integrity upload does not execute. No fake live status or chart data. Implement loading/error/empty/inconclusive states, WebSocket auth plus REST fallback, role access and responsive accessibility. Playwright verify real workflow and unavailable/unauthorized paths; run npm build/lint/typecheck and API tests. Deploy same stable URLs if safe, commit/push. 10h cap; reports/S04_report.md with screenshots from running UI and exact manual judge steps; stop.
```
### S5 — Hours 50–56 / verification and hardening
```text
Read docs/reports, apply global protocol. Build reproducible labeled lab suite with holdout inputs; cover integrity, stale, missing, unknown signer, supported operational failure, benign case, wrong asset, auth/RLS, archive bounds, quotas, cancellation, timeout, tampered reports, sandbox isolation and public execution denial. Execute actual OpenPLC+model integration tests, compare traces under identical conditions, report observed detection/false rejection counts, latency and coverage with denominators; no fabricated metrics or false production claims. Review secrets, logs, dependencies, resource limits, model assumptions, trust boundaries. Fix critical issues first, rerun tests, commit/push. 6h cap. reports/S05_report.md with actual evidence and remaining limitations; stop.
```
### S6 — Hours 56–60 / final deployment and proof
```text
Read docs/reports, apply global protocol. Verify stable Vercel frontend and Railway HTTPS API, private runtime services and worker isolation. If hosted runtime unavailable, explicitly mark affected functionality and present actual local evidence; do not fake. Verify external browser judge workflow, health, CORS, real run/report, repo README and reproduction commands. Capture actual screenshots, measured test summary, source attribution, 60–90 sec demo sequence (record only if feasible), clean repository and latest meaningful commit/push. No release tags. README distinguishes real software, benchmark physical process, lab fixtures and future production work. Prepare PPT-ready facts only from evidence. 4h cap, reports/S06_report.md with final URL/commit/test results, blockers and manual user checklist. Stop. No claim of actual power-grid deployment.
```

## 5. Review checklist for assistant and user
For each report: inspect git commit and actual diff if repo is accessible; check implementation vs six docs, evidence/logs, tests and security; identify missing user actions; distinguish claimed/verified; ask only for essential manual checks. For S0 public URL, open in private browser, exercise actual signed sample check and model result, confirm readiness states. For S1 verify actual runtime output and trace. For S2 validate isolated roles/storage. For S3 test signed valid but failing operational case and report verification. For S4–S6 repeat judge path externally. Report any mismatch; issue next prompt only after reviewing blockers. A report is evidence, not independent proof; use repo and observed behavior where possible.

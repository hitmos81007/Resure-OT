# ReSure-OT | UI/UX Design Brief
## 1. Design goal
A credible industrial cybersecurity workstation, not a sci-fi dashboard or power-grid game. Design for engineers under recovery pressure and judges who need to grasp the security problem in 30 seconds. Desktop-first, responsive on mobile, accessible keyboard navigation.

Visual identity: dark navy/slate workspace (`#0B111B`, `#141F2E`, `#263547`), light text (`#E2E8F0`), muted (`#94A3B8`), teal (`#54D9BB`) for verified status, amber (`#E8B35A`) for review, red (`#FF7777`) for failure. Use subtle borders, no excessive gradients/glow. Neutral background with restrained color; status always has text/icon as well as color. Modern sans-serif; monospaced hash/version snippets. shadcn/ui primitives, Tailwind, consistent 8px spacing. No stock imagery needed. Avoid making unverified data appear live.

## 2. Layout
Top header: wordmark, lab environment badge, data freshness and auth/session state. Left navigation: Overview, Assets, Recovery Vault, Compare, Incidents, Validation, Reports, Audit. Main workspace with descriptive page title, context/breadcrumb, primary action. Right detail drawer for evidence and explanations. Responsive nav collapse. Persistent notice: "Controlled benchmark lab — not connected to a production grid." Public landing has clear Try demo and repository links, not false metrics.

## 3. Screen specifications
| Screen | Required contents and interactions |
|---|---|
| Landing | One-sentence product, problem/recovery workflow, real vs simulated boundary, build status from API/verified metadata, demo and repository links |
| Overview | Asset connectivity, latest validated backup, readiness checks, actual jobs, evidence freshness; empty/error states; no invented counts |
| Assets | Runtime source/version, connector status, SimBench model ID, actual I/O mapping, last checked time, approved baseline. No public runtime credentials/addresses |
| Network | React Flow nodes/edges generated from actual supported benchmark topology; selected controllable assets labeled. Recharts values from recorded model trace; solver status, units and time step. Do not invent live gauges |
| Vault | Versions, actual hashes, signer trust, approval state, file size, provenance, download authorized artifact; filters. Separate signature and engineering approval badges |
| Compare | Side-by-side supported ST/config diff; old/new values, change category, source path; unknown syntax badge; missing files/dependency list. Highlight only actual findings |
| Recovery lab | Candidate picker, supported benchmark scenarios, bounded controls, run/cancel, queued status, no arbitrary executable uploads. Public integrity-only test is separate |
| Validation | Stage timeline, real timestamps, skipped/inconclusive states, baseline/candidate comparative trace, independent policy results, observed values and lab thresholds, reasons/remedies |
| Report | Decision summary, data provenance, artifact/model/policy identifiers, coverage, limitations, signed download, verification action |
| Audit | Chronological actor/action/resource/outcome, filter by asset/job, redact secrets |

## 4. Judge experience design
Default demonstration should surface the important distinction: a valid signature may coexist with operational failure. Show separate cards `Authenticity`, `Compatibility`, `Completeness`, `Runtime execution`, `Operational checks`. Do not pre-populate result cards with pretend data. User can choose a real vetted candidate and a supported benchmark profile, run actual validation, observe traces and open evidence. Offer a concise explanatory caption for each stage. Report includes same input/model/artifact hashes. For baseline/candidate graphs, use shared axes and units; mark missing samples rather than interpolating silently.

## 5. Status and copy
- `Connected` only after actual successful runtime probe; show source and timestamp. `Unavailable` or `Not configured` otherwise.
- `Signature valid` does not mean `Approved`. `Pass defined checks` does not mean `Safe grid`.
- `Reject` for failed required checks; `Review required` for unresolved approval/compatibility; `Inconclusive` for missing evidence or unsupported tests.
- `Simulated physical process` means actual pandapower calculation, not invented values; explicitly label example diagrams, lab fixtures and screenshot mockups.
- No auto-restore action. Human decision UI records review only.
- No “99% accurate”, “zero risk”, “CEA certified” or “production ready” without evidence.

## 6. Components and implementation
Use reusable `StatusPill`, `EvidenceDrawer`, `ArtifactCard`, `StageTimeline`, `PolicyResult`, `DataProvenance`, `NetworkView`, `TraceChart`, `EmptyState`, `ErrorState`, `ProgressBanner`, `ReportVerifier`. Type API responses, use loading skeletons only for pending requests, handle errors and cancellation. Avoid hardcoded scenario outcomes; test fixture states may exist only in unit tests/story examples clearly excluded from live paths. Respect keyboard focus, contrast, reduced motion and mobile scrolling.

## 7. Acceptance checks
- `npm run build`, typecheck and lint pass; Playwright tests for landing, demo selection, genuine result rendering and unavailable/unauthorized paths.
- Public user cannot reach private artifacts or admin actions; server verified as well as UI.
- Actual API responses populate status, tables, network and charts; browser shows no console errors, failed network requests handled.
- Verify at desktop and mobile sizes, keyboard navigation; screenshots captured from real deployed UI and labeled with actual capabilities.
- First 8h: prioritize responsive landing, working API status + a real check, truthful feature availability and stable deployment. Do not spend hours on decorative polish before integration gate.

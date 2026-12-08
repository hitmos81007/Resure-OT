# ReSure-OT | Application Flow
## 1. Routes and navigation
| Route | Purpose | Access |
|---|---|---|
| `/` | Product overview and real implementation status; enter demo or sign in | Public |
| `/demo` | Isolated judge lab with vetted sample candidates and bounded operating profiles | Public session with quota |
| `/login` | Supabase authentication | Public |
| `/app/overview` | Recovery readiness, asset status, recent checks | Member |
| `/app/assets` / `/:id` | Register supported asset, connector status, model and I/O mapping | Engineer/admin read; scoped reviewer |
| `/app/vault` / `/:id` | Artifact history, provenance, completeness, approval status | Member by role |
| `/app/compare` | Compare selected supported artifact to approved baseline | Member |
| `/app/incidents` / `/:id` | Recovery workspace and candidate selection | Member |
| `/app/runs/:id` | Validation progress, traces, findings, remedies | Scoped member/demo session |
| `/app/reports/:id` | Signed report, download and independent verification | Scoped member/demo session |
| `/app/audit` | Approval and event history | Reviewer/admin as scoped |
| `/verify` | Verify signed report using trusted key or compare artifact to signed reference, no code execution | Public bounded |

Use actual route guards and server enforcement; navigation hiding is not authorization. No placeholder links to invented routes. Pending feature shows truthful unavailable state.

## 2. Engineer workflow (actual lab)
1. Sign in; membership verified. Select organization and lab asset.
2. Register supported OpenPLC connector via administrator-managed server-side config. Verify runtime status through authenticated API; show runtime version/source and last checked time. No arbitrary client-supplied hostnames (SSRF risk).
3. Choose pinned benchmark model and I/O mapping. Verify model import and baseline load flow. Show actual network topology/results only after successful calculation.
4. Submit authorized Editor v4 deployment ZIP and source metadata. Backend checks safe archive bounds and hashes bytes. Store immutable-by-application artifact version. Show `pending_review`, not trusted by default.
5. Reviewer inspects actual diff, required files and dependencies; records independent approval. Server signs manifest with trusted key, records audit event and current baseline pointer transactionally. Never accept a user-created signature as trusted automatically.
6. Create recovery incident (lab scenario or manual incident reference). No actual attack needed. Select candidate. UI displays known provenance, version and approval state.
7. Run validation; backend creates idempotent job. Show real stage transitions and timestamps. Integrity/eligibility failure stops downstream execution. Stale candidate may require review; supported test-only candidate runs in isolated sandbox without production approval.
8. View findings: exact evidence, file/field identifiers, missing dependencies, actual simulation traces, policy checks, observed consequence and safe recommended review actions. Unavailable trace shown as such.
9. Compare eligible alternatives using actual results under the same policy/model/scenarios. If no passing candidate, say no eligible recommendation.
10. Download signed report and detached signature/public key reference. Record reviewer/approver decision as separate event; no live restore button.

## 3. Judge journey (no signup required if safe public demo is enabled)
- Landing page displays source repository, current implementation status and what is real vs simulated. Links are actual deployed URLs only.
- `Try the recovery lab` opens fresh scoped demo session, not production workspace. Server returns vetted candidates, supported scenario profiles and bounds.
- Judge chooses approved sample, altered copy, older signed sample, missing dependency or authentic-but-operationally-inconsistent lab sample. All come from real editor-generated lab artifacts where applicable; fixtures labeled.
- Click `Run validation`. For allowed samples actual checks run; safe lab worker executes only allowlisted content hashes. Observer sees backend-generated timeline, compile/runtime logs summary and model traces. If hosted sandbox unavailable, show explicit unavailable/inconclusive, not a recorded run presented as live.
- Judge changes bounded benchmark profile/operating input and reruns. Same input should reproduce results within declared tolerance; changed conditions produce newly calculated outputs.
- Judge downloads a signed original sample, edits a copy independently, uploads to non-execution integrity endpoint with reference manifest. Server recalculates digest and verifies trusted signature. Arbitrary uploaded bytes never execute.
- Judge downloads report, verifies signature using trusted public key or independent CLI. Modified report fails verification. Clear distinction between lab evidence and production safety.
- Session quota and cooldown visible; job can be canceled; cleanup and expiration server-side.

## 4. State transitions
```
artifact: uploaded -> inspected -> pending_review -> approved / rejected
baseline: active -> superseded (history retained)
incident: open -> assessment_in_progress -> review -> closed
job: queued -> running -> complete / failed / canceled
stage: pending -> running -> passed / failed / skipped / inconclusive
report decision: PASS_DEFINED_CHECKS | REJECT | REVIEW_REQUIRED | INCONCLUSIVE
human decision: pending -> approved_for_reviewed_recovery / declined
```
Job execution state differs from assessment outcome: a completed test can produce REJECT. No report marked PASS on exception, timeouts, missing data or unsupported conditions. Server validates transitions, idempotency and ownership. Closing incident does not restore equipment.

## 5. Error and edge paths
- API unreachable: show last verified timestamp if available, offline state; no fake green connection.
- Runtime unreachable / compiler failure / solver nonconvergence: distinguish infrastructure failure vs candidate failure using evidence; inconclusive unless independently defined check establishes rejection.
- Invalid signature, wrong asset or unauthorized signer: fail and skip runtime; no automatic trust reset.
- Unsupported file: explain supported format; no false semantic result.
- Missing dependency: list verified missing entry or unknown mapping; safe remediation only.
- Report signature invalid: show invalid or untrusted signer separately; no acceptance via user-supplied key.
- Multi-user concurrency: queue status, no cross-session runtime data leak; reset sandbox and fresh model copy per job.
- Refresh/disconnect: recover job state with REST; reconnect WebSocket; no duplicate run on retry.

## 6. First 8-hour delivery flow
At minimum deployed landing page and one actual backend-backed function (e.g., signed artifact integrity verification or real SimBench import/solve) with proof of local integration work. Show other features as not yet implemented. Public runtime demo only when safely operational. GitHub README includes commands, limitations and completed tests. Subsequent commits extend same stable deployment.

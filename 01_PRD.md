# ReSure-OT | Product Requirements Document
**Status:** Locked product direction; implementation not yet verified.  
**Track:** Critical Infrastructure, Energy & Grid Security — HackZ’26  
**Product:** Industrial Cyber-Physical Recovery Assurance Platform  
**Tagline:** Don't just restore. Restore with confidence.

## 1. Product thesis
After a cyber incident, failed change or equipment replacement, an OT engineer may need to recover industrial control programs and configurations. An intact, authentic backup can still be incomplete, outdated, incompatible or operationally unsafe. ReSure-OT evaluates recovery artifacts before reconnection, explains failures and recommends a better candidate or an engineer-reviewed remedy. It never autonomously restores live equipment or certifies real-grid safety.

The initial market hypothesis is small power distribution and microgrid operators that need accessible, reproducible recovery testing. Buyer: utility/industrial security or operations manager. Daily users: control engineers, security reviewers and authorized approvers. Validate demand and willingness to pay with operators in a later pilot; neither is proven today.

## 2. Non-negotiable constraints
- Preserve the locked stack and product concept described in `02_TRD.md`. Propose, do not silently make, architecture changes.
- Use published SimBench network data and its actual profiles; calculate electrical results using pandapower. Never describe the benchmark as operational Indian utility data.
- Use actual OpenPLC Runtime v4 and editor-generated industrial program artifacts; no Python imitation of a PLC as a substitute for the final MVP.
- The physical electrical environment is simulated, not fake: actual model calculations, actual controller execution, actual integration. Deliberately faulty lab artifacts are legitimate controlled test fixtures; label them accurately.
- Do not invent output, telemetry, integration status, test metrics or customer claims. Loading, unavailable, failed and unverified states must be explicit.
- No unrestricted public upload execution, real utility access, malware, production control writes or automatic restoration. All experiments are isolated, authorized lab activity.
- One GitHub repository, one stable Vercel URL; meaningful continuous commits. No separate release tags or organizer-confirmation tasks. PPT records what exists at submission time; planned features clearly marked.
- First 8 hours: actual technical foundation plus accessible deployment, then complete remaining 52 hours. Target finish before stated Dec 15 Round 1 cutoff, preferably Dec 14 evening. Time allocations are effort budgets, not promises or permission to misrepresent progress.

## 3. User roles
| Role | Capabilities | Restrictions |
|---|---|---|
| Engineer | Register lab asset, submit program/export, request validation, review findings | Cannot self-approve baseline or restoration |
| Reviewer | Inspect evidence, approve baseline, review remedies | Cannot edit artifacts or override failed mandatory checks |
| Approver | Record final human decision for an eligible recovery | No live deployment through application |
| Judge/demo visitor | Run isolated vetted examples, vary bounded operating inputs, verify reports, inspect evidence | No production credentials, raw runtime access or execution of arbitrary uploaded code |
| Admin | Manage memberships and platform settings | Audited; no automatic trust of an artifact |

## 4. Core product requirements
| ID | Requirement | Acceptance evidence |
|---|---|---|
| F01 | Asset onboarding & connector status | Actual authenticated lab runtime status, supported adapter and version shown; disconnect is visible |
| F02 | Authorized artifact capture & secure vault | Store exact editor-generated ZIP bytes, size, SHA-256 and source metadata; retrieve same bytes |
| F03 | Approval and baseline history | Independent reviewer approval; signed canonical manifest binds artifact, asset, version, dependencies, policy; history append-only at app layer |
| F04 | Authenticity & integrity | Independent verification of trusted Ed25519 signature and digest; altered bytes rejected; untrusted signer distinguished |
| F05 | Semantic change tracking | Supported ST/config fields compared; show old/new values and provenance; unsupported changes marked unknown, not silently accepted |
| F06 | Completeness/dependencies | Check required files, archive safety, I/O mapping, runtime compatibility and independently declared dependencies |
| F07 | Actual isolated execution | Known lab artifact compiles/loads/runs on real OpenPLC sandbox; collect logs and I/O evidence |
| F08 | Cyber-physical validation | SimBench model with pandapower calculates responses to actual PLC outputs over discrete operating steps; independent policy evaluates resulting state |
| F09 | Multi-scenario validation | Normal and peak-demand benchmark profiles plus supported controlled restart/communication/equipment-unavailability cases; label unsupported cases |
| F10 | Explainable failures & remedies | Findings reference actual checks, field paths, artifacts or trace samples; recommend reviewed corrective action; do not rewrite PLC code |
| F11 | Alternative backup selection | Evaluate eligible versions; rank only candidates that pass mandatory checks; older/incompatible versions require review |
| F12 | Signed reproducible report | Report contains exact artifact/model/policy versions, test inputs/results, findings, limitations and Ed25519 signature; offline verification possible |
| F13 | Readiness view | Display last verified backup, stale evidence, failed dependencies, unavailable runtime and validation history from backend |
| F14 | Judge test workspace | Public isolated demo with vetted artifacts and bounded inputs, real job execution, independent report verification; no precomputed PASS/FAIL |
| F15 | Security & audit | Tenant isolation, authenticated API, protected storage, audited approvals, quotas and safe execution separation |

## 5. Decision semantics
- `PASS_DEFINED_CHECKS`: required integrity, compatibility, completeness and supported operational checks actually passed; eligible for human review, not proof of safety.
- `REJECT`: mandatory check failed with evidence.
- `REVIEW_REQUIRED`: stale/incompatible approval state or unresolved discrepancy that prevents unconditional recommendation.
- `INCONCLUSIVE`: unsupported format, model coverage gap, timeout, failed simulation or missing evidence. Never turn into PASS.
- Human approval is separate from validation. No automatic deployment, no bypass of mandatory failures. A signed artifact is authentic relative to its signer, not automatically engineering-approved or safe.

## 6. MVP scope and demonstration
Support one OpenPLC version, one documented SimBench network, one explicit I/O contract, one limited supervisory control use case, and a small set of independently justified operating policies. Use separate operational and recovery lab runtimes. A real editor-generated valid artifact, altered copy, older signed artifact and authentic-but-operationally-inconsistent vetted artifact form core demo. Add missing dependency and unknown signer tests. For the last case, a lab signature and permitted test-candidate status allow isolated execution without asserting production approval. An independent operational policy remains outside the candidate. If mandatory prior gates fail, skip execution and report why.

First 8 hours: baseline repository, truthful live frontend, deployed backend health and whatever real checks are verified, plus lab integration spike. Do not claim full integration if not done. Remaining work follows `06_Implementation_Plan.md`.

## 7. Measures of success
- Reproducible end-to-end run with recorded input/output artifacts, controller/runtime version, model ID, trace and policy version.
- Independent judge changes allowed operating inputs and sees newly calculated traces and results; judge modifies a downloadable lab artifact copy and sees actual integrity verification failure without code execution.
- Track detection rate and false rejection rate on labeled lab cases, latency, coverage and report verification. Report counts, denominators, time and scope; reserve holdout scenarios. No target claimed as measured. A single successful smoke test does not establish production reliability.
- Public demo accessible through the stable Vercel URL with backend health, status and clearly identified limitations.

## 8. Out of scope and expansion
No grid protection certification, live SCADA command execution, utility-specific models without authorization, general-purpose malware scanning, blockchain, AI-generated electrical settings, arbitrary industrial file formats, or actual autonomous remediation. After MVP: supervised university hardware lab, vendor adapters using authorized engineering tools, independently validated models and procedures, on-prem/private deployments, scheduled recovery exercises, multi-asset and multi-site recovery. Production requires OT/security experts, approved safety policies, independent tests, commercial and regulatory diligence.

## 9. Product grounding and novelty boundary
NIST OT guidance recommends tested backups and non-production recovery exercises. CEA 2026 regulations address recovery and testing (verify exact legal applicability/effective dates before PPT). Octoplant and other tools already provide backup/version/recovery features, and twin-based testing has prior art. Differentiation is the integrated pre-restoration evidence workflow for smaller operators, not a first-ever claim. See source links in TRD. No evidence yet of the frequency of backup tampering in Indian utilities; do not inflate it.

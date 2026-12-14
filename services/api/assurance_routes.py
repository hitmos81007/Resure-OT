"""Sprint S3 Recovery Assurance API routes: policies, gated validation runs, DB persistence, and verified human decisions."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services.api.auth import AuthenticatedMember, get_current_user_claims, require_member
from services.api.config import get_settings
from services.api.crypto import canonical_json_bytes, constant_time_hex_equal, sha256_hex
from services.api.supabase_store import SupabaseStoreError, get_supabase_store
from services.ot_bridge.modbus_client import OpenPLCModbusClient
from services.ot_bridge.openplc_client import OpenPLCBridgeError, OpenPLCRuntimeClient
from services.worker.assurance_engine import evaluate_recovery_candidate
from services.worker.policy_engine import POLICY_DEFINITIONS, POLICY_VERSION, REQUIRED_SCENARIOS

router = APIRouter(prefix="/api/v1", tags=["assurance"])


class ValidationRunRequest(BaseModel):
    asset_id: str
    artifact_id: str
    scenarios: list[str] = Field(default_factory=lambda: list(REQUIRED_SCENARIOS), min_length=1, max_length=10)


class HumanRecoveryDecisionRequest(BaseModel):
    human_decision: str = Field(..., pattern="^(approved_for_reviewed_recovery|declined)$")
    rationale: str = Field(..., min_length=3, max_length=1000)


@router.get("/policies")
def list_policies() -> dict[str, Any]:
    return {
        "policy_version": POLICY_VERSION,
        "policies": POLICY_DEFINITIONS,
        "note": "Independent laboratory benchmark policies; not certified grid protection settings.",
    }


@router.post("/runs")
async def create_assurance_run(
    req: ValidationRunRequest,
    member: AuthenticatedMember = Depends(require_member({"engineer", "reviewer", "approver", "admin"})),
) -> dict[str, Any]:
    from services.api.main import signing_service

    unsupported = [s for s in req.scenarios if s not in REQUIRED_SCENARIOS]
    if unsupported:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported scenario identifier(s): {unsupported}. Supported: {list(REQUIRED_SCENARIOS)}",
        )

    settings = get_settings()
    store = get_supabase_store()

    asset = store.get_asset(member.org_id, req.asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found in organization.")

    art = store.get_artifact(member.org_id, req.artifact_id)
    if art is None or str(art["asset_id"]) != req.asset_id:
        raise HTTPException(status_code=404, detail="Artifact not found for asset in organization.")

    man = store.get_manifest_for_artifact(member.org_id, req.artifact_id)
    if man is None:
        raise HTTPException(status_code=409, detail="Artifact manifest missing.")

    candidate_bytes = store.download_private_object(str(art["object_key"]))

    # Resolve active approved baseline server-side (never trust client-supplied baseline)
    baselines = store.list_baselines(member.org_id, asset_id=req.asset_id)
    active_baseline = next((b for b in baselines if b.get("status") == "active"), None)

    baseline_bytes: bytes | None = None
    baseline_verified = False
    baseline_error: str | None = None
    if active_baseline is None:
        baseline_error = "No active approved baseline exists for this asset."
    else:
        base_art = store.get_artifact(member.org_id, str(active_baseline["artifact_id"]))
        base_man = store.get_manifest_for_artifact(member.org_id, str(active_baseline["artifact_id"]))
        if base_art is None or base_man is None or base_art.get("state") != "approved":
            baseline_error = "Active baseline artifact or manifest is missing or not in approved state."
        else:
            baseline_bytes = store.download_private_object(str(base_art["object_key"]))
            sig_ok, sig_msg = signing_service.verify_canonical_manifest(
                manifest=dict(base_man["manifest_json"]),
                signature_b64=str(base_man["signature"]),
                key_id=str(base_man["key_id"]),
                context="resure-ot:artifact:v1",
            )
            hash_ok = constant_time_hex_equal(sha256_hex(baseline_bytes), str(base_art["sha256"]))
            if sig_ok and hash_ok:
                baseline_verified = True
            else:
                baseline_error = f"Trusted baseline verification failed ({sig_msg})."

    # Empty allowlist denies arbitrary execution by default
    allowlist: set[str] = set()
    if settings.allowlisted_lab_sha256s.strip():
        allowlist = {h.strip().lower() for h in settings.allowlisted_lab_sha256s.split(",") if h.strip()}

    plc_client = None
    mb_client = None
    if settings.openplc_sandbox_url.strip():
        modbus_host = settings.openplc_modbus_host.strip()
        modbus_port = int(settings.openplc_modbus_port)
        if not modbus_host or not (1 <= modbus_port <= 65535):
            raise HTTPException(status_code=500, detail="Invalid server-side Modbus host/port configuration.")
        try:
            plc_client = OpenPLCRuntimeClient(
                settings.openplc_sandbox_url.strip(),
                ca_path=settings.openplc_ca_path,
                verify_ssl=not settings.openplc_allow_insecure_localhost,
            )
            if settings.openplc_username.strip() and settings.openplc_password:
                plc_client.login(settings.openplc_username.strip(), settings.openplc_password)
            mb_client = OpenPLCModbusClient(
                host=modbus_host,
                port=modbus_port,
                mw_register_base=int(settings.openplc_modbus_mw_base),
            )
        except OpenPLCBridgeError:
            plc_client = None
            mb_client = None

    result = await asyncio.to_thread(
        evaluate_recovery_candidate,
        artifact_id=str(art["id"]),
        asset_id=req.asset_id,
        candidate_bytes=candidate_bytes,
        manifest=dict(man["manifest_json"]),
        signature_b64=str(man["signature"]),
        key_id=str(man["key_id"]),
        signing_service=signing_service,
        baseline_bytes=baseline_bytes,
        baseline_verified=baseline_verified,
        baseline_error=baseline_error,
        allowlisted_sha256s=allowlist,
        openplc_client=plc_client,
        modbus_client=mb_client,
        scenarios=req.scenarios,
    )

    rep = result["report_payload"]
    run_row = {
        "id": result["run_id"],
        "org_id": member.org_id,
        "asset_id": req.asset_id,
        "artifact_id": str(art["id"]),
        "artifact_sha256": rep["artifact_sha256"],
        "baseline_id": active_baseline["id"] if active_baseline else None,
        "requested_by": member.user_id,
        "model_id": rep["model_id"],
        "model_fingerprint": rep["model_fingerprint"],
        "policy_version": rep["policy_version"],
        "scenario_ids": list(REQUIRED_SCENARIOS),
        "status": "complete",
        "decision": result["decision"],
        "stages_json": result["stages"],
        "findings_json": result["findings"],
        "started_at": rep["started_at"],
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    report_row = {
        "org_id": member.org_id,
        "run_id": result["run_id"],
        "report_hash": result["report_hash"],
        "report_json": rep,
        "signature": result["signature_b64"],
        "key_id": result["key_id"],
    }
    store.persist_validation_run_and_report(run_row, report_row)

    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="assurance_run_executed",
        resource_type="validation_run",
        resource_id=result["run_id"],
        outcome=result["decision"],
        metadata={"artifact_id": str(art["id"]), "report_hash": result["report_hash"]},
    )
    return result


@router.post("/runs/{run_id}/decision")
def record_human_recovery_decision(
    run_id: str,
    req: HumanRecoveryDecisionRequest,
    member: AuthenticatedMember = Depends(require_member({"approver", "admin"})),
) -> dict[str, Any]:
    from services.api.main import signing_service

    store = get_supabase_store()
    run_row, report_row = store.get_validation_run_and_report(member.org_id, run_id)
    if run_row is None or report_row is None:
        raise HTTPException(status_code=404, detail="Validation run or signed report not found in organization.")

    if run_row.get("status") != "complete":
        raise HTTPException(status_code=409, detail=f"Validation run is in status '{run_row.get('status')}', not complete.")

    # Verify signed report identity, decision, artifact hash, asset ID, and run ID against persisted records
    rep_json = dict(report_row["report_json"])
    if (
        str(rep_json.get("run_id")) != run_id
        or str(rep_json.get("asset_id")) != str(run_row.get("asset_id"))
        or str(rep_json.get("artifact_sha256")) != str(run_row.get("artifact_sha256"))
        or str(rep_json.get("decision")) != str(run_row.get("decision"))
        or not constant_time_hex_equal(sha256_hex(canonical_json_bytes(rep_json)), str(report_row.get("report_hash", "")))
    ):
        raise HTTPException(status_code=409, detail="Signed report payload metadata does not match persisted validation run.")

    sig_ok, sig_msg = signing_service.verify_canonical_manifest(
        manifest=rep_json,
        signature_b64=str(report_row["signature"]),
        key_id=str(report_row["key_id"]),
        context="resure-ot:report:v1",
    )
    if not sig_ok:
        raise HTTPException(status_code=409, detail=f"Signed report verification failed: {sig_msg}")

    # Prevent self-approval of own requested run or own uploaded artifact
    if str(run_row.get("requested_by")) == member.user_id:
        raise HTTPException(status_code=403, detail="Self-approval prohibited: requester cannot approve own validation run.")
    art = store.get_artifact(member.org_id, str(run_row["artifact_id"]))
    if art is not None and str(art.get("uploader_id")) == member.user_id:
        raise HTTPException(status_code=403, detail="Self-approval prohibited: uploader cannot approve own artifact run.")

    persisted_decision = str(run_row.get("decision"))
    if req.human_decision == "approved_for_reviewed_recovery" and persisted_decision != "RECOMMENDED":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot approve recovery for a run with persisted decision '{persisted_decision}'. Only RECOMMENDED runs may be approved.",
        )

    try:
        dec_row = store.record_human_recovery_decision(
            org_id=member.org_id,
            run_id=run_id,
            reviewer_id=member.user_id,
            decision=req.human_decision,
            rationale=req.rationale,
        )
    except SupabaseStoreError as exc:
        raise HTTPException(status_code=409, detail=f"Duplicate or invalid recovery decision: {exc}") from exc

    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="human_recovery_decision_recorded",
        resource_type="validation_run",
        resource_id=run_id,
        outcome=req.human_decision,
        metadata={"persisted_decision": persisted_decision, "rationale": req.rationale},
    )
    return {
        "decision_record": dec_row,
        "run_id": run_id,
        "human_decision": req.human_decision,
        "recorded_by": member.user_id,
        "auto_restore_executed": False,
        "note": "Human recovery decision persisted. No autonomous equipment restoration is performed.",
    }


@router.get("/runs")
def list_org_runs(
    limit: int = 50,
    member: AuthenticatedMember = Depends(require_member()),
) -> dict[str, Any]:
    store = get_supabase_store()
    return {"runs": store.list_validation_runs(member.org_id, limit=min(max(limit, 1), 100))}


@router.get("/runs/{run_id}")
def get_org_run_detail(
    run_id: str,
    member: AuthenticatedMember = Depends(require_member()),
) -> dict[str, Any]:
    store = get_supabase_store()
    run_row, report_row = store.get_validation_run_and_report(member.org_id, run_id)
    if run_row is None:
        raise HTTPException(status_code=404, detail="Validation run not found in organization.")
    return {"run": run_row, "report": report_row}


@router.get("/approvals/queue")
def get_approval_queue(
    member: AuthenticatedMember = Depends(require_member()),
) -> dict[str, Any]:
    store = get_supabase_store()
    artifacts = [a for a in store.list_artifacts(member.org_id) if a.get("state") == "pending_review"]
    runs = [
        r
        for r in store.list_validation_runs(member.org_id, limit=50)
        if r.get("decision") == "RECOMMENDED" and not r.get("recovery_decision")
    ]
    return {"pending_artifacts": artifacts, "pending_recovery_runs": runs}


@router.get("/overview")
def get_org_overview(
    member: AuthenticatedMember = Depends(require_member()),
) -> dict[str, Any]:
    store = get_supabase_store()
    assets = store.list_assets(member.org_id)
    artifacts = store.list_artifacts(member.org_id)
    baselines = store.list_baselines(member.org_id)
    runs = store.list_validation_runs(member.org_id, limit=10)
    return {
        "counts": {
            "assets": len(assets),
            "artifacts": len(artifacts),
            "active_baselines": sum(1 for b in baselines if b.get("status") == "active"),
            "pending_reviews": sum(1 for a in artifacts if a.get("state") == "pending_review"),
            "validation_runs": len(runs),
        },
        "recent_runs": runs[:5],
    }


class OnboardOrgRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    designation: str = Field(..., min_length=2, max_length=120)
    industry_sector: str = Field(..., min_length=2, max_length=120)
    org_name: str = Field(..., min_length=2, max_length=120)
    org_slug: str = Field(..., min_length=2, max_length=64, pattern="^[a-z0-9-]+$")


class RequestAccessBody(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    designation: str = Field(..., min_length=2, max_length=120)
    industry_sector: str = Field(..., min_length=2, max_length=120)
    org_slug: str = Field(..., min_length=2, max_length=64, pattern="^[a-z0-9-]+$")


@router.post("/onboarding/register-org", status_code=201)
def onboarding_register_org(
    req: OnboardOrgRequest,
    claims: dict[str, Any] = Depends(get_current_user_claims),
) -> dict[str, Any]:
    store = get_supabase_store()
    user_id = str(claims["sub"])
    try:
        res = store.onboard_new_private_org(
            user_id=user_id,
            full_name=req.full_name.strip(),
            designation=req.designation.strip(),
            industry_sector=req.industry_sector.strip(),
            org_name=req.org_name.strip(),
            org_slug=req.org_slug.strip(),
        )
        return res
    except SupabaseStoreError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/model/topology")
async def get_benchmark_topology(
    member: AuthenticatedMember = Depends(require_member()),
) -> dict[str, Any]:
    from services.api.model_engine import solve_benchmark_model

    res = await asyncio.to_thread(solve_benchmark_model, scenario="baseline", load_scale_pct=100.0, sgen_scale_pct=100.0)
    return {
        "model_id": res.get("model_id"),
        "model_fingerprint": res.get("model_fingerprint"),
        "buses": res.get("buses", []),
        "lines": res.get("lines", []),
    }


@router.get("/onboarding/status")
def onboarding_status(
    claims: dict[str, Any] = Depends(get_current_user_claims),
) -> dict[str, Any]:
    store = get_supabase_store()
    return store.get_onboarding_status(str(claims["sub"]))


class AccessRequestDecisionBody(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    assigned_role: str = Field(default="engineer", pattern="^(engineer|reviewer|approver)$")
    rationale: str = Field(..., min_length=3, max_length=500)


class InviteMemberBody(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    role: str = Field(..., pattern="^(engineer|reviewer|approver)$")


@router.get("/admin/access-requests")
def admin_list_access_requests(
    member: AuthenticatedMember = Depends(require_member({"admin"})),
) -> dict[str, Any]:
    store = get_supabase_store()
    return {"requests": store.list_org_access_requests(member.org_id)}


@router.post("/admin/access-requests/{request_id}/decision")
def admin_decide_access_request(
    request_id: str,
    req: AccessRequestDecisionBody,
    member: AuthenticatedMember = Depends(require_member({"admin"})),
) -> dict[str, Any]:
    store = get_supabase_store()
    try:
        res = store.review_org_access_request(
            org_id=member.org_id,
            request_id=request_id,
            reviewer_id=member.user_id,
            decision=req.decision,
            assigned_role=req.assigned_role,
            rationale=req.rationale.strip(),
        )
    except SupabaseStoreError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="org_access_request_reviewed",
        resource_type="org_access_request",
        resource_id=request_id,
        outcome=req.decision,
        metadata={"assigned_role": req.assigned_role if req.decision == "approved" else None},
    )
    return res


@router.post("/admin/members/invite", status_code=201)
def admin_invite_member(
    req: InviteMemberBody,
    member: AuthenticatedMember = Depends(require_member({"admin"})),
) -> dict[str, Any]:
    store = get_supabase_store()
    try:
        res = store.invite_org_member(member.org_id, req.email.strip(), req.role)
    except SupabaseStoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="org_member_invited",
        resource_type="membership",
        resource_id=str(res["membership"]["id"]),
        outcome="success",
        metadata={"role": req.role},
    )
    return res


@router.post("/onboarding/request-access", status_code=201)
def onboarding_request_access(
    req: RequestAccessBody,
    claims: dict[str, Any] = Depends(get_current_user_claims),
) -> dict[str, Any]:
    store = get_supabase_store()
    user_id = str(claims["sub"])
    try:
        res = store.request_existing_org_access(
            user_id=user_id,
            full_name=req.full_name.strip(),
            designation=req.designation.strip(),
            industry_sector=req.industry_sector.strip(),
            org_slug=req.org_slug.strip(),
        )
        return {"request": res, "note": "Access request submitted as pending; administrator approval required."}
    except SupabaseStoreError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

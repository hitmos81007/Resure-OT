"""Sprint S3 Recovery Assurance API routes: policies, gated validation runs, and human decisions."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services.api.auth import AuthenticatedMember, require_member
from services.api.config import get_settings
from services.api.supabase_store import get_supabase_store
from services.ot_bridge.modbus_client import OpenPLCModbusClient
from services.ot_bridge.openplc_client import OpenPLCRuntimeClient
from services.worker.assurance_engine import evaluate_recovery_candidate
from services.worker.policy_engine import POLICY_DEFINITIONS, POLICY_VERSION

router = APIRouter(prefix="/api/v1", tags=["assurance"])


class ValidationRunRequest(BaseModel):
    asset_id: str
    artifact_id: str
    baseline_artifact_id: str | None = None
    scenarios: list[str] = Field(default_factory=lambda: ["normal_profile", "peak_profile"])


class HumanRecoveryDecisionRequest(BaseModel):
    run_decision: str = Field(..., pattern="^(RECOMMENDED|REJECTED|INCONCLUSIVE)$")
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
    baseline_bytes = None
    if req.baseline_artifact_id:
        base_art = store.get_artifact(member.org_id, req.baseline_artifact_id)
        if base_art is None:
            raise HTTPException(status_code=404, detail="Baseline artifact not found in organization.")
        baseline_bytes = store.download_private_object(str(base_art["object_key"]))

    # Only connect to OpenPLC if configured; otherwise Stage 4 honestly reports INCONCLUSIVE
    plc_client = None
    mb_client = None
    if settings.openplc_sandbox_url.strip():
        plc_client = OpenPLCRuntimeClient(settings.openplc_sandbox_url.strip(), verify_ssl=False)
        mb_client = OpenPLCModbusClient(host="127.0.0.1", port=503, mw_register_base=3)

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
        openplc_client=plc_client,
        modbus_client=mb_client,
        scenarios=req.scenarios,
    )

    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="assurance_run_executed",
        resource_type="artifact",
        resource_id=str(art["id"]),
        outcome=result["decision"],
        metadata={"run_id": result["run_id"], "report_hash": result["report_hash"]},
    )
    return result


@router.post("/runs/{run_id}/decision")
def record_human_recovery_decision(
    run_id: str,
    req: HumanRecoveryDecisionRequest,
    member: AuthenticatedMember = Depends(require_member({"approver", "admin"})),
) -> dict[str, Any]:
    if req.human_decision == "approved_for_reviewed_recovery" and req.run_decision != "RECOMMENDED":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot approve recovery for a run with decision '{req.run_decision}'. Only RECOMMENDED runs may be approved.",
        )

    store = get_supabase_store()
    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="human_recovery_decision_recorded",
        resource_type="validation_run",
        resource_id=run_id,
        outcome=req.human_decision,
        metadata={"run_decision": req.run_decision, "rationale": req.rationale},
    )
    return {
        "run_id": run_id,
        "human_decision": req.human_decision,
        "recorded_by": member.user_id,
        "auto_restore_executed": False,
        "note": "Human recovery decision recorded. No autonomous equipment restoration is performed.",
    }

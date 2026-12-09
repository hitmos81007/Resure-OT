"""Authenticated RBAC-enforced Sprint S2 routes for Assets, Vault, Manifests, Approvals, Compare, and Audit."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from services.api.auth import AuthenticatedMember, require_member
from services.api.config import get_settings
from services.api.crypto import SigningService, canonical_json_bytes, sha256_hex
from services.api.supabase_store import SupabaseStoreError, get_supabase_store
from services.api.vault_inspector import compare_openplc_bundles, inspect_openplc_v4_bundle

router = APIRouter(prefix="/api/v1", tags=["vault"])


def get_signing_service() -> SigningService:
    from services.api.main import signing_service

    return signing_service


class AssetCreateRequest(BaseModel):
    label: str = Field(..., min_length=2, max_length=120)
    adapter_type: str = Field(default="openplc_v4")
    runtime_version: str = Field(default="v4.4.0")


class ApprovalRequest(BaseModel):
    action: str = Field(..., pattern="^(approved|rejected)$")
    rationale: str = Field(..., min_length=3, max_length=1000)
    promote_baseline: bool = Field(default=False)


class CompareRequest(BaseModel):
    baseline_artifact_id: str
    candidate_artifact_id: str


@router.get("/auth/me")
def auth_me(member: AuthenticatedMember = Depends(require_member())) -> dict[str, Any]:
    return {
        "user_id": member.user_id,
        "email": member.email,
        "org_id": member.org_id,
        "role": member.role,
    }


@router.get("/assets")
def list_org_assets(member: AuthenticatedMember = Depends(require_member())) -> dict[str, Any]:
    store = get_supabase_store()
    return {"assets": store.list_assets(member.org_id)}


@router.post("/assets", status_code=201)
def create_org_asset(
    req: AssetCreateRequest,
    member: AuthenticatedMember = Depends(require_member({"engineer", "admin"})),
) -> dict[str, Any]:
    store = get_supabase_store()
    try:
        asset = store.create_asset(
            org_id=member.org_id,
            label=req.label.strip(),
            adapter_type=req.adapter_type,
            runtime_version=req.runtime_version,
        )
    except SupabaseStoreError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="asset_registered",
        resource_type="asset",
        resource_id=str(asset["id"]),
        outcome="success",
        metadata={"label": asset["label"], "adapter_type": asset["adapter_type"]},
    )
    return {"asset": asset}


@router.get("/assets/{asset_id}/artifacts")
def list_asset_artifacts(
    asset_id: str,
    member: AuthenticatedMember = Depends(require_member()),
) -> dict[str, Any]:
    store = get_supabase_store()
    asset = store.get_asset(member.org_id, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found in organization.")
    return {"artifacts": store.list_artifacts(member.org_id, asset_id=asset_id)}


@router.post("/assets/{asset_id}/artifacts", status_code=201)
async def upload_asset_artifact(
    asset_id: str,
    file: UploadFile = File(...),
    version_label: str = Form(...),
    source_kind: str = Form(default="openplc_editor_v4_bundle"),
    source_ref: str = Form(default="feeder_load_mgmt"),
    member: AuthenticatedMember = Depends(require_member({"engineer", "admin"})),
) -> dict[str, Any]:
    settings = get_settings()
    store = get_supabase_store()
    signer = get_signing_service()

    asset = store.get_asset(member.org_id, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found in organization.")

    raw_bytes = await file.read(settings.max_upload_bytes + 1)
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Artifact exceeds 10 MiB limit.")
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=422, detail="Uploaded artifact is empty.")

    digest = sha256_hex(raw_bytes)
    inspection = inspect_openplc_v4_bundle(raw_bytes)
    if not inspection["archive_safe"]:
        store.append_audit_event(
            org_id=member.org_id,
            actor_id=member.user_id,
            action="artifact_upload_rejected",
            resource_type="asset",
            resource_id=asset_id,
            outcome="rejected",
            metadata={"sha256": digest, "findings": inspection["findings"]},
        )
        raise HTTPException(status_code=422, detail={"message": "Archive safety failed.", "inspection": inspection})

    artifact_id = str(uuid.uuid4())
    object_key = f"org/{member.org_id}/assets/{asset_id}/artifacts/{artifact_id}/{digest}.zip"

    store.ensure_trusted_key(signer.key_id, signer.public_key_b64)
    try:
        store.upload_private_object(object_key, raw_bytes)
    except SupabaseStoreError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    manifest_obj = {
        "schema_version": "1.0",
        "org_id": member.org_id,
        "asset_id": asset_id,
        "artifact_id": artifact_id,
        "version_label": version_label.strip(),
        "sha256": digest,
        "byte_size": str(len(raw_bytes)),
        "runtime_compatibility": asset.get("runtime_version") or "v4.4.0",
        "completeness_status": inspection["completeness_status"],
        "key_id": signer.key_id,
        "purpose": "artifact_manifest",
    }
    manifest_hash = sha256_hex(canonical_json_bytes(manifest_obj))
    signature_b64 = signer.sign_canonical_manifest(manifest_obj, context="resure-ot:artifact:v1")

    artifact_row = {
        "id": artifact_id,
        "org_id": member.org_id,
        "asset_id": asset_id,
        "version_label": version_label.strip(),
        "object_key": object_key,
        "sha256": digest,
        "byte_size": len(raw_bytes),
        "format": "openplc_v4_zip",
        "source_kind": source_kind,
        "source_ref": source_ref,
        "uploader_id": member.user_id,
        "state": "pending_review",
        "inspection_json": inspection,
        "metadata_json": {"filename": file.filename or "program.zip"},
    }
    manifest_row = {
        "org_id": member.org_id,
        "artifact_id": artifact_id,
        "schema_version": "1.0",
        "manifest_json": manifest_obj,
        "manifest_hash": manifest_hash,
        "key_id": signer.key_id,
        "signature": signature_b64,
        "purpose": "artifact_manifest",
    }

    try:
        created_art, created_man = store.insert_artifact_and_manifest(artifact_row, manifest_row)
    except SupabaseStoreError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="artifact_uploaded_and_signed",
        resource_type="artifact",
        resource_id=artifact_id,
        outcome="pending_review",
        metadata={"sha256": digest, "completeness": inspection["completeness_status"], "key_id": signer.key_id},
    )
    return {"artifact": created_art, "manifest": created_man}


@router.get("/artifacts/{artifact_id}")
def get_artifact_detail(
    artifact_id: str,
    member: AuthenticatedMember = Depends(require_member()),
) -> dict[str, Any]:
    store = get_supabase_store()
    art = store.get_artifact(member.org_id, artifact_id)
    if art is None:
        raise HTTPException(status_code=404, detail="Artifact not found in organization.")
    man = store.get_manifest_for_artifact(member.org_id, artifact_id)
    return {"artifact": art, "manifest": man}


@router.get("/artifacts/{artifact_id}/download")
def download_artifact_bytes(
    artifact_id: str,
    member: AuthenticatedMember = Depends(require_member()),
) -> Response:
    store = get_supabase_store()
    art = store.get_artifact(member.org_id, artifact_id)
    if art is None:
        raise HTTPException(status_code=404, detail="Artifact not found in organization.")
    raw = store.download_private_object(str(art["object_key"]))
    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="artifact_downloaded",
        resource_type="artifact",
        resource_id=artifact_id,
        outcome="success",
        metadata={"sha256": art["sha256"]},
    )
    return Response(
        content=raw,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{art["version_label"]}.zip"',
            "X-Artifact-SHA256": str(art["sha256"]),
        },
    )


@router.post("/artifacts/{artifact_id}/approve")
def approve_or_reject_artifact(
    artifact_id: str,
    req: ApprovalRequest,
    member: AuthenticatedMember = Depends(require_member({"reviewer", "approver", "admin"})),
) -> dict[str, Any]:
    store = get_supabase_store()
    art = store.get_artifact(member.org_id, artifact_id)
    if art is None:
        raise HTTPException(status_code=404, detail="Artifact not found in organization.")

    # Prevent self-approval
    if str(art["uploader_id"]) == member.user_id:
        store.append_audit_event(
            org_id=member.org_id,
            actor_id=member.user_id,
            action="self_approval_denied",
            resource_type="artifact",
            resource_id=artifact_id,
            outcome="denied",
        )
        raise HTTPException(status_code=403, detail="Self-approval is prohibited: uploader cannot approve own artifact.")

    if req.promote_baseline and member.role not in {"approver", "admin"}:
        raise HTTPException(status_code=403, detail="Only approver or admin roles may promote an active baseline.")

    if art["state"] not in {"pending_review", "inspected", "uploaded"}:
        raise HTTPException(status_code=409, detail=f"Artifact in state '{art['state']}' cannot be reviewed.")

    man = store.get_manifest_for_artifact(member.org_id, artifact_id)
    if man is None:
        raise HTTPException(status_code=409, detail="Artifact manifest missing; cannot approve.")

    result = store.record_approval_and_promote_baseline(
        org_id=member.org_id,
        artifact_id=artifact_id,
        asset_id=str(art["asset_id"]),
        manifest_id=str(man["id"]),
        actor_id=member.user_id,
        action=req.action,
        rationale=req.rationale,
        promote_baseline=req.promote_baseline,
    )
    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action=f"artifact_{req.action}",
        resource_type="artifact",
        resource_id=artifact_id,
        outcome="success",
        metadata={"promote_baseline": req.promote_baseline, "baseline_id": result["baseline"]["id"] if result["baseline"] else None},
    )
    return result


@router.get("/baselines")
def list_org_baselines(
    asset_id: str | None = None,
    member: AuthenticatedMember = Depends(require_member()),
) -> dict[str, Any]:
    store = get_supabase_store()
    return {"baselines": store.list_baselines(member.org_id, asset_id=asset_id)}


@router.post("/compare")
def compare_artifacts(
    req: CompareRequest,
    member: AuthenticatedMember = Depends(require_member()),
) -> dict[str, Any]:
    store = get_supabase_store()
    base_art = store.get_artifact(member.org_id, req.baseline_artifact_id)
    cand_art = store.get_artifact(member.org_id, req.candidate_artifact_id)
    if base_art is None or cand_art is None:
        raise HTTPException(status_code=404, detail="Baseline or candidate artifact not found in organization.")

    base_bytes = store.download_private_object(str(base_art["object_key"]))
    cand_bytes = store.download_private_object(str(cand_art["object_key"]))
    diff_res = compare_openplc_bundles(base_bytes, cand_bytes)

    store.append_audit_event(
        org_id=member.org_id,
        actor_id=member.user_id,
        action="artifacts_compared",
        resource_type="artifact",
        resource_id=cand_art["id"],
        outcome=diff_res["comparison_status"],
        metadata={"baseline_id": base_art["id"], "candidate_id": cand_art["id"]},
    )
    return diff_res


@router.get("/audit")
def get_org_audit(
    limit: int = 50,
    member: AuthenticatedMember = Depends(require_member({"reviewer", "approver", "admin"})),
) -> dict[str, Any]:
    store = get_supabase_store()
    return {"events": store.list_audit_events(member.org_id, limit=min(max(limit, 1), 200))}

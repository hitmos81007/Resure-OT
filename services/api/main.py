"""FastAPI entrypoint for ReSure-OT Sprint S0."""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from services.api.config import get_settings
from services.api.crypto import (
    SigningService,
    constant_time_hex_equal,
    inspect_zip_safety,
    sha256_hex,
)
from services.api.model_engine import (
    SCENARIO_DEFINITIONS,
    SUPPORTED_SIMBENCH_CODE,
    get_model_metadata,
    solve_benchmark_model,
)

settings = get_settings()
signing_service = SigningService(
    key_id=settings.signing_key_id,
    private_key_b64=settings.signing_private_key_b64,
)


def _build_sample_artifact_bytes() -> bytes:
    """Create a deterministic, non-executable lab sample ZIP for integrity/signature testing."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zinfo = zipfile.ZipInfo("program.st", date_time=(2026, 12, 8, 0, 0, 0))
        zf.writestr(
            zinfo,
            (
                "PROGRAM ReSureLabSample\n"
                "VAR\n"
                "  FeederVoltagePU : REAL := 1.02;\n"
                "  LoadShedCmd : BOOL := FALSE;\n"
                "END_VAR\n"
                "IF FeederVoltagePU < 0.94 THEN\n"
                "  LoadShedCmd := TRUE;\n"
                "ELSE\n"
                "  LoadShedCmd := FALSE;\n"
                "END_IF;\n"
                "END_PROGRAM\n"
            ),
        )
        zmeta = zipfile.ZipInfo("lab_manifest.json", date_time=(2026, 12, 8, 0, 0, 0))
        zf.writestr(
            zmeta,
            json.dumps(
                {
                    "sample_name": "resure-ot-lab-sample-v1",
                    "note": "Controlled non-executing lab fixture for Sprint S0 SHA-256 + Ed25519 verification.",
                    "target_model": SUPPORTED_SIMBENCH_CODE,
                },
                indent=2,
            ),
        )
    return buf.getvalue()


SAMPLE_ZIP_BYTES = _build_sample_artifact_bytes()
SAMPLE_ZIP_SHA256 = sha256_hex(SAMPLE_ZIP_BYTES)
SAMPLE_MANIFEST = {
    "schema_version": "1.0",
    "asset_id": "lab-feeder-lv-rural1",
    "artifact_name": "resure-ot-lab-sample-v1.zip",
    "version_label": "v1.0.0-lab-fixture",
    "sha256": SAMPLE_ZIP_SHA256,
    "byte_size": str(len(SAMPLE_ZIP_BYTES)),
    "target_model": SUPPORTED_SIMBENCH_CODE,
    "approval_status": "lab_test_candidate_only",
}
SAMPLE_SIGNATURE_B64 = signing_service.sign_canonical_manifest(
    SAMPLE_MANIFEST, context="resure-ot:artifact:v1"
)

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    docs_url="/api/v1/docs",
    openapi_url="/api/v1/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    corr_id = str(uuid.uuid4())
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": f"HTTP_{exc.status_code}",
            "message": exc.detail,
            "correlation_id": corr_id,
        },
    )


class ModelSolveRequest(BaseModel):
    scenario: str = Field(default="baseline")
    load_scale_pct: float = Field(default=100.0, ge=50.0, le=150.0)
    sgen_scale_pct: float = Field(default=100.0, ge=0.0, le=150.0)


class ReportVerifyRequest(BaseModel):
    report_payload: dict[str, Any]
    signature_b64: str
    key_id: str


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "resure-ot-api",
        "version": settings.app_version,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/health/ready")
def health_ready() -> dict[str, Any]:
    checks: dict[str, dict[str, Any]] = {}

    # 1. SimBench + pandapower check
    try:
        meta = get_model_metadata(SUPPORTED_SIMBENCH_CODE)
        checks["simbench_pandapower"] = {
            "status": "ready",
            "model_id": meta.model_id,
            "simbench_version": meta.simbench_version,
            "pandapower_version": meta.pandapower_version,
        }
    except Exception as exc:  # pragma: no cover
        checks["simbench_pandapower"] = {"status": "unavailable", "reason": str(exc)}

    # 2. Ed25519 signing registry
    checks["cryptography_ed25519"] = {
        "status": "ready",
        "key_id": signing_service.key_id,
        "provenance": signing_service.provenance,
    }

    # 3. Supabase (only if configured)
    if settings.supabase_url:
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.get(f"{settings.supabase_url.rstrip('/')}/auth/v1/health")
            checks["supabase"] = {
                "status": "ready" if resp.status_code < 500 else "unavailable",
                "http_status": resp.status_code,
            }
        except Exception:
            checks["supabase"] = {"status": "unavailable", "reason": "Connection failed"}
    else:
        checks["supabase"] = {"status": "not_configured"}

    # 4. OpenPLC v4 Sandbox (only if configured)
    if settings.openplc_sandbox_url:
        checks["openplc_sandbox"] = {
            "status": "configured_private_check_deferred",
            "note": "Private lab runtime is not exposed publicly.",
        }
    else:
        checks["openplc_sandbox"] = {
            "status": "unavailable",
            "reason": "Hosted OpenPLC v4 sandbox not configured in this deployment; verified locally in Docker (v4.4.0).",
        }

    overall = (
        "ready"
        if checks["simbench_pandapower"]["status"] == "ready"
        and checks["cryptography_ed25519"]["status"] == "ready"
        else "degraded"
    )
    return {
        "status": overall,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
    }


@app.get("/api/v1/capabilities")
def capabilities() -> dict[str, Any]:
    return {
        "sprint": "S0",
        "environment": settings.environment,
        "notice": "Controlled benchmark lab — not connected to a production grid.",
        "capabilities": {
            "simbench_pandapower_solve": {
                "available": True,
                "model_id": SUPPORTED_SIMBENCH_CODE,
                "scenarios": list(SCENARIO_DEFINITIONS.keys()),
            },
            "artifact_integrity_ed25519": {
                "available": True,
                "execution": False,
                "max_upload_bytes": settings.max_upload_bytes,
                "key_provenance": signing_service.provenance,
            },
            "openplc_v4_hosted_execution": {
                "available": False,
                "status": "pending_s1_private_host",
                "local_verification": "OpenPLC Runtime v4.4.0 verified locally via Docker (REST /api/version, /api/capabilities, JWT auth, /api/ping, /api/status). Editor v4 GUI export pending user setup.",
            },
            "supabase_auth_vault": {
                "available": bool(settings.supabase_url),
                "status": "ready" if settings.supabase_url else "not_configured_pending_credentials",
            },
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/v1/models")
def list_models() -> dict[str, Any]:
    meta = get_model_metadata(SUPPORTED_SIMBENCH_CODE)
    return {
        "models": [
            {
                "model_id": meta.model_id,
                "dataset_name": meta.dataset_name,
                "simbench_version": meta.simbench_version,
                "pandapower_version": meta.pandapower_version,
                "buses": meta.buses,
                "lines": meta.lines,
                "loads": meta.loads,
                "sgens": meta.sgens,
                "ext_grids": meta.ext_grids,
                "switches": meta.switches,
                "profile_keys": meta.profile_keys,
                "model_hash": meta.model_hash,
                "scenarios": list(SCENARIO_DEFINITIONS.values()),
            }
        ]
    }


@app.post("/api/v1/models/{model_id}/solve")
def solve_model(model_id: str, req: ModelSolveRequest) -> dict[str, Any]:
    try:
        return solve_benchmark_model(
            model_id=model_id,
            scenario=req.scenario,
            load_scale_pct=req.load_scale_pct,
            sgen_scale_pct=req.sgen_scale_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/v1/demo/catalog")
def demo_catalog() -> dict[str, Any]:
    return {
        "trusted_keys": signing_service.get_trusted_keys(),
        "public_key_pem": signing_service.public_key_pem,
        "sample_artifact": {
            "filename": "resure-ot-lab-sample-v1.zip",
            "download_path": "/api/v1/demo/sample-artifact",
            "sha256": SAMPLE_ZIP_SHA256,
            "byte_size": len(SAMPLE_ZIP_BYTES),
            "manifest": SAMPLE_MANIFEST,
            "signature_b64": SAMPLE_SIGNATURE_B64,
            "key_id": signing_service.key_id,
            "execution_note": "Non-executing integrity fixture only. Never compiled or executed on public API.",
        },
    }


@app.get("/api/v1/demo/sample-artifact")
def download_sample_artifact() -> Response:
    return Response(
        content=SAMPLE_ZIP_BYTES,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="resure-ot-lab-sample-v1.zip"',
            "X-Artifact-SHA256": SAMPLE_ZIP_SHA256,
        },
    )


@app.post("/api/v1/demo/integrity")
async def verify_demo_integrity(
    file: UploadFile = File(...),
    manifest_json: str = Form(default=""),
    signature_b64: str = Form(default=""),
    key_id: str = Form(default=""),
) -> dict[str, Any]:
    raw_bytes = await file.read(settings.max_upload_bytes + 1)
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Upload exceeds maximum allowed size of {settings.max_upload_bytes} bytes.",
        )

    observed_sha256 = sha256_hex(raw_bytes)
    archive_result = inspect_zip_safety(
        raw_bytes,
        max_entries=settings.max_archive_entries,
        max_expanded_bytes=settings.max_archive_expanded_bytes,
    )

    # Default to the vetted sample manifest/signature if caller omits them (convenience for quick UI test)
    if manifest_json.strip():
        try:
            manifest = json.loads(manifest_json)
            if not isinstance(manifest, dict):
                raise ValueError("Manifest must be a JSON object.")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Invalid manifest_json: {exc}") from exc
    else:
        manifest = SAMPLE_MANIFEST

    effective_sig = signature_b64.strip() if signature_b64.strip() else SAMPLE_SIGNATURE_B64
    effective_key_id = key_id.strip() if key_id.strip() else signing_service.key_id

    sig_valid, sig_message = signing_service.verify_canonical_manifest(
        manifest=manifest,
        signature_b64=effective_sig,
        key_id=effective_key_id,
        context="resure-ot:artifact:v1",
    )

    expected_sha256 = str(manifest.get("sha256", ""))
    digest_match = bool(expected_sha256) and constant_time_hex_equal(observed_sha256, expected_sha256)

    findings: list[dict[str, str]] = []
    if not archive_result.safe:
        for err in archive_result.errors:
            findings.append({"check_id": "ARCHIVE_SAFETY", "severity": "critical", "message": err})
    if not sig_valid:
        findings.append({"check_id": "ED25519_SIGNATURE", "severity": "critical", "message": sig_message})
    if not digest_match:
        findings.append(
            {
                "check_id": "SHA256_DIGEST",
                "severity": "critical",
                "message": f"SHA-256 mismatch: observed {observed_sha256}, expected {expected_sha256 or '<missing>'}.",
            }
        )

    decision = "PASS_DEFINED_CHECKS" if (archive_result.safe and sig_valid and digest_match) else "REJECT"

    return {
        "decision": decision,
        "execution_performed": False,
        "observed_sha256": observed_sha256,
        "expected_sha256": expected_sha256,
        "digest_match": digest_match,
        "signature_valid": sig_valid,
        "signature_message": sig_message,
        "key_id": effective_key_id,
        "archive_safety": {
            "safe": archive_result.safe,
            "entry_count": archive_result.entry_count,
            "total_expanded_bytes": archive_result.total_expanded_bytes,
            "entries": archive_result.entries,
            "errors": archive_result.errors,
        },
        "findings": findings,
        "note": "PASS_DEFINED_CHECKS verifies cryptographic integrity and archive bounds only; it does not certify operational safety or engineering approval.",
    }


@app.post("/api/v1/verify/report")
def verify_report(req: ReportVerifyRequest) -> dict[str, Any]:
    valid, message = signing_service.verify_canonical_manifest(
        manifest=req.report_payload,
        signature_b64=req.signature_b64,
        key_id=req.key_id,
        context="resure-ot:report:v1",
    )
    return {
        "decision": "PASS_DEFINED_CHECKS" if valid else "REJECT",
        "signature_valid": valid,
        "message": message,
        "key_id": req.key_id,
    }

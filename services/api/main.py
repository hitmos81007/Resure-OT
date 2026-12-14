"""FastAPI entrypoint for ReSure-OT Sprint S0.1."""

from __future__ import annotations

import asyncio
import io
import json
import math
import time
import uuid
import zipfile
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, field_validator

from services.api.config import get_settings
from services.api.crypto import (
    SigningService,
    constant_time_hex_equal,
    inspect_zip_safety,
    is_valid_sha256_hex,
    sha256_hex,
)
from services.api.model_engine import (
    SCENARIO_DEFINITIONS,
    SUPPORTED_SIMBENCH_CODE,
    ensure_model_initialized,
    get_model_init_state,
    solve_benchmark_model,
    start_background_model_init,
)
from services.api.assurance_routes import router as assurance_router
from services.api.vault_routes import router as vault_router

settings = get_settings()
signing_service = SigningService(
    key_id=settings.signing_key_id,
    private_key_b64=settings.signing_private_key_b64,
    require_persistent=(settings.require_persistent_signing_key or settings.is_hosted_env),
)

_solve_semaphore = asyncio.Semaphore(settings.max_concurrent_solves)
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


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

@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_background_model_init()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    docs_url="/api/v1/docs",
    openapi_url="/api/v1/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)
app.include_router(vault_router)
app.include_router(assurance_router)


@app.middleware("http")
async def enforce_request_size_bounds(request: Request, call_next: Any) -> Response:
    is_upload = request.url.path.endswith("/demo/integrity") or (
        request.method == "POST" and request.url.path.endswith("/artifacts")
    )
    limit = settings.max_upload_bytes + (512 * 1024) if is_upload else settings.max_json_body_bytes

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            length_val = int(content_length)
        except ValueError:
            return JSONResponse(
                status_code=400,
                content={
                    "code": "INVALID_CONTENT_LENGTH",
                    "message": "Malformed Content-Length header.",
                    "correlation_id": str(uuid.uuid4()),
                },
            )
        if length_val > limit:
            return JSONResponse(
                status_code=413,
                content={
                    "code": "PAYLOAD_TOO_LARGE",
                    "message": f"Request body ({length_val} bytes) exceeds limit ({limit} bytes).",
                    "correlation_id": str(uuid.uuid4()),
                },
            )
    elif request.method in ("POST", "PUT", "PATCH"):
        # Enforce actual body limit even when Content-Length is omitted (e.g. chunked transfer)
        received = 0
        chunks: list[bytes] = []
        async for chunk in request.stream():
            received += len(chunk)
            if received > limit:
                return JSONResponse(
                    status_code=413,
                    content={
                        "code": "PAYLOAD_TOO_LARGE",
                        "message": f"Streamed request body exceeds limit ({limit} bytes).",
                        "correlation_id": str(uuid.uuid4()),
                    },
                )
            chunks.append(chunk)
        body_bytes = b"".join(chunks)

        async def _receive() -> dict[str, Any]:
            return {"type": "http.request", "body": body_bytes, "more_body": False}

        request._receive = _receive  # type: ignore[attr-defined]
    return await call_next(request)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": f"HTTP_{exc.status_code}",
            "message": exc.detail,
            "correlation_id": str(uuid.uuid4()),
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "code": "VALIDATION_ERROR",
            "message": "Invalid request parameters or non-finite values.",
            "correlation_id": str(uuid.uuid4()),
        },
    )


def enforce_rate_limit(request: Request) -> None:
    limit = settings.rate_limit_requests_per_minute
    if limit <= 0:
        return
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    bucket = _rate_buckets[client_ip]
    while bucket and (now - bucket[0]) > 60.0:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({limit} requests/minute). Please retry shortly.",
        )
    bucket.append(now)


def require_demo_enabled() -> None:
    if not settings.demo_enabled:
        raise HTTPException(
            status_code=403,
            detail="Public demo endpoints are disabled in this deployment (DEMO_ENABLED=false).",
        )


def _assert_finite_json(obj: Any) -> None:
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError("Non-finite float values (NaN/Inf) are not permitted.")
    elif isinstance(obj, dict):
        for v in obj.values():
            _assert_finite_json(v)
    elif isinstance(obj, list):
        for v in obj:
            _assert_finite_json(v)


class ModelSolveRequest(BaseModel):
    scenario: str = Field(default="baseline")
    load_scale_pct: float = Field(default=100.0, ge=50.0, le=150.0)
    sgen_scale_pct: float = Field(default=100.0, ge=0.0, le=150.0)

    @field_validator("load_scale_pct", "sgen_scale_pct")
    @classmethod
    def must_be_finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("Value must be finite.")
        return v


class ReportVerifyRequest(BaseModel):
    report_payload: dict[str, Any]
    signature_b64: str
    key_id: str

    @field_validator("report_payload")
    @classmethod
    def report_must_be_finite(cls, v: dict[str, Any]) -> dict[str, Any]:
        _assert_finite_json(v)
        return v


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

    init_snap = get_model_init_state()
    state = init_snap["state"]
    if state == "READY" and init_snap["summary"] is not None:
        meta = init_snap["summary"]
        checks["simbench_pandapower"] = {
            "status": "ready",
            "model_id": meta.model_id,
            "simbench_version": meta.simbench_version,
            "pandapower_version": meta.pandapower_version,
            "model_fingerprint": meta.model_fingerprint,
            "init_duration_seconds": init_snap["duration_seconds"],
        }
    elif state in ("UNINITIALIZED", "INITIALIZING"):
        if state == "UNINITIALIZED":
            start_background_model_init()
        checks["simbench_pandapower"] = {
            "status": "initializing",
            "model_id": init_snap["model_id"],
            "note": "SimBench network is preloading in background.",
        }
    else:
        checks["simbench_pandapower"] = {
            "status": "failed",
            "model_id": init_snap["model_id"],
            "reason": init_snap["error"] or "Initialization failed",
        }

    checks["cryptography_ed25519"] = {
        "status": "ready",
        "key_id": signing_service.key_id,
        "provenance": signing_service.provenance,
    }

    # Supabase Auth & Vault readiness (S2)
    if settings.supabase_url.strip() and settings.supabase_service_role_key.strip():
        checks["supabase"] = {
            "status": "ready",
            "configured": True,
            "note": "Supabase JWKS Auth, PostgREST, and Private Storage configured.",
        }
    else:
        checks["supabase"] = {
            "status": "not_configured",
            "configured": False,
            "reason": "SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY not configured.",
        }
    checks["openplc_sandbox"] = {
        "status": "not_implemented_s1",
        "configured": bool(settings.openplc_sandbox_url.strip()),
        "reason": "Hosted OpenPLC v4 sandbox & Modbus co-simulation are scheduled for Sprint S1; v4.4.0 verified locally in Docker.",
    }

    sb_status = checks["simbench_pandapower"]["status"]
    if sb_status == "ready" and checks["cryptography_ed25519"]["status"] == "ready":
        api_status = "ready"
    elif sb_status == "initializing":
        api_status = "initializing"
    else:
        api_status = "degraded"

    return {
        "status": api_status,
        "api_status": api_status,
        "recovery_readiness": "partial_foundation_only",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
    }


@app.get("/api/v1/capabilities")
def capabilities() -> dict[str, Any]:
    return {
        "sprint": "S0.1",
        "environment": settings.environment,
        "demo_enabled": settings.demo_enabled,
        "notice": "Controlled benchmark lab — not connected to a production grid.",
        "capabilities": {
            "simbench_pandapower_solve": {
                "available": True,
                "model_id": SUPPORTED_SIMBENCH_CODE,
                "scenarios": list(SCENARIO_DEFINITIONS.keys()),
            },
            "artifact_integrity_ed25519": {
                "available": settings.demo_enabled,
                "execution": False,
                "max_upload_bytes": settings.max_upload_bytes,
                "key_provenance": signing_service.provenance,
            },
            "openplc_v4_hosted_execution": {
                "available": False,
                "status": "planned_s1",
                "local_verification": "OpenPLC Runtime v4.4.0 verified locally via Docker (REST /api/version, /api/capabilities, JWT auth, /api/ping, /api/status). Editor v4 GUI export pending user setup.",
            },
            "supabase_auth_vault": {
                "available": bool(settings.supabase_url.strip() and settings.supabase_service_role_key.strip()),
                "status": "ready"
                if (settings.supabase_url.strip() and settings.supabase_service_role_key.strip())
                else "not_configured",
            },
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/v1/models")
async def list_models() -> dict[str, Any]:
    try:
        meta = await asyncio.to_thread(ensure_model_initialized, 55.0)
    except TimeoutError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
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
                "model_fingerprint": meta.model_fingerprint,
                "scenarios": list(SCENARIO_DEFINITIONS.values()),
            }
        ]
    }


@app.post("/api/v1/models/{model_id}/solve", dependencies=[Depends(enforce_rate_limit)])
async def solve_model(model_id: str, req: ModelSolveRequest) -> dict[str, Any]:
    try:
        async with asyncio.timeout(0.25):
            await _solve_semaphore.acquire()
    except TimeoutError as exc:
        raise HTTPException(
            status_code=503,
            detail="Power flow solver busy (concurrency limit reached). Please retry.",
        ) from exc

    loop = asyncio.get_running_loop()

    def _run_and_release() -> dict[str, Any]:
        try:
            return solve_benchmark_model(
                model_id=model_id,
                scenario=req.scenario,
                load_scale_pct=req.load_scale_pct,
                sgen_scale_pct=req.sgen_scale_pct,
            )
        finally:
            # Release semaphore ONLY after the underlying worker thread actually completes
            loop.call_soon_threadsafe(_solve_semaphore.release)

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_run_and_release),
            timeout=settings.solve_timeout_seconds,
        )
    except TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail=f"Power flow calculation exceeded {settings.solve_timeout_seconds}s timeout.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/v1/demo/catalog", dependencies=[Depends(require_demo_enabled)])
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


@app.get("/api/v1/demo/sample-artifact", dependencies=[Depends(require_demo_enabled)])
def download_sample_artifact() -> Response:
    return Response(
        content=SAMPLE_ZIP_BYTES,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="resure-ot-lab-sample-v1.zip"',
            "X-Artifact-SHA256": SAMPLE_ZIP_SHA256,
        },
    )


@app.post(
    "/api/v1/demo/integrity",
    dependencies=[Depends(require_demo_enabled), Depends(enforce_rate_limit)],
)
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

    if manifest_json.strip():
        try:
            manifest = json.loads(manifest_json)
            if not isinstance(manifest, dict):
                raise ValueError("Manifest must be a JSON object.")
            _assert_finite_json(manifest)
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
    sha256_format_valid = is_valid_sha256_hex(expected_sha256)
    digest_match = sha256_format_valid and constant_time_hex_equal(observed_sha256, expected_sha256)

    findings: list[dict[str, str]] = []
    if not archive_result.safe:
        for err in archive_result.errors:
            findings.append({"check_id": "ARCHIVE_SAFETY", "severity": "critical", "message": err})
    if not sig_valid:
        findings.append({"check_id": "ED25519_SIGNATURE", "severity": "critical", "message": sig_message})
    if not sha256_format_valid:
        findings.append(
            {
                "check_id": "SHA256_FORMAT_INVALID",
                "severity": "critical",
                "message": "Manifest 'sha256' field must be a 64-character hexadecimal string.",
            }
        )
    elif not digest_match:
        findings.append(
            {
                "check_id": "SHA256_DIGEST",
                "severity": "critical",
                "message": f"SHA-256 mismatch: observed {observed_sha256}, expected {expected_sha256}.",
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


@app.post("/api/v1/verify/report", dependencies=[Depends(enforce_rate_limit)])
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


@app.get("/api/v1/testbed/status")
def testbed_status() -> dict[str, Any]:
    from pathlib import Path

    st_path = Path("lab/plc_projects/feeder_load_mgmt/feeder_load_mgmt/pous/programs/main.st")
    st_sha256 = sha256_hex(st_path.read_bytes()) if st_path.exists() else None
    return {
        "sprint": "S1",
        "plc_program": {
            "name": "feeder_load_mgmt",
            "language": "IEC 61131-3 Structured Text",
            "target_board": "OpenPLC Runtime v4",
            "compiler": "openplc-cli / STruC++ 0.7.0",
            "st_source_exists": st_path.exists(),
            "st_sha256": st_sha256,
            "io_contract": {
                "inputs": [
                    {"address": "%MW0 (HR 3)", "name": "FeederMinVoltageMilliPU", "type": "INT", "unit": "mPU"},
                    {"address": "%MW1 (HR 4)", "name": "MaxLineLoadingPctX10", "type": "INT", "unit": "0.1%"},
                    {"address": "%MW2 (HR 5)", "name": "ExternalGridPowerKW", "type": "INT", "unit": "kW"},
                    {"address": "%MW3 (HR 6)", "name": "InputSeq", "type": "INT", "unit": "seq"},
                ],
                "outputs": [
                    {"address": "%QX0.0 (Coil 0)", "name": "LoadShedStage1Cmd", "type": "BOOL"},
                    {"address": "%QX0.1 (Coil 1)", "name": "LoadShedStage2Cmd", "type": "BOOL"},
                    {"address": "%QX0.2 (Coil 2)", "name": "PvCurtailCmd", "type": "BOOL"},
                    {"address": "%QW0 (HR 0)", "name": "SupervisoryActionCode", "type": "INT"},
                    {"address": "%QW1 (HR 1)", "name": "HeartbeatCounter", "type": "INT"},
                    {"address": "%QW2 (HR 2)", "name": "AckSeq", "type": "INT"},
                ],
            },
        },
        "runtime_isolation": {
            "operational_network": "resure-op-net (isolated bridge, 127.0.0.1:8443/502)",
            "sandbox_network": "resure-sandbox-net (isolated bridge, 127.0.0.1:8444/503)",
            "public_exposure": False,
        },
        "hosted_execution_available": False,
    }

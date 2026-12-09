"""Sprint S0.1 API, Cryptography, Archive Safety, Bounds, and SimBench/pandapower regression tests."""

from __future__ import annotations

import base64
import io
import json
import zipfile
from unittest.mock import patch

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from services.api import main as api_main
from services.api.crypto import SigningService
from services.api.main import (
    SAMPLE_MANIFEST,
    SAMPLE_SIGNATURE_B64,
    SAMPLE_ZIP_BYTES,
    app,
    signing_service,
)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


@pytest.mark.asyncio
async def test_health_and_readiness_honest_even_when_env_configured() -> None:
    async with _client() as client:
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        with patch.object(api_main.settings, "supabase_url", "https://example.supabase.co"), patch.object(
            api_main.settings, "openplc_sandbox_url", "https://127.0.0.1:8444"
        ):
            r_ready_early = await client.get("/health/ready")
            assert r_ready_early.status_code == 200
            assert r_ready_early.json()["api_status"] in ("initializing", "ready")

            api_main.ensure_model_initialized()
            r_ready = await client.get("/health/ready")
            assert r_ready.status_code == 200
            body = r_ready.json()
            assert body["api_status"] == "ready"
            assert body["recovery_readiness"] == "partial_foundation_only"
            assert body["checks"]["simbench_pandapower"]["status"] == "ready"
            assert body["checks"]["cryptography_ed25519"]["status"] == "ready"
            assert body["checks"]["supabase"]["status"] in ("ready", "not_configured")
            assert body["checks"]["supabase"]["configured"] is True
            assert body["checks"]["openplc_sandbox"]["status"] == "not_implemented_s1"
            assert body["checks"]["openplc_sandbox"]["configured"] is True


@pytest.mark.asyncio
async def test_capabilities_honest_reporting() -> None:
    async with _client() as client:
        resp = await client.get("/api/v1/capabilities")
        assert resp.status_code == 200
        caps = resp.json()["capabilities"]
        assert caps["simbench_pandapower_solve"]["available"] is True
        assert caps["artifact_integrity_ed25519"]["available"] is True
        assert caps["artifact_integrity_ed25519"]["execution"] is False
        assert caps["openplc_v4_hosted_execution"]["available"] is False
        assert isinstance(caps["supabase_auth_vault"]["available"], bool)


@pytest.mark.asyncio
async def test_models_weighted_peak_and_numerical_changes() -> None:
    async with _client() as client:
        r_list = await client.get("/api/v1/models")
        assert r_list.status_code == 200
        models = r_list.json()["models"]
        assert len(models) == 1
        assert models[0]["model_id"] == "1-LV-rural1--0-sw"
        assert len(models[0]["model_fingerprint"]) == 64

        r_base = await client.post(
            "/api/v1/models/1-LV-rural1--0-sw/solve",
            json={"scenario": "baseline", "load_scale_pct": 100.0, "sgen_scale_pct": 100.0},
        )
        assert r_base.status_code == 200
        d_base = r_base.json()
        assert d_base["converged"] is True
        assert d_base["applied_load_profiles_count"] == 0

        r_peak = await client.post(
            "/api/v1/models/1-LV-rural1--0-sw/solve",
            json={"scenario": "peak_profile", "load_scale_pct": 120.0, "sgen_scale_pct": 50.0},
        )
        assert r_peak.status_code == 200
        d_peak = r_peak.json()
        assert d_peak["converged"] is True
        assert d_peak["applied_load_profiles_count"] == 13
        assert d_peak["summary"]["total_load_p_mw"] != d_base["summary"]["total_load_p_mw"]
        assert d_peak["summary"]["vm_pu_min"] != d_base["summary"]["vm_pu_min"]
        assert d_peak["result_hash"] != d_base["result_hash"]


@pytest.mark.asyncio
async def test_solve_nonconvergence_and_nonfinite_rejected() -> None:
    async with _client() as client:
        # Non-finite JSON must be rejected with 422
        r_nan = await client.post(
            "/api/v1/models/1-LV-rural1--0-sw/solve",
            content=b'{"scenario":"baseline","load_scale_pct":NaN,"sgen_scale_pct":100}',
            headers={"Content-Type": "application/json"},
        )
        assert r_nan.status_code == 422

        # Simulated solver non-convergence returns structured INCONCLUSIVE without 500
        with patch("services.api.model_engine.pp.runpp", side_effect=RuntimeError("Mocked non-convergence")):
            r_nc = await client.post(
                "/api/v1/models/1-LV-rural1--0-sw/solve",
                json={"scenario": "baseline", "load_scale_pct": 100.0, "sgen_scale_pct": 100.0},
            )
            assert r_nc.status_code == 200
            body = r_nc.json()
            assert body["converged"] is False
            assert body["decision"] == "INCONCLUSIVE"


@pytest.mark.asyncio
async def test_persistent_signing_key_across_restarts() -> None:
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())).decode("ascii")

    svc1 = SigningService(key_id="persist-k1", private_key_b64=priv_b64, require_persistent=True)
    svc2 = SigningService(key_id="persist-k1", private_key_b64=priv_b64, require_persistent=True)
    assert svc1.provenance == "configured_server_key"
    assert svc1.public_key_b64 == svc2.public_key_b64

    manifest = {"artifact": "sample.zip", "sha256": "a" * 64}
    sig = svc1.sign_canonical_manifest(manifest)
    ok, _ = svc2.verify_canonical_manifest(manifest, sig, "persist-k1")
    assert ok is True

    with pytest.raises(RuntimeError):
        SigningService(key_id="persist-k1", private_key_b64="", require_persistent=True)


@pytest.mark.asyncio
async def test_demo_enabled_enforcement() -> None:
    async with _client() as client:
        with patch.object(api_main.settings, "demo_enabled", False):
            assert (await client.get("/api/v1/demo/catalog")).status_code == 403
            assert (await client.get("/api/v1/demo/sample-artifact")).status_code == 403
            r_int = await client.post(
                "/api/v1/demo/integrity",
                files={"file": ("sample.zip", SAMPLE_ZIP_BYTES, "application/zip")},
            )
            assert r_int.status_code == 403


@pytest.mark.asyncio
async def test_demo_integrity_valid_tampered_unknown_malformed() -> None:
    async with _client() as client:
        # 1. Valid sample
        r_ok = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("resure-ot-lab-sample-v1.zip", SAMPLE_ZIP_BYTES, "application/zip")},
            data={
                "manifest_json": json.dumps(SAMPLE_MANIFEST),
                "signature_b64": SAMPLE_SIGNATURE_B64,
                "key_id": signing_service.key_id,
            },
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["decision"] == "PASS_DEFINED_CHECKS"

        # 2. Tampered ZIP
        tampered = bytearray(SAMPLE_ZIP_BYTES)
        tampered[-1] ^= 0xFF
        r_tamp = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("tampered.zip", bytes(tampered), "application/zip")},
            data={
                "manifest_json": json.dumps(SAMPLE_MANIFEST),
                "signature_b64": SAMPLE_SIGNATURE_B64,
                "key_id": signing_service.key_id,
            },
        )
        assert r_tamp.status_code == 200
        assert r_tamp.json()["decision"] == "REJECT"
        assert r_tamp.json()["digest_match"] is False

        # 3. Unknown signer
        r_unk = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("sample.zip", SAMPLE_ZIP_BYTES, "application/zip")},
            data={
                "manifest_json": json.dumps(SAMPLE_MANIFEST),
                "signature_b64": SAMPLE_SIGNATURE_B64,
                "key_id": "unknown-signer",
            },
        )
        assert r_unk.status_code == 200
        assert r_unk.json()["decision"] == "REJECT"
        assert r_unk.json()["signature_valid"] is False

        # 4. Corrupted ZIP
        r_corrupt = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("corrupt.zip", b"not-a-zip", "application/zip")},
        )
        assert r_corrupt.status_code == 200
        assert r_corrupt.json()["decision"] == "REJECT"
        assert r_corrupt.json()["archive_safety"]["safe"] is False

        # 5. Malformed manifest_json -> 422
        r_mal = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("sample.zip", SAMPLE_ZIP_BYTES, "application/zip")},
            data={"manifest_json": "{bad-json"},
        )
        assert r_mal.status_code == 422

        # 6. Path traversal + nested archive -> REJECT
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../escape.txt", "bad")
            zf.writestr("nested.zip", b"PK\x03\x04")
        r_evil = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("evil.zip", buf.getvalue(), "application/zip")},
        )
        assert r_evil.status_code == 200
        assert r_evil.json()["decision"] == "REJECT"
        assert len(r_evil.json()["archive_safety"]["errors"]) >= 2


@pytest.mark.asyncio
async def test_request_size_bounds_and_rate_limit() -> None:
    async with _client() as client:
        # Oversized Content-Length rejected with 413
        r_big = await client.post(
            "/api/v1/verify/report",
            content=b"{}",
            headers={"Content-Type": "application/json", "Content-Length": str(1024 * 1024)},
        )
        assert r_big.status_code == 413

        # Rate limit enforcement
        api_main._rate_buckets.clear()
        with patch.object(api_main.settings, "rate_limit_requests_per_minute", 2):
            report = {"run_id": "r1", "decision": "PASS_DEFINED_CHECKS"}
            sig = signing_service.sign_canonical_manifest(report, context="resure-ot:report:v1")
            payload = {"report_payload": report, "signature_b64": sig, "key_id": signing_service.key_id}
            assert (await client.post("/api/v1/verify/report", json=payload)).status_code == 200
            assert (await client.post("/api/v1/verify/report", json=payload)).status_code == 200
            assert (await client.post("/api/v1/verify/report", json=payload)).status_code == 429
        api_main._rate_buckets.clear()


@pytest.mark.asyncio
async def test_readiness_initializing_and_failed_states() -> None:
    async with _client() as client:
        with patch.object(
            api_main,
            "get_model_init_state",
            return_value={
                "state": "INITIALIZING",
                "model_id": "1-LV-rural1--0-sw",
                "duration_seconds": None,
                "error": None,
                "summary": None,
            },
        ):
            r_init = await client.get("/health/ready")
            assert r_init.status_code == 200
            assert r_init.json()["api_status"] == "initializing"
            assert r_init.json()["checks"]["simbench_pandapower"]["status"] == "initializing"

        with patch.object(
            api_main,
            "get_model_init_state",
            return_value={
                "state": "FAILED",
                "model_id": "1-LV-rural1--0-sw",
                "duration_seconds": 1.2,
                "error": "Simulated load error",
                "summary": None,
            },
        ):
            r_fail = await client.get("/health/ready")
            assert r_fail.status_code == 200
            assert r_fail.json()["api_status"] == "degraded"
            assert r_fail.json()["checks"]["simbench_pandapower"]["status"] == "failed"


@pytest.mark.asyncio
async def test_verify_report_valid_and_tampered() -> None:
    report = {"run_id": "run-001", "decision": "PASS_DEFINED_CHECKS", "model_id": "1-LV-rural1--0-sw"}
    sig = signing_service.sign_canonical_manifest(report, context="resure-ot:report:v1")
    async with _client() as client:
        r_ok = await client.post(
            "/api/v1/verify/report",
            json={"report_payload": report, "signature_b64": sig, "key_id": signing_service.key_id},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["decision"] == "PASS_DEFINED_CHECKS"

        tampered = dict(report, decision="REJECT")
        r_bad = await client.post(
            "/api/v1/verify/report",
            json={"report_payload": tampered, "signature_b64": sig, "key_id": signing_service.key_id},
        )
        assert r_bad.status_code == 200
        assert r_bad.json()["decision"] == "REJECT"


def test_fingerprint_changes_when_switch_mutated() -> None:
    from copy import deepcopy
    from services.api.model_engine import _compute_network_fingerprint, _load_base_simbench_net

    net1 = deepcopy(_load_base_simbench_net("1-LV-rural1--0-sw"))
    fp1 = _compute_network_fingerprint(net1, "1-LV-rural1--0-sw")
    net2 = deepcopy(net1)
    net2.switch.at[0, "closed"] = not bool(net2.switch.at[0, "closed"])
    fp2 = _compute_network_fingerprint(net2, "1-LV-rural1--0-sw")
    assert fp1 != fp2


@pytest.mark.asyncio
async def test_testbed_status_endpoint() -> None:
    async with _client() as client:
        resp = await client.get("/api/v1/testbed/status")
        assert resp.status_code == 200
        body = resp.json()
        assert body["plc_program"]["name"] == "feeder_load_mgmt"
        assert body["plc_program"]["st_source_exists"] is True
        assert len(body["plc_program"]["st_sha256"]) == 64
        assert body["hosted_execution_available"] is False

"""Sprint S0 API, Cryptography, Archive Safety, and SimBench/pandapower tests."""

from __future__ import annotations

import io
import json
import zipfile

import httpx
import pytest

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
async def test_health_and_readiness() -> None:
    async with _client() as client:
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_ready = await client.get("/health/ready")
        assert r_ready.status_code == 200
        body = r_ready.json()
        assert body["status"] == "ready"
        assert body["checks"]["simbench_pandapower"]["status"] == "ready"
        assert body["checks"]["cryptography_ed25519"]["status"] == "ready"
        assert body["checks"]["openplc_sandbox"]["status"] == "unavailable"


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


@pytest.mark.asyncio
async def test_models_and_solve_real_simbench() -> None:
    async with _client() as client:
        r_list = await client.get("/api/v1/models")
        assert r_list.status_code == 200
        models = r_list.json()["models"]
        assert len(models) == 1
        assert models[0]["model_id"] == "1-LV-rural1--0-sw"
        assert models[0]["buses"] == 15
        assert models[0]["lines"] == 13

        r_base = await client.post(
            "/api/v1/models/1-LV-rural1--0-sw/solve",
            json={"scenario": "baseline", "load_scale_pct": 100.0, "sgen_scale_pct": 100.0},
        )
        assert r_base.status_code == 200
        d_base = r_base.json()
        assert d_base["converged"] is True
        assert len(d_base["buses"]) == 15
        assert len(d_base["lines"]) == 13

        r_peak = await client.post(
            "/api/v1/models/1-LV-rural1--0-sw/solve",
            json={"scenario": "peak_profile", "load_scale_pct": 120.0, "sgen_scale_pct": 50.0},
        )
        assert r_peak.status_code == 200
        d_peak = r_peak.json()
        assert d_peak["converged"] is True
        assert d_peak["result_hash"] != d_base["result_hash"]

        r_bad = await client.post(
            "/api/v1/models/1-LV-rural1--0-sw/solve",
            json={"scenario": "baseline", "load_scale_pct": 500.0},
        )
        assert r_bad.status_code == 422


@pytest.mark.asyncio
async def test_demo_integrity_valid_sample() -> None:
    async with _client() as client:
        r_sample = await client.get("/api/v1/demo/sample-artifact")
        assert r_sample.status_code == 200
        assert r_sample.content == SAMPLE_ZIP_BYTES

        resp = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("resure-ot-lab-sample-v1.zip", SAMPLE_ZIP_BYTES, "application/zip")},
            data={
                "manifest_json": json.dumps(SAMPLE_MANIFEST),
                "signature_b64": SAMPLE_SIGNATURE_B64,
                "key_id": signing_service.key_id,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["decision"] == "PASS_DEFINED_CHECKS"
        assert body["execution_performed"] is False
        assert body["digest_match"] is True
        assert body["signature_valid"] is True
        assert body["archive_safety"]["safe"] is True


@pytest.mark.asyncio
async def test_demo_integrity_rejects_tampered_zip() -> None:
    tampered = bytearray(SAMPLE_ZIP_BYTES)
    tampered[-1] ^= 0xFF
    async with _client() as client:
        resp = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("tampered.zip", bytes(tampered), "application/zip")},
            data={
                "manifest_json": json.dumps(SAMPLE_MANIFEST),
                "signature_b64": SAMPLE_SIGNATURE_B64,
                "key_id": signing_service.key_id,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["decision"] == "REJECT"
        assert body["digest_match"] is False


@pytest.mark.asyncio
async def test_demo_integrity_rejects_unknown_signer() -> None:
    async with _client() as client:
        resp = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("sample.zip", SAMPLE_ZIP_BYTES, "application/zip")},
            data={
                "manifest_json": json.dumps(SAMPLE_MANIFEST),
                "signature_b64": SAMPLE_SIGNATURE_B64,
                "key_id": "untrusted-attacker-key",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["decision"] == "REJECT"
        assert body["signature_valid"] is False


@pytest.mark.asyncio
async def test_demo_integrity_rejects_path_traversal_and_nested_zip() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../escape.txt", "bad")
        zf.writestr("nested.zip", b"PK\x03\x04")
    async with _client() as client:
        resp = await client.post(
            "/api/v1/demo/integrity",
            files={"file": ("evil.zip", buf.getvalue(), "application/zip")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["decision"] == "REJECT"
        assert body["archive_safety"]["safe"] is False
        assert len(body["archive_safety"]["errors"]) >= 2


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

        tampered_report = dict(report, decision="REJECT")
        r_bad = await client.post(
            "/api/v1/verify/report",
            json={"report_payload": tampered_report, "signature_b64": sig, "key_id": signing_service.key_id},
        )
        assert r_bad.status_code == 200
        assert r_bad.json()["decision"] == "REJECT"

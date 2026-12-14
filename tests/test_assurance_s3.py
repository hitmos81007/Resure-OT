"""Sprint S3 Recovery Assurance Engine, Policy Engine, Oscillation Detection, and Signed Report tests."""

from __future__ import annotations

import io
import zipfile
from unittest.mock import MagicMock, patch

import httpx
import pytest

from services.api import auth as api_auth
from services.api.crypto import SigningService, sha256_hex
from services.api.main import app
from services.ot_bridge.modbus_client import OpenPLCModbusClient
from services.ot_bridge.openplc_client import CompilationResult, OpenPLCRuntimeClient
from services.worker.assurance_engine import evaluate_recovery_candidate
from services.worker.policy_engine import detect_control_oscillations, evaluate_cosim_policies


def _make_valid_bundle() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("src/generated.hpp", "// gen")
        zf.writestr("src/program.st", "PROGRAM main\nVAR\n  V AT %MW0 : INT := 1000;\nEND_VAR\nEND_PROGRAM\n")
        zf.writestr("src/pou_MAIN.cpp", "// main")
        zf.writestr("src/configuration.cpp", "// cfg")
        zf.writestr("src/debug-map.json", "{}")
        zf.writestr("src/strucpp_runtime/include/iec_std_lib.hpp", "// std")
        zf.writestr(
            "src/conf/modbus_slave.json",
            '{"network_configuration":{"host":"0.0.0.0","port":502},"buffer_mapping":{"holding_registers":{"qw_count":3,"mw_count":4},"coils":{"qx_bits":8}}}',
        )
    return buf.getvalue()


def _make_cosim_trace(vm_min: float, loading: float, actions: list[int]) -> dict:
    return {
        "cosim_status": "COMPLETED",
        "scenario": "peak_profile",
        "trace_hash": "a" * 64,
        "deterministic_numerical_hash": "b" * 64,
        "trace": [
            {
                "step": i + 1,
                "plc_outputs_logical": {"SupervisoryActionCode": act},
                "after": {"vm_pu_min": vm_min, "line_loading_max_pct": loading},
            }
            for i, act in enumerate(actions)
        ],
    }


def test_policy_engine_detects_oscillation_voltage_thermal_and_inconclusive() -> None:
    osc, seq = detect_control_oscillations(_make_cosim_trace(0.98, 45.0, [2, 0, 2])["trace"])
    assert osc is True
    assert seq == [2, 0, 2]

    r_osc = evaluate_cosim_policies([_make_cosim_trace(0.98, 45.0, [2, 0, 2])])
    assert r_osc.decision == "REJECTED"
    assert any(f["check_id"] == "POL-OSC-01" for f in r_osc.findings)

    r_volt = evaluate_cosim_policies([_make_cosim_trace(0.91, 45.0, [1, 1, 1])])
    assert r_volt.decision == "REJECTED"
    assert any(f["check_id"] == "POL-VOLT-01" for f in r_volt.findings)

    r_therm = evaluate_cosim_policies([_make_cosim_trace(0.98, 92.0, [1, 1, 1])])
    assert r_therm.decision == "REJECTED"
    assert any(f["check_id"] == "POL-THERM-01" for f in r_therm.findings)

    r_inc = evaluate_cosim_policies([{"cosim_status": "INCONCLUSIVE", "scenario": "peak_profile", "error": "timeout"}])
    assert r_inc.decision == "INCONCLUSIVE"

    r_ok = evaluate_cosim_policies([_make_cosim_trace(0.99, 40.0, [0, 0, 0])])
    assert r_ok.decision == "RECOMMENDED"


def test_assurance_pipeline_gates_skip_execution_on_tamper_or_wrong_asset() -> None:
    signer = SigningService(key_id="s3-test-k1")
    bundle = _make_valid_bundle()
    manifest = {"asset_id": "asset-1", "sha256": sha256_hex(bundle)}
    sig = signer.sign_canonical_manifest(manifest, context="resure-ot:artifact:v1")

    fake_plc = MagicMock(spec=OpenPLCRuntimeClient)
    fake_mb = MagicMock(spec=OpenPLCModbusClient)

    # Wrong asset -> REJECTED, OpenPLC upload_and_compile never called
    res_wrong = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-OTHER",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id="s3-test-k1",
        signing_service=signer,
        openplc_client=fake_plc,
        modbus_client=fake_mb,
    )
    assert res_wrong["decision"] == "REJECTED"
    fake_plc.upload_and_compile.assert_not_called()

    # Valid candidate + unavailable runtime -> INCONCLUSIVE + valid signed report
    res_unavail = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id="s3-test-k1",
        signing_service=signer,
        openplc_client=None,
        modbus_client=None,
    )
    assert res_unavail["decision"] == "INCONCLUSIVE"
    ok_sig, _ = signer.verify_canonical_manifest(
        res_unavail["report_payload"], res_unavail["signature_b64"], "s3-test-k1", context="resure-ot:report:v1"
    )
    assert ok_sig is True


def test_assurance_pipeline_full_recommended_and_signed_report() -> None:
    signer = SigningService(key_id="s3-test-k1")
    bundle = _make_valid_bundle()
    manifest = {"asset_id": "asset-1", "sha256": sha256_hex(bundle)}
    sig = signer.sign_canonical_manifest(manifest, context="resure-ot:artifact:v1")

    fake_plc = MagicMock(spec=OpenPLCRuntimeClient)
    fake_plc.upload_and_compile.return_value = CompilationResult("SUCCESS", 0, ["OK"], 1.2)
    fake_mb = MagicMock(spec=OpenPLCModbusClient)

    res = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id="s3-test-k1",
        signing_service=signer,
        openplc_client=fake_plc,
        modbus_client=fake_mb,
        scenarios=["normal_profile"],
        cosim_runner=lambda *_args, **_kw: _make_cosim_trace(1.01, 25.0, [0, 0, 0]),
    )
    assert res["decision"] == "RECOMMENDED"
    assert res["prd_equivalent"] == "PASS_DEFINED_CHECKS"
    fake_plc.start_plc.assert_called_once()
    fake_plc.stop_plc.assert_called()
    ok_sig, _ = signer.verify_canonical_manifest(
        res["report_payload"], res["signature_b64"], "s3-test-k1", context="resure-ot:report:v1"
    )
    assert ok_sig is True


@pytest.mark.asyncio
async def test_policies_endpoint_and_human_decision_gate() -> None:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        r_pol = await client.get("/api/v1/policies")
        assert r_pol.status_code == 200
        assert len(r_pol.json()["policies"]) == 4

        mock_store = MagicMock()
        mock_store.get_active_membership.return_value = {"org_id": "org-1", "user_id": "u-app", "role": "approver", "status": "active"}
        with patch.object(api_auth, "verify_supabase_jwt", return_value={"sub": "u-app"}), patch(
            "services.api.supabase_store.get_supabase_store", return_value=mock_store
        ), patch("services.api.assurance_routes.get_supabase_store", return_value=mock_store):
            # Cannot approve REJECTED run -> 409
            r_rej = await client.post(
                "/api/v1/runs/run-1/decision",
                headers={"Authorization": "Bearer valid"},
                json={"run_decision": "REJECTED", "human_decision": "approved_for_reviewed_recovery", "rationale": "try"},
            )
            assert r_rej.status_code == 409

            # Approving RECOMMENDED run -> 200 with auto_restore_executed=False
            r_ok = await client.post(
                "/api/v1/runs/run-2/decision",
                headers={"Authorization": "Bearer valid"},
                json={"run_decision": "RECOMMENDED", "human_decision": "approved_for_reviewed_recovery", "rationale": "reviewed"},
            )
            assert r_ok.status_code == 200
            assert r_ok.json()["auto_restore_executed"] is False

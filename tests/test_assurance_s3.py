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
from services.worker.policy_engine import REQUIRED_SCENARIOS, detect_control_oscillations, evaluate_cosim_policies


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


def _make_cosim_trace(scenario: str, vm_min: float, vm_max: float, loading: float, actions: list[int]) -> dict:
    return {
        "cosim_status": "COMPLETED",
        "scenario": scenario,
        "trace_hash": "a" * 64,
        "deterministic_numerical_hash": "b" * 64,
        "trace": [
            {
                "step": i + 1,
                "before": {"vm_pu_min": vm_min, "line_loading_max_pct": loading},
                "plc_inputs": {"InputSeq": i + 1},
                "plc_outputs_logical": {"SupervisoryActionCode": act, "AckSeq": i + 1},
                "heartbeat_counter": 100 + i,
                "after": {"vm_pu_min": vm_min, "vm_pu_max": vm_max, "line_loading_max_pct": loading},
            }
            for i, act in enumerate(actions)
        ],
    }


def _all_ok_scenarios() -> list[dict]:
    return [_make_cosim_trace(sc, 0.99, 1.03, 40.0, [0, 0, 0]) for sc in REQUIRED_SCENARIOS]


def test_policy_engine_detects_oscillation_voltage_thermal_and_missing_scenarios() -> None:
    osc, seq = detect_control_oscillations(_make_cosim_trace("peak_profile", 0.98, 1.02, 45.0, [2, 0, 2])["trace"])
    assert osc is True
    assert seq == [2, 0, 2]

    r_osc = evaluate_cosim_policies([_make_cosim_trace(sc, 0.98, 1.02, 45.0, [2, 0, 2] if sc == "peak_profile" else [0, 0, 0]) for sc in REQUIRED_SCENARIOS])
    assert r_osc.decision == "REJECTED"
    assert any(f["check_id"] == "POL-OSC-01" for f in r_osc.findings)

    # Upper voltage limit (> 1.06 pu)
    r_overv = evaluate_cosim_policies([_make_cosim_trace(sc, 1.01, 1.08 if sc == "normal_profile" else 1.02, 30.0, [0, 0, 0]) for sc in REQUIRED_SCENARIOS])
    assert r_overv.decision == "REJECTED"
    assert any(f["check_id"] == "POL-VOLT-01" for f in r_overv.findings)

    # Lower voltage limit (< 0.94 pu)
    r_underv = evaluate_cosim_policies([_make_cosim_trace(sc, 0.91 if sc == "peak_profile" else 1.0, 1.02, 45.0, [1, 1, 1]) for sc in REQUIRED_SCENARIOS])
    assert r_underv.decision == "REJECTED"

    # Thermal limit (> 85%)
    r_therm = evaluate_cosim_policies([_make_cosim_trace(sc, 0.98, 1.02, 92.0 if sc == "peak_profile" else 30.0, [1, 1, 1]) for sc in REQUIRED_SCENARIOS])
    assert r_therm.decision == "REJECTED"
    assert any(f["check_id"] == "POL-THERM-01" for f in r_therm.findings)

    # Missing required scenarios -> INCONCLUSIVE (never RECOMMENDED on subset)
    r_missing = evaluate_cosim_policies([_make_cosim_trace("normal_profile", 1.0, 1.02, 20.0, [0, 0, 0])])
    assert r_missing.decision == "INCONCLUSIVE"

    # Passing all required scenarios -> RECOMMENDED
    r_ok = evaluate_cosim_policies(_all_ok_scenarios())
    assert r_ok.decision == "RECOMMENDED"


def test_assurance_pipeline_gates_allowlist_and_revoked_key() -> None:
    signer = SigningService(key_id="s3-test-k1")
    bundle = _make_valid_bundle()
    digest = sha256_hex(bundle)
    manifest = {"asset_id": "asset-1", "sha256": digest}
    sig = signer.sign_canonical_manifest(manifest, context="resure-ot:artifact:v1")

    fake_plc = MagicMock(spec=OpenPLCRuntimeClient)
    fake_mb = MagicMock(spec=OpenPLCModbusClient)

    # 1. Wrong asset -> REJECTED, OpenPLC upload_and_compile never called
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

    # 2. Unallowlisted artifact -> REJECTED, OpenPLC upload_and_compile never called
    res_unallow = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id="s3-test-k1",
        signing_service=signer,
        allowlisted_sha256s={"0" * 64},
        openplc_client=fake_plc,
        modbus_client=fake_mb,
    )
    assert res_unallow["decision"] == "REJECTED"
    fake_plc.upload_and_compile.assert_not_called()

    # 3. Missing/unverified baseline -> REJECTED
    res_nobase = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id="s3-test-k1",
        signing_service=signer,
        baseline_verified=False,
        baseline_error="No active baseline",
        openplc_client=fake_plc,
        modbus_client=fake_mb,
    )
    assert res_nobase["decision"] == "REJECTED"
    fake_plc.upload_and_compile.assert_not_called()

    # 4. Revoked key -> REJECTED
    signer_rev = SigningService(key_id="rev-k1")
    sig_rev = signer_rev.sign_canonical_manifest(manifest, context="resure-ot:artifact:v1")
    signer_rev.revoke_key("rev-k1")
    res_rev = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig_rev,
        key_id="rev-k1",
        signing_service=signer_rev,
    )
    assert res_rev["decision"] == "REJECTED"


def test_assurance_pipeline_full_recommended_and_signed_report() -> None:
    signer = SigningService(key_id="s3-test-k1")
    bundle = _make_valid_bundle()
    digest = sha256_hex(bundle)
    manifest = {"asset_id": "asset-1", "sha256": digest}
    sig = signer.sign_canonical_manifest(manifest, context="resure-ot:artifact:v1")

    fake_plc = MagicMock(spec=OpenPLCRuntimeClient)
    fake_plc.get_status.return_value = {"status": "STATUS:RUNNING"}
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
        baseline_bytes=bundle,
        baseline_verified=True,
        allowlisted_sha256s={digest},
        openplc_client=fake_plc,
        modbus_client=fake_mb,
        cosim_runner=lambda _mb, scenario="normal_profile", **_kw: _make_cosim_trace(scenario, 1.01, 1.03, 25.0, [0, 0, 0]),
    )
    assert res["decision"] == "RECOMMENDED"
    assert res["prd_equivalent"] == "PASS_DEFINED_CHECKS"
    assert fake_plc.start_plc.call_count == len(REQUIRED_SCENARIOS)
    ok_sig, _ = signer.verify_canonical_manifest(
        res["report_payload"], res["signature_b64"], "s3-test-k1", context="resure-ot:report:v1"
    )
    assert ok_sig is True


@pytest.mark.asyncio
async def test_human_decision_verifies_persisted_run_and_report_signature() -> None:
    from services.api.main import signing_service

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        mock_store = MagicMock()
        mock_store.get_active_membership.return_value = {"org_id": "org-1", "user_id": "u-app", "role": "approver", "status": "active"}

        rep_ok = {"run_id": "run-rec", "decision": "RECOMMENDED"}
        sig_ok = signing_service.sign_canonical_manifest(rep_ok, context="resure-ot:report:v1")
        rep_rej = {"run_id": "run-rej", "decision": "REJECTED"}
        sig_rej = signing_service.sign_canonical_manifest(rep_rej, context="resure-ot:report:v1")

        with patch.object(api_auth, "verify_supabase_jwt", return_value={"sub": "u-app"}), patch(
            "services.api.supabase_store.get_supabase_store", return_value=mock_store
        ), patch("services.api.assurance_routes.get_supabase_store", return_value=mock_store):
            # 1. Fabricated / missing run -> 404
            mock_store.get_validation_run_and_report.return_value = (None, None)
            r_404 = await client.post(
                "/api/v1/runs/fake-run/decision",
                headers={"Authorization": "Bearer valid"},
                json={"human_decision": "approved_for_reviewed_recovery", "rationale": "forged"},
            )
            assert r_404.status_code == 404

            # 2. Persisted REJECTED run cannot be approved -> 409
            mock_store.get_validation_run_and_report.return_value = (
                {"id": "run-rej", "status": "complete", "decision": "REJECTED", "requested_by": "u-eng", "artifact_id": "a1"},
                {"report_json": rep_rej, "signature": sig_rej, "key_id": signing_service.key_id},
            )
            mock_store.get_artifact.return_value = {"id": "a1", "uploader_id": "u-eng"}
            r_409 = await client.post(
                "/api/v1/runs/run-rej/decision",
                headers={"Authorization": "Bearer valid"},
                json={"human_decision": "approved_for_reviewed_recovery", "rationale": "bypass"},
            )
            assert r_409.status_code == 409

            # 3. Persisted RECOMMENDED run with valid signature -> 200
            mock_store.get_validation_run_and_report.return_value = (
                {"id": "run-rec", "status": "complete", "decision": "RECOMMENDED", "requested_by": "u-eng", "artifact_id": "a1"},
                {"report_json": rep_ok, "signature": sig_ok, "key_id": signing_service.key_id},
            )
            mock_store.record_human_recovery_decision.return_value = {"id": "dec-1", "decision": "approved_for_reviewed_recovery"}
            r_200 = await client.post(
                "/api/v1/runs/run-rec/decision",
                headers={"Authorization": "Bearer valid"},
                json={"human_decision": "approved_for_reviewed_recovery", "rationale": "reviewed"},
            )
            assert r_200.status_code == 200
            assert r_200.json()["auto_restore_executed"] is False

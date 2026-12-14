"""Unified Sprint S3 Recovery Assurance Engine: integrity -> completeness -> compare -> OpenPLC+pandapower -> policy -> signed report."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from services.api.crypto import SigningService, canonical_json_bytes, constant_time_hex_equal, is_valid_sha256_hex, sha256_hex
from services.api.model_engine import SUPPORTED_SIMBENCH_CODE, get_model_metadata
from services.api.vault_inspector import compare_openplc_bundles, inspect_openplc_v4_bundle
from services.ot_bridge.cosim import run_closed_loop_cosim
from services.ot_bridge.modbus_client import OpenPLCModbusClient
from services.ot_bridge.openplc_client import OpenPLCRuntimeClient
from services.worker.policy_engine import POLICY_VERSION, evaluate_cosim_policies


def evaluate_recovery_candidate(
    *,
    artifact_id: str,
    asset_id: str,
    candidate_bytes: bytes,
    manifest: dict[str, Any],
    signature_b64: str,
    key_id: str,
    signing_service: SigningService,
    baseline_bytes: bytes | None = None,
    openplc_client: OpenPLCRuntimeClient | None = None,
    modbus_client: OpenPLCModbusClient | None = None,
    scenarios: list[str] | None = None,
    cosim_runner: Callable[..., dict[str, Any]] = run_closed_loop_cosim,
) -> dict[str, Any]:
    """
    Execute the gated recovery assurance pipeline and emit a canonical Ed25519-signed report.
    Mandatory prior gates (integrity, completeness) block downstream OpenPLC execution on failure.
    """
    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat()
    scenarios_to_run = scenarios or ["normal_profile", "peak_profile"]
    stages: list[dict[str, Any]] = []
    all_findings: list[dict[str, Any]] = []

    observed_sha256 = sha256_hex(candidate_bytes)
    expected_sha256 = str(manifest.get("sha256", ""))
    manifest_asset_id = str(manifest.get("asset_id", ""))

    # Stage 1: Cryptographic Integrity & Asset Binding
    sig_valid, sig_msg = signing_service.verify_canonical_manifest(
        manifest=manifest,
        signature_b64=signature_b64,
        key_id=key_id,
        context="resure-ot:artifact:v1",
    )
    sha_ok = is_valid_sha256_hex(expected_sha256) and constant_time_hex_equal(observed_sha256, expected_sha256)
    asset_ok = (manifest_asset_id == asset_id)

    integrity_passed = sig_valid and sha_ok and asset_ok
    if not sig_valid:
        all_findings.append({"check_id": "INT-SIG-01", "severity": "critical", "status": "failed", "message": sig_msg})
    if not sha_ok:
        all_findings.append(
            {
                "check_id": "INT-SHA-01",
                "severity": "critical",
                "status": "failed",
                "message": f"SHA-256 mismatch: observed {observed_sha256}, expected {expected_sha256}.",
            }
        )
    if not asset_ok:
        all_findings.append(
            {
                "check_id": "INT-ASSET-01",
                "severity": "critical",
                "status": "failed",
                "message": f"Manifest asset_id '{manifest_asset_id}' does not match target asset '{asset_id}'.",
            }
        )

    stages.append(
        {
            "stage": "integrity",
            "status": "passed" if integrity_passed else "failed",
            "observed_sha256": observed_sha256,
            "signature_valid": sig_valid,
            "asset_bound": asset_ok,
        }
    )

    # Stage 2: Bounded Non-Executing Completeness Inspection
    comp_res = inspect_openplc_v4_bundle(candidate_bytes)
    comp_status = comp_res["completeness_status"]
    comp_passed = comp_status == "COMPLETE"
    for f in comp_res.get("findings", []):
        all_findings.append({**f, "status": "failed" if f.get("severity") == "critical" else "warning"})
    stages.append(
        {
            "stage": "completeness",
            "status": "passed" if comp_passed else ("inconclusive" if comp_status == "UNSUPPORTED" else "failed"),
            "completeness_status": comp_status,
            "missing_files": comp_res.get("missing_files", []),
        }
    )

    # Gate: Do NOT execute OpenPLC if integrity or completeness failed
    if not integrity_passed or not comp_passed:
        final_decision = "INCONCLUSIVE" if (integrity_passed and comp_status == "UNSUPPORTED") else "REJECTED"
        prd_equiv = "INCONCLUSIVE" if final_decision == "INCONCLUSIVE" else "REJECT"
        stages.append({"stage": "baseline_compare", "status": "skipped"})
        stages.append({"stage": "openplc_execution_and_cosim", "status": "skipped"})
        stages.append({"stage": "policy_evaluation", "status": "skipped"})
        return _finalize_signed_report(
            run_id=run_id,
            asset_id=asset_id,
            artifact_id=artifact_id,
            observed_sha256=observed_sha256,
            decision=final_decision,
            prd_equivalent=prd_equiv,
            stages=stages,
            findings=all_findings,
            cosim_results=[],
            comparison=None,
            started_at=started_at,
            signing_service=signing_service,
        )

    # Stage 3: Baseline Comparison (if baseline provided)
    comparison = compare_openplc_bundles(baseline_bytes, candidate_bytes) if baseline_bytes else None
    stages.append(
        {
            "stage": "baseline_compare",
            "status": "passed" if comparison else "skipped",
            "io_changes_count": len(comparison["semantic_io_changes"]) if comparison else 0,
        }
    )

    # Stage 4: Isolated OpenPLC Execution + Modbus + pandapower Co-Simulation
    if openplc_client is None or modbus_client is None:
        stages.append(
            {
                "stage": "openplc_execution_and_cosim",
                "status": "inconclusive",
                "reason": "Isolated OpenPLC runtime or Modbus bridge is not available in this environment.",
            }
        )
        stages.append({"stage": "policy_evaluation", "status": "skipped"})
        all_findings.append(
            {
                "check_id": "EXEC-UNAVAILABLE",
                "severity": "critical",
                "status": "inconclusive",
                "message": "OpenPLC sandbox runtime is unavailable; cannot verify dynamic control behavior.",
                "remedy_text": "Execute assurance run on a host with an active isolated OpenPLC v4 sandbox.",
            }
        )
        return _finalize_signed_report(
            run_id=run_id,
            asset_id=asset_id,
            artifact_id=artifact_id,
            observed_sha256=observed_sha256,
            decision="INCONCLUSIVE",
            prd_equivalent="INCONCLUSIVE",
            stages=stages,
            findings=all_findings,
            cosim_results=[],
            comparison=comparison,
            started_at=started_at,
            signing_service=signing_service,
        )

    cosim_results: list[dict[str, Any]] = []
    try:
        try:
            openplc_client.stop_plc()
        except Exception:
            pass

        comp_out = openplc_client.upload_and_compile(candidate_bytes, poll_timeout_seconds=90.0)
        if comp_out.status != "SUCCESS":
            stages.append(
                {
                    "stage": "openplc_execution_and_cosim",
                    "status": "failed",
                    "compilation_status": comp_out.status,
                    "exit_code": comp_out.exit_code,
                }
            )
            stages.append({"stage": "policy_evaluation", "status": "skipped"})
            all_findings.append(
                {
                    "check_id": "EXEC-COMPILE-01",
                    "severity": "critical",
                    "status": "failed",
                    "message": f"OpenPLC compilation failed (exit_code={comp_out.exit_code}).",
                }
            )
            return _finalize_signed_report(
                run_id=run_id,
                asset_id=asset_id,
                artifact_id=artifact_id,
                observed_sha256=observed_sha256,
                decision="REJECTED",
                prd_equivalent="REJECT",
                stages=stages,
                findings=all_findings,
                cosim_results=[],
                comparison=comparison,
                started_at=started_at,
                signing_service=signing_service,
            )

        openplc_client.start_plc()
        for sc in scenarios_to_run:
            load_scale = 120.0 if sc == "peak_profile" else 100.0
            sgen_scale = 20.0 if sc == "reduced_generation" else 100.0
            cosim_res = cosim_runner(
                modbus_client,
                scenario=sc,
                steps=3,
                load_scale_pct=load_scale,
                sgen_scale_pct=sgen_scale,
            )
            cosim_results.append(cosim_res)

        stages.append(
            {
                "stage": "openplc_execution_and_cosim",
                "status": "passed" if all(r.get("cosim_status") == "COMPLETED" for r in cosim_results) else "inconclusive",
                "scenarios_run": scenarios_to_run,
            }
        )
    except Exception as exc:
        stages.append({"stage": "openplc_execution_and_cosim", "status": "inconclusive", "error": str(exc)})
        stages.append({"stage": "policy_evaluation", "status": "skipped"})
        all_findings.append(
            {
                "check_id": "EXEC-RUNTIME-ERR",
                "severity": "critical",
                "status": "inconclusive",
                "message": f"OpenPLC runtime execution error: {exc}",
            }
        )
        return _finalize_signed_report(
            run_id=run_id,
            asset_id=asset_id,
            artifact_id=artifact_id,
            observed_sha256=observed_sha256,
            decision="INCONCLUSIVE",
            prd_equivalent="INCONCLUSIVE",
            stages=stages,
            findings=all_findings,
            cosim_results=cosim_results,
            comparison=comparison,
            started_at=started_at,
            signing_service=signing_service,
        )
    finally:
        try:
            openplc_client.stop_plc()
        except Exception:
            pass

    # Stage 5: Independent Policy Evaluation
    pol_res = evaluate_cosim_policies(cosim_results)
    all_findings.extend(pol_res.findings)
    stages.append(
        {
            "stage": "policy_evaluation",
            "status": "passed" if pol_res.decision == "RECOMMENDED" else ("inconclusive" if pol_res.decision == "INCONCLUSIVE" else "failed"),
            "policy_version": pol_res.policy_version,
        }
    )

    return _finalize_signed_report(
        run_id=run_id,
        asset_id=asset_id,
        artifact_id=artifact_id,
        observed_sha256=observed_sha256,
        decision=pol_res.decision,
        prd_equivalent=pol_res.prd_equivalent,
        stages=stages,
        findings=all_findings,
        cosim_results=cosim_results,
        comparison=comparison,
        started_at=started_at,
        signing_service=signing_service,
    )


def _finalize_signed_report(
    *,
    run_id: str,
    asset_id: str,
    artifact_id: str,
    observed_sha256: str,
    decision: str,
    prd_equivalent: str,
    stages: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    cosim_results: list[dict[str, Any]],
    comparison: dict[str, Any] | None,
    started_at: str,
    signing_service: SigningService,
) -> dict[str, Any]:
    meta = get_model_metadata(SUPPORTED_SIMBENCH_CODE)
    report_payload = {
        "schema_version": "1.0",
        "run_id": run_id,
        "asset_id": asset_id,
        "artifact_id": artifact_id,
        "artifact_sha256": observed_sha256,
        "model_id": meta.model_id,
        "model_fingerprint": meta.model_fingerprint,
        "policy_version": POLICY_VERSION,
        "decision": decision,
        "prd_equivalent": prd_equivalent,
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "stages": stages,
        "findings": findings,
        "trace_hashes": [r.get("trace_hash") for r in cosim_results if r.get("trace_hash")],
        "deterministic_numerical_hashes": [
            r.get("deterministic_numerical_hash") for r in cosim_results if r.get("deterministic_numerical_hash")
        ],
        "limitations": [
            "Steady-state AC power flow only; does not certify grid protection or transient stability.",
            "Human approval is required before any equipment restoration.",
        ],
    }
    report_hash = sha256_hex(canonical_json_bytes(report_payload))
    signature_b64 = signing_service.sign_canonical_manifest(report_payload, context="resure-ot:report:v1")

    return {
        "run_id": run_id,
        "decision": decision,
        "prd_equivalent": prd_equivalent,
        "stages": stages,
        "findings": findings,
        "comparison": comparison,
        "cosim_results": cosim_results,
        "report_payload": report_payload,
        "report_hash": report_hash,
        "signature_b64": signature_b64,
        "key_id": signing_service.key_id,
    }

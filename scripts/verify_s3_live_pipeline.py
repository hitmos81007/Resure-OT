"""Live Sprint S3 Integration Verification against isolated OpenPLC v4 sandbox & SimBench/pandapower."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.verify_openplc_cosim import BUILD_DIR, _authenticate_lab_client, package_build_bundle
from services.api.crypto import SigningService, sha256_hex
from services.ot_bridge.modbus_client import OpenPLCModbusClient
from services.worker.assurance_engine import evaluate_recovery_candidate


def main() -> int:
    url = "https://127.0.0.1:8444"
    plc_client = _authenticate_lab_client(url)
    mb_client = OpenPLCModbusClient(host="127.0.0.1", port=503, mw_register_base=3)

    bundle = package_build_bundle(BUILD_DIR)
    digest = sha256_hex(bundle)
    signer = SigningService(key_id="s3-live-lab-key-1")
    manifest = {
        "schema_version": "1.0",
        "asset_id": "lab-asset-lv-rural1",
        "sha256": digest,
    }
    sig = signer.sign_canonical_manifest(manifest, context="resure-ot:artifact:v1")

    print(f"Compiled bundle bytes={len(bundle)}, sha256={digest}")

    # 1. Authentic backup passing all required checks -> RECOMMENDED
    r_ok = evaluate_recovery_candidate(
        artifact_id="art-live-1",
        asset_id="lab-asset-lv-rural1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id=signer.key_id,
        signing_service=signer,
        baseline_bytes=bundle,
        baseline_verified=True,
        allowlisted_sha256s={digest},
        openplc_client=plc_client,
        modbus_client=mb_client,
    )
    print("1. Authentic backup:", r_ok["decision"], "stages:", [(s["stage"], s["status"]) for s in r_ok["stages"]])
    sig_ok, _ = signer.verify_canonical_manifest(
        r_ok["report_payload"], r_ok["signature_b64"], signer.key_id, context="resure-ot:report:v1"
    )
    print("   Signed report verified:", sig_ok, "trace_hashes:", len(r_ok["report_payload"]["trace_hashes"]))

    # 2. Tampered backup -> REJECTED (OpenPLC skipped)
    tampered = bytearray(bundle)
    tampered[-1] ^= 0xFF
    r_tamp = evaluate_recovery_candidate(
        artifact_id="art-live-2",
        asset_id="lab-asset-lv-rural1",
        candidate_bytes=bytes(tampered),
        manifest=manifest,
        signature_b64=sig,
        key_id=signer.key_id,
        signing_service=signer,
        baseline_bytes=bundle,
        baseline_verified=True,
        allowlisted_sha256s={digest},
        openplc_client=plc_client,
        modbus_client=mb_client,
    )
    print("2. Tampered backup:", r_tamp["decision"], "stages:", [(s["stage"], s["status"]) for s in r_tamp["stages"]])

    # 3. Unallowlisted artifact -> REJECTED (OpenPLC skipped)
    r_unallow = evaluate_recovery_candidate(
        artifact_id="art-live-3",
        asset_id="lab-asset-lv-rural1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id=signer.key_id,
        signing_service=signer,
        baseline_bytes=bundle,
        baseline_verified=True,
        allowlisted_sha256s={"0" * 64},
        openplc_client=plc_client,
        modbus_client=mb_client,
    )
    print("3. Unallowlisted artifact:", r_unallow["decision"], "stages:", [(s["stage"], s["status"]) for s in r_unallow["stages"]])

    # 4. Unavailable OpenPLC runtime -> INCONCLUSIVE
    r_unavail = evaluate_recovery_candidate(
        artifact_id="art-live-4",
        asset_id="lab-asset-lv-rural1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id=signer.key_id,
        signing_service=signer,
        baseline_bytes=bundle,
        baseline_verified=True,
        allowlisted_sha256s={digest},
        openplc_client=None,
        modbus_client=None,
    )
    print("4. Unavailable runtime:", r_unavail["decision"], "stages:", [(s["stage"], s["status"]) for s in r_unavail["stages"]])

    ok = (
        r_ok["decision"] == "RECOMMENDED"
        and sig_ok
        and r_tamp["decision"] == "REJECTED"
        and r_unallow["decision"] == "REJECTED"
        and r_unavail["decision"] == "INCONCLUSIVE"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

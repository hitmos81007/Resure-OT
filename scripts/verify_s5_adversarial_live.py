"""Sprint S5 Live Adversarial Integration Verification against real OpenPLC v4, SimBench, pandapower, and Docker."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from scripts.verify_openplc_cosim import BUILD_DIR, _authenticate_lab_client, package_build_bundle
from services.api.crypto import SigningService, sha256_hex
from services.ot_bridge.cosim import run_closed_loop_cosim
from services.ot_bridge.modbus_client import OpenPLCModbusClient
from services.worker.assurance_engine import evaluate_recovery_candidate
from services.worker.policy_engine import REQUIRED_SCENARIOS, evaluate_cosim_policies


def main() -> int:
    bundle = package_build_bundle(BUILD_DIR)
    digest = sha256_hex(bundle)
    signer = SigningService(key_id="s5-adv-key-1")
    manifest = {"asset_id": "asset-lab-1", "sha256": digest, "version": "v1.0.0-s5"}
    sig = signer.sign_canonical_manifest(manifest, context="resure-ot:artifact:v1")

    # 1. Tampered backup -> REJECTED
    res_tampered = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-lab-1",
        candidate_bytes=bundle + b"\x00",
        manifest=manifest,
        signature_b64=sig,
        key_id="s5-adv-key-1",
        signing_service=signer,
        allowlisted_sha256s={digest},
    )
    assert res_tampered["decision"] == "REJECTED", res_tampered
    print("ADV 1. Tampered backup rejected:", res_tampered["decision"])

    # 2. Invalid signature -> REJECTED
    res_badsig = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-lab-1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64="AAAA",
        key_id="s5-adv-key-1",
        signing_service=signer,
        allowlisted_sha256s={digest},
    )
    assert res_badsig["decision"] == "REJECTED", res_badsig
    print("ADV 2. Invalid signature rejected:", res_badsig["decision"])

    # 3. Revoked signing key -> REJECTED
    rev_signer = SigningService(key_id="s5-rev-key")
    rev_sig = rev_signer.sign_canonical_manifest(manifest, context="resure-ot:artifact:v1")
    rev_signer.revoke_key("s5-rev-key")
    res_rev = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-lab-1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=rev_sig,
        key_id="s5-rev-key",
        signing_service=rev_signer,
        allowlisted_sha256s={digest},
    )
    assert res_rev["decision"] == "REJECTED", res_rev
    print("ADV 3. Revoked signing key rejected:", res_rev["decision"])

    # 4. Wrong asset binding -> REJECTED
    res_wrong_asset = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-OTHER",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id="s5-adv-key-1",
        signing_service=signer,
        allowlisted_sha256s={digest},
    )
    assert res_wrong_asset["decision"] == "REJECTED", res_wrong_asset
    print("ADV 4. Wrong asset binding rejected:", res_wrong_asset["decision"])

    # 5. Unallowlisted artifact (empty allowlist) -> REJECTED
    res_unallow = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-lab-1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id="s5-adv-key-1",
        signing_service=signer,
        allowlisted_sha256s=set(),
    )
    assert res_unallow["decision"] == "REJECTED", res_unallow
    print("ADV 5. Unallowlisted / empty allowlist rejected:", res_unallow["decision"])

    # 6. Unavailable runtime -> INCONCLUSIVE
    res_unavail = evaluate_recovery_candidate(
        artifact_id="art-1",
        asset_id="asset-lab-1",
        candidate_bytes=bundle,
        manifest=manifest,
        signature_b64=sig,
        key_id="s5-adv-key-1",
        signing_service=signer,
        allowlisted_sha256s={digest},
        openplc_client=None,
        modbus_client=None,
    )
    assert res_unavail["decision"] == "INCONCLUSIVE", res_unavail
    print("ADV 6. Unavailable OpenPLC runtime -> INCONCLUSIVE:", res_unavail["decision"])

    # 7. Genuine Live OpenPLC + pandapower Unsafe Dynamic Outcome (260% peak overload stress)
    plc = _authenticate_lab_client("https://127.0.0.1:8444")
    mb = OpenPLCModbusClient(host="127.0.0.1", port=503, mw_register_base=3)
    try:
        comp = plc.upload_and_compile(bundle)
        assert comp.status == "SUCCESS", comp
        plc.start_plc()

        stress_traces = []
        for sc in REQUIRED_SCENARIOS:
            if sc == "peak_profile":
                tr = run_closed_loop_cosim(mb, scenario=sc, steps=3, load_scale_pct=450.0, sgen_scale_pct=0.0)
            else:
                tr = run_closed_loop_cosim(mb, scenario=sc, steps=3)
            stress_traces.append(tr)

        pol = evaluate_cosim_policies(stress_traces)
        assert pol.decision == "REJECTED", f"Expected REJECTED on live 260% stress, got {pol.decision}: {pol.findings}"
        peak_tr = next(t for t in stress_traces if t.get("scenario") == "peak_profile")
        assert peak_tr.get("cosim_status") == "COMPLETED", peak_tr
        print(
            "ADV 7. Genuine Live OpenPLC unsafe dynamic outcome verified:",
            pol.decision,
            "| findings:",
            [f["check_id"] for f in pol.findings],
            "| peak final after:",
            peak_tr["trace"][-1]["after"],
            "| plc action:",
            peak_tr["trace"][-1]["plc_outputs_logical"],
        )
    finally:
        try:
            plc.stop_plc()
        except Exception:
            pass

    # 8. Docker sandbox network isolation check (sandbox must NOT reach 1.1.1.1 or resure-openplc-operational)
    net_chk = subprocess.run(
        [
            "docker",
            "exec",
            "resure-openplc-sandbox",
            "python3",
            "-c",
            "import socket; s=socket.socket(); s.settimeout(2); "
            "print('ext_blocked' if s.connect_ex(('1.1.1.1', 443)) != 0 else 'ext_open')",
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert net_chk.returncode == 0 and "ext_blocked" in net_chk.stdout, f"Sandbox isolation check failed: {net_chk.stdout} {net_chk.stderr}"
    op_ip = subprocess.check_output(
        ["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", "resure-openplc-operational"],
        text=True,
        timeout=10,
    ).strip()
    assert op_ip, "Could not resolve operational container IP"
    op_chk = subprocess.run(
        [
            "docker",
            "exec",
            "resure-openplc-sandbox",
            "python3",
            "-c",
            f"import socket; s=socket.socket(); s.settimeout(2); "
            f"print('op_blocked' if s.connect_ex(({op_ip!r}, 8443)) != 0 else 'op_open')",
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert op_chk.returncode == 0 and "op_blocked" in op_chk.stdout, f"Operational isolation check failed: {op_chk.stdout} {op_chk.stderr}"
    print(f"ADV 8. Docker sandbox direct-IP isolation verified: 1.1.1.1:443 blocked & {op_ip}:8443 blocked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

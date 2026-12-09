"""End-to-end Sprint S1 live verification script for OpenPLC v4 + PyModbus + pandapower."""

from __future__ import annotations

import io
import json
import os
import secrets
import sys
import zipfile
from pathlib import Path

import httpx

from services.api.crypto import sha256_hex
from services.ot_bridge.cosim import run_closed_loop_cosim
from services.ot_bridge.modbus_client import OpenPLCModbusClient
from services.ot_bridge.openplc_client import OpenPLCBridgeError, OpenPLCRuntimeClient

BUILD_DIR = Path("lab/plc_projects/feeder_load_mgmt/feeder_load_mgmt/build/OpenPLC Runtime v4")
MODBUS_CONF = Path("lab/plc_projects/feeder_load_mgmt/feeder_load_mgmt/conf/modbus_slave.json")


def package_build_bundle(build_dir: Path) -> bytes:
    """Create a deterministic ZIP from the openplc-cli compiled Runtime v4 build directory."""
    if not build_dir.exists():
        raise FileNotFoundError(f"Compiled OpenPLC v4 build directory not found: {build_dir}")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(build_dir.rglob("*")):
            if file_path.is_file():
                arc = file_path.relative_to(build_dir).as_posix()
                zi = zipfile.ZipInfo(arc, date_time=(2026, 12, 9, 0, 0, 0))
                zf.writestr(zi, file_path.read_bytes())
        if MODBUS_CONF.exists():
            zi = zipfile.ZipInfo("src/conf/modbus_slave.json", date_time=(2026, 12, 9, 0, 0, 0))
            zf.writestr(zi, MODBUS_CONF.read_bytes())
    return buf.getvalue()


def _authenticate_lab_client(url: str) -> OpenPLCRuntimeClient:
    client = OpenPLCRuntimeClient(base_url=url, verify_ssl=False)
    user = os.environ.get("OPENPLC_USER", "").strip()
    pw = os.environ.get("OPENPLC_PASSWORD", "").strip()

    if user and pw:
        client.login(user, pw)
        return client

    # Otherwise use a local-only disposable credentials file in lab/runtime_data/
    cred_dir = Path("lab/runtime_data")
    cred_dir.mkdir(parents=True, exist_ok=True)
    cred_file = cred_dir / ".lab_smoke_creds.json"
    if cred_file.exists():
        data = json.loads(cred_file.read_text(encoding="utf-8"))
        user, pw = data["username"], data["password"]
        try:
            client.login(user, pw)
            return client
        except OpenPLCBridgeError:
            pass

    user = "resure_lab"
    pw = secrets.token_urlsafe(16)
    with httpx.Client(verify=False, timeout=10.0) as raw:
        r = raw.post(f"{url}/api/create-user", json={"username": user, "password": pw, "role": "admin"})
        if r.status_code not in (200, 201):
            raise RuntimeError(f"Unable to provision local lab user (HTTP {r.status_code}); set OPENPLC_USER/OPENPLC_PASSWORD.")
    cred_file.write_text(json.dumps({"username": user, "password": pw}), encoding="utf-8")
    client.login(user, pw)
    return client


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "https://127.0.0.1:8444"
    modbus_port = int(sys.argv[2]) if len(sys.argv) > 2 else 503

    client = _authenticate_lab_client(url)
    print("Version:", client.get_version())
    print("Capabilities:", client.get_capabilities())
    print("Ping:", client.ping())

    bundle_bytes = package_build_bundle(BUILD_DIR)
    print("Bundle bytes:", len(bundle_bytes), "SHA-256:", sha256_hex(bundle_bytes))

    # Ensure PLC is stopped before uploading
    try:
        client.stop_plc()
    except Exception:
        pass

    comp = client.upload_and_compile(bundle_bytes, poll_timeout_seconds=90.0)
    print("Compilation:", comp)
    if comp.status != "SUCCESS":
        return 1

    try:
        print("Start PLC:", client.start_plc())
        print("Status after start:", client.get_status())

        # %QW0..%QW2 occupy holding registers 0..2, so %MW0..%MW3 start at 3
        mb = OpenPLCModbusClient(host="127.0.0.1", port=modbus_port, mw_register_base=3)

        print("\n--- Scenario 1: Normal Profile ---")
        res_normal = run_closed_loop_cosim(mb, scenario="normal_profile", steps=2, load_scale_pct=100.0, sgen_scale_pct=100.0)
        print(json.dumps(res_normal, indent=2))

        print("\n--- Scenario 2: Controlled Stress (Peak Profile 450% Load, 0% PV -> Triggers PLC Load Shed) ---")
        res_stress = run_closed_loop_cosim(mb, scenario="peak_profile", steps=3, load_scale_pct=450.0, sgen_scale_pct=0.0)
        print(json.dumps(res_stress, indent=2))

        print("\n--- Scenario 3: Repeatability Check (Stress Run #2) ---")
        res_repeat = run_closed_loop_cosim(mb, scenario="peak_profile", steps=3, load_scale_pct=450.0, sgen_scale_pct=0.0)
        print("Deterministic numerical hash #1:", res_stress.get("deterministic_numerical_hash"))
        print("Deterministic numerical hash #2:", res_repeat.get("deterministic_numerical_hash"))
        print("Hashes match:", res_stress.get("deterministic_numerical_hash") == res_repeat.get("deterministic_numerical_hash"))

        return 0 if (
            res_normal.get("cosim_status") == "COMPLETED"
            and res_stress.get("cosim_status") == "COMPLETED"
            and res_stress.get("deterministic_numerical_hash") == res_repeat.get("deterministic_numerical_hash")
        ) else 2
    finally:
        try:
            print("Stop PLC (finally):", client.stop_plc())
        except Exception as exc:
            print("Stop PLC warning:", exc)


if __name__ == "__main__":
    raise SystemExit(main())

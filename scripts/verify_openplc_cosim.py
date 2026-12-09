"""End-to-end Sprint S1 local verification script for OpenPLC v4 + PyModbus + pandapower."""

from __future__ import annotations

import io
import json
import secrets
import sys
import zipfile
from pathlib import Path

from services.ot_bridge.cosim import run_closed_loop_cosim
from services.ot_bridge.modbus_client import OpenPLCModbusClient
from services.ot_bridge.openplc_client import OpenPLCRuntimeClient

BUILD_DIR = Path("lab/plc_projects/feeder_load_mgmt/feeder_load_mgmt/build/OpenPLC Runtime v4")


def package_build_bundle(build_dir: Path) -> bytes:
    """Create a ZIP from the openplc-cli compiled Runtime v4 build directory."""
    if not build_dir.exists():
        raise FileNotFoundError(f"Compiled OpenPLC v4 build directory not found: {build_dir}")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(build_dir.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=file_path.relative_to(build_dir).as_posix())
    return buf.getvalue()


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "https://127.0.0.1:8444"
    modbus_port = int(sys.argv[2]) if len(sys.argv) > 2 else 503

    client = OpenPLCRuntimeClient(base_url=url, verify_ssl=False)
    print("Version:", client.get_version())
    print("Capabilities:", client.get_capabilities())

    # Note: expects an existing user or creates a disposable local user
    pw = secrets.token_urlsafe(16)
    import httpx
    with httpx.Client(verify=False, timeout=10.0) as raw:
        raw.post(f"{url}/api/create-user", json={"username": "cosim_lab", "password": pw, "role": "admin"})
    client.login("cosim_lab", pw)
    print("Ping:", client.ping())

    bundle_bytes = package_build_bundle(BUILD_DIR)
    comp = client.upload_and_compile(bundle_bytes)
    print("Compilation:", comp)
    if comp.status != "SUCCESS":
        return 1

    print("Start PLC:", client.start_plc())
    mb = OpenPLCModbusClient(host="127.0.0.1", port=modbus_port)
    res = run_closed_loop_cosim(mb, scenario="peak_profile", steps=3)
    print("Co-sim result:", json.dumps(res, indent=2))
    print("Stop PLC:", client.stop_plc())
    return 0 if res.get("decision") == "PASS_DEFINED_CHECKS" else 2


if __name__ == "__main__":
    raise SystemExit(main())

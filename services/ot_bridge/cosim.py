"""Closed-loop SimBench + pandapower <-> OpenPLC Modbus TCP co-simulation orchestrator."""

from __future__ import annotations

import time
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

import pandapower as pp

from services.api.crypto import canonical_json_bytes, sha256_hex
from services.api.model_engine import (
    SCENARIO_DEFINITIONS,
    SUPPORTED_SIMBENCH_CODE,
    _apply_profile_step,
    _load_base_simbench_net,
)
from services.ot_bridge.modbus_client import (
    FeederMeasurements,
    ModbusBridgeError,
    OpenPLCModbusClient,
    SupervisoryOutputs,
)


def run_closed_loop_cosim(
    modbus_client: OpenPLCModbusClient,
    scenario: str = "peak_profile",
    steps: int = 3,
    load_scale_pct: float = 120.0,
    sgen_scale_pct: float = 50.0,
    scan_wait_seconds: float = 0.2,
) -> dict[str, Any]:
    """
    Execute bounded discrete closed-loop co-simulation between SimBench/pandapower and a live OpenPLC runtime.
    Never fabricates PLC outputs; returns INCONCLUSIVE if Modbus communication or power flow fails.
    """
    if scenario not in SCENARIO_DEFINITIONS:
        raise ValueError(f"Unsupported scenario '{scenario}'.")
    if not (1 <= steps <= 10):
        raise ValueError("steps must be between 1 and 10.")

    net = deepcopy(_load_base_simbench_net(SUPPORTED_SIMBENCH_CODE))
    prof_cov = _apply_profile_step(net, SCENARIO_DEFINITIONS[scenario]["profile_step"])
    if len(net.load) > 0:
        net.load["p_mw"] = net.load["p_mw"] * (load_scale_pct / 100.0)
        net.load["q_mvar"] = net.load["q_mvar"] * (load_scale_pct / 100.0)
    if len(net.sgen) > 0:
        net.sgen["p_mw"] = net.sgen["p_mw"] * (sgen_scale_pct / 100.0)

    trace: list[dict[str, Any]] = []
    try:
        modbus_client.connect()
        for step_num in range(1, steps + 1):
            pp.runpp(net)
            if not bool(net.converged):
                return {
                    "decision": "INCONCLUSIVE",
                    "error": f"pandapower did not converge at step {step_num}.",
                    "trace": trace,
                }

            vm_min_before = round(float(net.res_bus["vm_pu"].min()), 5)
            loading_max_before = round(float(net.res_line["loading_percent"].max()), 4)
            ext_p_kw_before = int(round(float(net.res_ext_grid["p_mw"].sum()) * 1000.0))

            meas = FeederMeasurements(
                feeder_min_voltage_milli_pu=int(round(vm_min_before * 1000.0)),
                max_line_loading_pct_x10=int(round(loading_max_before * 10.0)),
                external_grid_power_kw=ext_p_kw_before,
            )
            modbus_client.write_measurements(meas)
            time.sleep(scan_wait_seconds)
            outputs: SupervisoryOutputs = modbus_client.read_outputs()

            # Apply only permitted supervisory output changes to virtual network
            if outputs.load_shed_stage2 and len(net.load) > 0:
                net.load["p_mw"] = net.load["p_mw"] * 0.50
                net.load["q_mvar"] = net.load["q_mvar"] * 0.50
            elif outputs.load_shed_stage1 and len(net.load) > 0:
                net.load["p_mw"] = net.load["p_mw"] * 0.75
                net.load["q_mvar"] = net.load["q_mvar"] * 0.75

            if outputs.pv_curtail and len(net.sgen) > 0:
                net.sgen["p_mw"] = net.sgen["p_mw"] * 0.50

            pp.runpp(net)
            if not bool(net.converged):
                return {
                    "decision": "INCONCLUSIVE",
                    "error": f"pandapower did not converge after PLC action at step {step_num}.",
                    "trace": trace,
                }

            trace.append(
                {
                    "step": step_num,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "before": {
                        "vm_pu_min": vm_min_before,
                        "line_loading_max_pct": loading_max_before,
                        "ext_grid_p_kw": ext_p_kw_before,
                    },
                    "plc_inputs": {
                        "FeederMinVoltageMilliPU": meas.feeder_min_voltage_milli_pu,
                        "MaxLineLoadingPctX10": meas.max_line_loading_pct_x10,
                        "ExternalGridPowerKW": meas.external_grid_power_kw,
                    },
                    "plc_outputs": {
                        "LoadShedStage1Cmd": outputs.load_shed_stage1,
                        "LoadShedStage2Cmd": outputs.load_shed_stage2,
                        "PvCurtailCmd": outputs.pv_curtail,
                        "SupervisoryActionCode": outputs.supervisory_action_code,
                        "HeartbeatCounter": outputs.heartbeat_counter,
                    },
                    "after": {
                        "vm_pu_min": round(float(net.res_bus["vm_pu"].min()), 5),
                        "line_loading_max_pct": round(float(net.res_line["loading_percent"].max()), 4),
                        "total_load_p_mw": round(float(net.load["p_mw"].sum()), 6),
                        "total_sgen_p_mw": round(float(net.sgen["p_mw"].sum()), 6) if len(net.sgen) > 0 else 0.0,
                    },
                }
            )
    except (ModbusBridgeError, Exception) as exc:
        return {
            "decision": "INCONCLUSIVE",
            "error": str(exc),
            "trace": trace,
        }
    finally:
        modbus_client.close()

    payload = {
        "decision": "PASS_DEFINED_CHECKS",
        "model_id": SUPPORTED_SIMBENCH_CODE,
        "scenario": scenario,
        "profile_coverage": prof_cov,
        "steps": steps,
        "trace": trace,
    }
    payload["trace_hash"] = sha256_hex(canonical_json_bytes(payload))
    return payload

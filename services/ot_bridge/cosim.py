"""Closed-loop SimBench + pandapower <-> OpenPLC Modbus TCP co-simulation orchestrator."""

from __future__ import annotations

import math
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
    get_model_metadata,
)
from services.ot_bridge.modbus_client import (
    FeederMeasurements,
    ModbusBridgeError,
    OpenPLCModbusClient,
    SupervisoryOutputs,
)


def _poll_until_acknowledged(
    modbus_client: OpenPLCModbusClient,
    expected_seq: int,
    prev_heartbeat: int | None,
    sync_timeout_seconds: float,
    poll_interval_seconds: float,
) -> SupervisoryOutputs:
    """Wait for PLC to acknowledge expected_seq AND advance its heartbeat counter."""
    deadline = time.monotonic() + sync_timeout_seconds
    last_out: SupervisoryOutputs | None = None
    while time.monotonic() < deadline:
        out = modbus_client.read_outputs()
        last_out = out
        heartbeat_fresh = prev_heartbeat is None or out.heartbeat_counter != prev_heartbeat
        if out.ack_seq == expected_seq and heartbeat_fresh and out.heartbeat_counter > 0:
            return out
        time.sleep(poll_interval_seconds)

    raise ModbusBridgeError(
        f"PLC scan synchronization timed out after {sync_timeout_seconds}s "
        f"(expected ack_seq={expected_seq}, last_out={last_out})."
    )


def run_closed_loop_cosim(
    modbus_client: OpenPLCModbusClient,
    scenario: str = "peak_profile",
    steps: int = 3,
    load_scale_pct: float = 120.0,
    sgen_scale_pct: float = 50.0,
    sync_timeout_seconds: float = 2.0,
    poll_interval_seconds: float = 0.05,
) -> dict[str, Any]:
    """
    Execute bounded discrete closed-loop co-simulation between SimBench/pandapower and a live OpenPLC runtime.
    - Uses target shed/curtailment levels relative to initial scenario baseline (never cumulative).
    - Requires fresh PLC heartbeat + input sequence acknowledgement.
    - Distinguishes co-simulation completion ('COMPLETED') from operational safety validation.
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

    # Preserve baseline load & sgen arrays so repeated actuator commands are idempotent, not cumulative
    base_load_p = net.load["p_mw"].copy() if len(net.load) > 0 else None
    base_load_q = net.load["q_mvar"].copy() if len(net.load) > 0 else None
    base_sgen_p = net.sgen["p_mw"].copy() if len(net.sgen) > 0 else None

    model_meta = get_model_metadata(SUPPORTED_SIMBENCH_CODE)
    trace: list[dict[str, Any]] = []
    deterministic_steps: list[dict[str, Any]] = []

    try:
        modbus_client.connect()
        initial_out = modbus_client.read_outputs()
        prev_heartbeat: int | None = initial_out.heartbeat_counter

        for step_num in range(1, steps + 1):
            pp.runpp(net)
            if not bool(net.converged):
                return {
                    "cosim_status": "INCONCLUSIVE",
                    "operational_safety_certified": False,
                    "error": f"pandapower did not converge at step {step_num}.",
                    "trace": trace,
                }

            vm_min_before = round(float(net.res_bus["vm_pu"].min()), 5)
            loading_max_before = round(float(net.res_line["loading_percent"].max()), 4)
            ext_p_mw_before = float(net.res_ext_grid["p_mw"].sum())
            if not (math.isfinite(vm_min_before) and math.isfinite(loading_max_before) and math.isfinite(ext_p_mw_before)):
                return {
                    "cosim_status": "INCONCLUSIVE",
                    "operational_safety_certified": False,
                    "error": f"Non-finite electrical measurements at step {step_num}.",
                    "trace": trace,
                }

            ext_p_kw_before = int(round(ext_p_mw_before * 1000.0))
            meas = FeederMeasurements(
                feeder_min_voltage_milli_pu=int(round(vm_min_before * 1000.0)),
                max_line_loading_pct_x10=int(round(loading_max_before * 10.0)),
                external_grid_power_kw=ext_p_kw_before,
                input_seq=step_num,
            )
            modbus_client.write_measurements(meas)
            outputs = _poll_until_acknowledged(
                modbus_client=modbus_client,
                expected_seq=step_num,
                prev_heartbeat=prev_heartbeat,
                sync_timeout_seconds=sync_timeout_seconds,
                poll_interval_seconds=poll_interval_seconds,
            )
            prev_heartbeat = outputs.heartbeat_counter

            # Apply idempotent target supervisory levels relative to scenario baseline
            load_factor = 0.50 if outputs.load_shed_stage2 else (0.75 if outputs.load_shed_stage1 else 1.00)
            sgen_factor = 0.50 if outputs.pv_curtail else 1.00

            if base_load_p is not None and base_load_q is not None:
                net.load["p_mw"] = base_load_p * load_factor
                net.load["q_mvar"] = base_load_q * load_factor
            if base_sgen_p is not None:
                net.sgen["p_mw"] = base_sgen_p * sgen_factor

            pp.runpp(net)
            if not bool(net.converged):
                return {
                    "cosim_status": "INCONCLUSIVE",
                    "operational_safety_certified": False,
                    "error": f"pandapower did not converge after PLC action at step {step_num}.",
                    "trace": trace,
                }

            step_data = {
                "step": step_num,
                "before": {
                    "vm_pu_min": vm_min_before,
                    "line_loading_max_pct": loading_max_before,
                    "ext_grid_p_kw": ext_p_kw_before,
                },
                "plc_inputs": {
                    "FeederMinVoltageMilliPU": meas.feeder_min_voltage_milli_pu,
                    "MaxLineLoadingPctX10": meas.max_line_loading_pct_x10,
                    "ExternalGridPowerKW": meas.external_grid_power_kw,
                    "InputSeq": meas.input_seq,
                },
                "plc_outputs_logical": {
                    "LoadShedStage1Cmd": outputs.load_shed_stage1,
                    "LoadShedStage2Cmd": outputs.load_shed_stage2,
                    "PvCurtailCmd": outputs.pv_curtail,
                    "SupervisoryActionCode": outputs.supervisory_action_code,
                    "AckSeq": outputs.ack_seq,
                },
                "applied_factors": {
                    "load_factor": load_factor,
                    "sgen_factor": sgen_factor,
                },
                "after": {
                    "vm_pu_min": round(float(net.res_bus["vm_pu"].min()), 5),
                    "vm_pu_max": round(float(net.res_bus["vm_pu"].max()), 5),
                    "line_loading_max_pct": round(float(net.res_line["loading_percent"].max()), 4),
                    "total_load_p_mw": round(float(net.load["p_mw"].sum()), 6),
                    "total_sgen_p_mw": round(float(net.sgen["p_mw"].sum()), 6) if len(net.sgen) > 0 else 0.0,
                },
            }
            deterministic_steps.append(step_data)
            trace.append(
                {
                    **step_data,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "heartbeat_counter": outputs.heartbeat_counter,
                }
            )
    except (ModbusBridgeError, Exception) as exc:
        return {
            "cosim_status": "INCONCLUSIVE",
            "operational_safety_certified": False,
            "error": str(exc),
            "trace": trace,
        }
    finally:
        modbus_client.close()

    deterministic_hash = sha256_hex(
        canonical_json_bytes(
            {
                "model_id": SUPPORTED_SIMBENCH_CODE,
                "model_fingerprint": model_meta.model_fingerprint,
                "scenario": scenario,
                "load_scale_pct": load_scale_pct,
                "sgen_scale_pct": sgen_scale_pct,
                "steps": deterministic_steps,
            }
        )
    )
    trace_hash = sha256_hex(canonical_json_bytes({"trace": trace}))
    return {
        "cosim_status": "COMPLETED",
        "operational_safety_certified": False,
        "note": "Co-simulation execution completed; operational policy/safety evaluation is separate (Sprint S3).",
        "model_id": SUPPORTED_SIMBENCH_CODE,
        "model_fingerprint": model_meta.model_fingerprint,
        "scenario": scenario,
        "load_scale_pct": load_scale_pct,
        "sgen_scale_pct": sgen_scale_pct,
        "profile_coverage": prof_cov,
        "steps": steps,
        "deterministic_numerical_hash": deterministic_hash,
        "trace_hash": trace_hash,
        "trace": trace,
    }

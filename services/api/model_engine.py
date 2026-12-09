"""SimBench + pandapower steady-state power-flow calculation engine."""

from __future__ import annotations

import hashlib
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import pandas as pd
import pandapower as pp
import simbench as sb

from services.api.crypto import canonical_json_bytes, sha256_hex

SUPPORTED_SIMBENCH_CODE = "1-LV-rural1--0-sw"

SCENARIO_DEFINITIONS = {
    "baseline": {
        "id": "baseline",
        "label": "SimBench Base Snapshot",
        "description": "Default static snapshot from SimBench 1-LV-rural1--0-sw.",
        "profile_step": None,
    },
    "normal_profile": {
        "id": "normal_profile",
        "label": "Normal Benchmark Profile Step",
        "description": "Applies SimBench load & renewable profile factors at representative step index 48.",
        "profile_step": 48,
    },
    "peak_profile": {
        "id": "peak_profile",
        "label": "Peak Demand Benchmark Profile Step",
        "description": "Applies the network-weighted maximum aggregate active load step from SimBench 1-LV-rural1--0-sw.",
        "profile_step": "weighted_max_load",
    },
}


@dataclass(frozen=True)
class ModelSummary:
    model_id: str
    dataset_name: str
    simbench_version: str
    pandapower_version: str
    buses: int
    lines: int
    loads: int
    sgens: int
    ext_grids: int
    switches: int
    profile_keys: list[str]
    model_fingerprint: str


def _compute_network_fingerprint(net: Any, model_id: str) -> str:
    """Compute a deterministic SHA-256 fingerprint of model topology, parameters, and profile tables."""
    h = hashlib.sha256()
    header = canonical_json_bytes(
        {
            "model_id": model_id,
            "simbench_version": sb.__version__,
            "pandapower_version": pp.__version__,
            "buses": int(len(net.bus)),
            "lines": int(len(net.line)),
            "loads": int(len(net.load)),
            "sgens": int(len(net.sgen)),
        }
    )
    h.update(header)
    for table_name in ("bus", "line", "load", "sgen", "trafo", "ext_grid"):
        df = getattr(net, table_name, None)
        if df is not None and len(df) > 0:
            h.update(table_name.encode("ascii"))
            h.update(df.sort_index().to_json(orient="split").encode("utf-8"))
    if hasattr(net, "profiles"):
        for prof_key in sorted(net.profiles.keys()):
            prof_df = net.profiles[prof_key]
            h.update(prof_key.encode("ascii"))
            h.update(f"{prof_df.shape}".encode("ascii"))
            h.update(pd.util.hash_pandas_object(prof_df, index=True).to_numpy().tobytes())
    return h.hexdigest()


def compute_weighted_peak_step(net: Any) -> int:
    """Compute the time-step index that maximizes network-weighted active load (MW)."""
    load_df = net.profiles["load"]
    weighted_total = pd.Series(0.0, index=load_df.index, dtype="float64")
    matched = 0
    for _, load_row in net.load.iterrows():
        prof_name = str(load_row.get("profile", ""))
        p_col = f"{prof_name}_pload"
        if p_col in load_df.columns:
            weighted_total = weighted_total + float(load_row["p_mw"]) * load_df[p_col].astype("float64")
            matched += 1
    if matched == 0:
        raise ValueError("No load profiles in net.profiles['load'] matched net.load entries.")
    return int(weighted_total.idxmax())


def _apply_profile_step(net: Any, step_spec: int | str | None) -> tuple[int | None, int, int]:
    if step_spec is None:
        return None, 0, 0
    if not hasattr(net, "profiles") or "load" not in net.profiles:
        raise ValueError("SimBench network does not contain 'load' profiles.")

    load_df = net.profiles["load"]
    if step_spec == "weighted_max_load":
        step_idx = compute_weighted_peak_step(net)
    elif isinstance(step_spec, int):
        step_idx = min(max(step_spec, 0), len(load_df) - 1)
    else:
        raise ValueError(f"Unsupported profile step specification: {step_spec}")

    row = load_df.iloc[step_idx]
    applied_loads = 0
    for idx, load_row in net.load.iterrows():
        prof_name = str(load_row.get("profile", ""))
        p_col = f"{prof_name}_pload"
        q_col = f"{prof_name}_qload"
        if p_col in load_df.columns:
            net.load.at[idx, "p_mw"] = float(load_row["p_mw"]) * float(row[p_col])
            applied_loads += 1
        if q_col in load_df.columns:
            net.load.at[idx, "q_mvar"] = float(load_row["q_mvar"]) * float(row[q_col])

    if len(net.load) > 0 and applied_loads == 0:
        raise ValueError("Expected load profiles were not applied to any network loads.")

    applied_sgens = 0
    if "renewables" in net.profiles and len(net.sgen) > 0:
        ren_df = net.profiles["renewables"]
        if step_idx < len(ren_df):
            ren_row = ren_df.iloc[step_idx]
            for idx, sgen_row in net.sgen.iterrows():
                prof_name = str(sgen_row.get("profile", ""))
                if prof_name in ren_df.columns:
                    net.sgen.at[idx, "p_mw"] = float(sgen_row["p_mw"]) * float(ren_row[prof_name])
                    applied_sgens += 1

    return step_idx, applied_loads, applied_sgens


@lru_cache(maxsize=2)
def _load_base_simbench_net(model_id: str) -> Any:
    return sb.get_simbench_net(model_id)


@lru_cache(maxsize=4)
def get_model_metadata(model_id: str = SUPPORTED_SIMBENCH_CODE) -> ModelSummary:
    if model_id != SUPPORTED_SIMBENCH_CODE:
        raise ValueError(f"Unsupported model_id '{model_id}'. Supported: '{SUPPORTED_SIMBENCH_CODE}'.")

    net = _load_base_simbench_net(model_id)
    profile_keys = sorted(list(net.profiles.keys())) if hasattr(net, "profiles") else []
    return ModelSummary(
        model_id=model_id,
        dataset_name="SimBench",
        simbench_version=sb.__version__,
        pandapower_version=pp.__version__,
        buses=int(len(net.bus)),
        lines=int(len(net.line)),
        loads=int(len(net.load)),
        sgens=int(len(net.sgen)),
        ext_grids=int(len(net.ext_grid)),
        switches=int(len(net.switch)),
        profile_keys=profile_keys,
        model_fingerprint=_compute_network_fingerprint(net, model_id),
    )


def solve_benchmark_model(
    model_id: str = SUPPORTED_SIMBENCH_CODE,
    scenario: str = "baseline",
    load_scale_pct: float = 100.0,
    sgen_scale_pct: float = 100.0,
) -> dict[str, Any]:
    if model_id != SUPPORTED_SIMBENCH_CODE:
        raise ValueError(f"Unsupported model_id '{model_id}'. Supported: '{SUPPORTED_SIMBENCH_CODE}'.")
    if scenario not in SCENARIO_DEFINITIONS:
        raise ValueError(f"Unsupported scenario '{scenario}'.")
    if not (50.0 <= load_scale_pct <= 150.0):
        raise ValueError("load_scale_pct must be between 50 and 150.")
    if not (0.0 <= sgen_scale_pct <= 150.0):
        raise ValueError("sgen_scale_pct must be between 0 and 150.")

    net = deepcopy(_load_base_simbench_net(model_id))
    step_spec = SCENARIO_DEFINITIONS[scenario]["profile_step"]
    applied_step, applied_loads, applied_sgens = _apply_profile_step(net, step_spec)

    if len(net.load) > 0:
        net.load["p_mw"] = net.load["p_mw"] * (load_scale_pct / 100.0)
        net.load["q_mvar"] = net.load["q_mvar"] * (load_scale_pct / 100.0)
    if len(net.sgen) > 0:
        net.sgen["p_mw"] = net.sgen["p_mw"] * (sgen_scale_pct / 100.0)

    try:
        pp.runpp(net)
        converged = bool(net.converged)
    except Exception as exc:
        return {
            "model_id": model_id,
            "scenario": scenario,
            "applied_profile_step": applied_step,
            "applied_load_profiles_count": applied_loads,
            "applied_sgen_profiles_count": applied_sgens,
            "load_scale_pct": load_scale_pct,
            "sgen_scale_pct": sgen_scale_pct,
            "simbench_version": sb.__version__,
            "pandapower_version": pp.__version__,
            "converged": False,
            "decision": "INCONCLUSIVE",
            "error": f"Power flow solver did not converge: {exc}",
            "summary": None,
            "buses": [],
            "lines": [],
            "limitations": [
                "Steady-state AC power flow failed to converge; marked INCONCLUSIVE per ReSure-OT decision semantics."
            ],
            "result_hash": sha256_hex(
                canonical_json_bytes({"model_id": model_id, "scenario": scenario, "converged": False})
            ),
        }

    buses_res = [
        {
            "bus_id": int(idx),
            "name": str(net.bus.at[idx, "name"]),
            "vn_kv": round(float(net.bus.at[idx, "vn_kv"]), 4),
            "vm_pu": round(float(net.res_bus.at[idx, "vm_pu"]), 5),
            "va_degree": round(float(net.res_bus.at[idx, "va_degree"]), 4),
        }
        for idx in net.bus.index
    ]

    lines_res = [
        {
            "line_id": int(idx),
            "name": str(net.line.at[idx, "name"]),
            "from_bus": int(net.line.at[idx, "from_bus"]),
            "to_bus": int(net.line.at[idx, "to_bus"]),
            "loading_percent": round(float(net.res_line.at[idx, "loading_percent"]), 4),
            "p_from_mw": round(float(net.res_line.at[idx, "p_from_mw"]), 6),
        }
        for idx in net.line.index
    ]

    summary = {
        "vm_pu_min": round(float(net.res_bus["vm_pu"].min()), 5),
        "vm_pu_max": round(float(net.res_bus["vm_pu"].max()), 5),
        "line_loading_max_pct": round(float(net.res_line["loading_percent"].max()), 4),
        "total_load_p_mw": round(float(net.load["p_mw"].sum()), 6),
        "total_sgen_p_mw": round(float(net.sgen["p_mw"].sum()), 6) if len(net.sgen) > 0 else 0.0,
        "ext_grid_p_mw": round(float(net.res_ext_grid["p_mw"].sum()), 6),
        "ext_grid_q_mvar": round(float(net.res_ext_grid["q_mvar"].sum()), 6),
    }

    result_payload: dict[str, Any] = {
        "model_id": model_id,
        "scenario": scenario,
        "applied_profile_step": applied_step,
        "applied_load_profiles_count": applied_loads,
        "applied_sgen_profiles_count": applied_sgens,
        "load_scale_pct": load_scale_pct,
        "sgen_scale_pct": sgen_scale_pct,
        "simbench_version": sb.__version__,
        "pandapower_version": pp.__version__,
        "converged": converged,
        "decision": "SOLVED" if converged else "INCONCLUSIVE",
        "summary": summary,
        "buses": buses_res,
        "lines": lines_res,
        "limitations": [
            "Steady-state AC power flow only (pandapower.runpp); does not model electrical transients, protection relay timing, or electromagnetic dynamics.",
            "Benchmark SimBench distribution network (1-LV-rural1--0-sw); not operational utility data.",
        ],
    }
    result_payload["result_hash"] = sha256_hex(canonical_json_bytes(result_payload))
    return result_payload

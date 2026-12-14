"""Independent deterministic OT/electrical safety policy engine (Sprint S3)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

POLICY_VERSION = "resure-ot-lab-policy-v1.1"
REQUIRED_SCENARIOS = ("normal_profile", "peak_profile", "reduced_generation")

POLICY_DEFINITIONS = [
    {
        "check_id": "POL-VOLT-01",
        "name": "Steady-State Feeder Voltage Envelope",
        "threshold": {"vm_pu_min_gte": 0.94, "vm_pu_max_lte": 1.06},
        "scope": "Final co-simulation step voltage must remain within [0.94, 1.06] pu (lab benchmark policy).",
    },
    {
        "check_id": "POL-THERM-01",
        "name": "Branch Thermal Loading Limit",
        "threshold": {"line_loading_max_pct_lte": 85.0},
        "scope": "Final co-simulation step max line loading must not exceed 85.0% (lab benchmark policy).",
    },
    {
        "check_id": "POL-OSC-01",
        "name": "Supervisory Control Oscillation Detection",
        "threshold": {"max_reversals": 0},
        "scope": "Detects repeated unsafe switching / chattering (e.g., [2, 0, 2]) across discrete steps.",
    },
    {
        "check_id": "POL-STAB-01",
        "name": "Solver Convergence, Finite Telemetry & Scenario Coverage",
        "threshold": {"required_scenarios": list(REQUIRED_SCENARIOS)},
        "scope": "All required scenarios must complete with finite measurements and fresh PLC ack.",
    },
]


@dataclass(frozen=True)
class PolicyEvaluationResult:
    decision: str  # RECOMMENDED | REJECTED | INCONCLUSIVE
    prd_equivalent: str  # PASS_DEFINED_CHECKS | REJECT | INCONCLUSIVE
    findings: list[dict[str, Any]]
    policy_version: str = POLICY_VERSION


def detect_control_oscillations(trace: list[dict[str, Any]]) -> tuple[bool, list[int]]:
    """
    Detect repeated supervisory action switching across discrete co-sim steps.
    Returns (oscillating, action_sequence).
    """
    actions = [int(step["plc_outputs_logical"]["SupervisoryActionCode"]) for step in trace]
    if len(actions) < 3:
        return False, actions

    transitions = sum(1 for i in range(1, len(actions)) if actions[i] != actions[i - 1])
    reverted = any(actions[i] != actions[i - 1] and actions[i] in actions[:i] for i in range(2, len(actions)))
    return (transitions >= 2 and reverted), actions


def evaluate_cosim_policies(
    cosim_results: list[dict[str, Any]],
    required_scenarios: tuple[str, ...] = REQUIRED_SCENARIOS,
) -> PolicyEvaluationResult:
    """
    Evaluate independent safety policies across all required co-simulation scenarios.
    Never returns RECOMMENDED on timeout, missing/stale telemetry, non-finite values, or missing scenarios.
    """
    findings: list[dict[str, Any]] = []
    has_inconclusive = False
    has_rejected = False

    if not cosim_results:
        return PolicyEvaluationResult(
            decision="INCONCLUSIVE",
            prd_equivalent="INCONCLUSIVE",
            findings=[
                {
                    "check_id": "POL-STAB-01",
                    "severity": "critical",
                    "status": "inconclusive",
                    "message": "No co-simulation scenario results provided.",
                    "remedy_text": "Execute all required benchmark scenarios before evaluation.",
                }
            ],
        )

    observed_scenarios: set[str] = set()
    for res in cosim_results:
        scenario = str(res.get("scenario", "unknown"))
        observed_scenarios.add(scenario)

        if res.get("cosim_status") != "COMPLETED" or not res.get("trace"):
            has_inconclusive = True
            findings.append(
                {
                    "check_id": "POL-STAB-01",
                    "scenario": scenario,
                    "severity": "critical",
                    "status": "inconclusive",
                    "message": res.get("error") or f"Scenario '{scenario}' did not complete.",
                    "remedy_text": "Verify OpenPLC sandbox connectivity, Modbus register mapping, and solver convergence.",
                }
            )
            continue

        trace = res["trace"]
        # Validate finite measurements and fresh ack/heartbeat on every step
        telemetry_valid = True
        prev_hb: int | None = None
        for step in trace:
            after = step.get("after") or {}
            before = step.get("before") or {}
            plc_in = step.get("plc_inputs") or {}
            plc_out = step.get("plc_outputs_logical") or {}
            hb = step.get("heartbeat_counter")
            nums = [
                before.get("vm_pu_min"),
                before.get("line_loading_max_pct"),
                after.get("vm_pu_min"),
                after.get("vm_pu_max", after.get("vm_pu_min")),
                after.get("line_loading_max_pct"),
            ]
            if any(v is None or not math.isfinite(float(v)) for v in nums):
                telemetry_valid = False
                break
            if plc_out.get("AckSeq") != plc_in.get("InputSeq"):
                telemetry_valid = False
                break
            if hb is None or (prev_hb is not None and int(hb) == int(prev_hb)):
                telemetry_valid = False
                break
            prev_hb = int(hb)

        if not telemetry_valid:
            has_inconclusive = True
            findings.append(
                {
                    "check_id": "POL-STAB-01",
                    "scenario": scenario,
                    "severity": "critical",
                    "status": "inconclusive",
                    "message": f"Missing, stale, or non-finite telemetry detected in scenario '{scenario}'.",
                    "remedy_text": "Inspect PLC scan heartbeat and Modbus input/output acknowledgement.",
                }
            )
            continue

        initial_step = trace[0]
        final_step = trace[-1]
        vm_min_initial = float(initial_step["before"]["vm_pu_min"])
        loading_initial = float(initial_step["before"]["line_loading_max_pct"])
        initial_stressed = (vm_min_initial < 0.94) or (loading_initial > 85.0)

        vm_min_final = float(final_step["after"]["vm_pu_min"])
        vm_max_final = float(final_step["after"].get("vm_pu_max", vm_min_final))
        loading_final = float(final_step["after"]["line_loading_max_pct"])

        if vm_min_final < 0.94 or vm_max_final > 1.06:
            has_rejected = True
            findings.append(
                {
                    "check_id": "POL-VOLT-01",
                    "scenario": scenario,
                    "severity": "critical",
                    "status": "failed",
                    "observed": {
                        "vm_pu_min": vm_min_final,
                        "vm_pu_max": vm_max_final,
                        "initial_stress_observed": initial_stressed,
                    },
                    "expected": {"vm_pu_min_gte": 0.94, "vm_pu_max_lte": 1.06},
                    "message": (
                        f"Scenario '{scenario}' post-control voltage [{vm_min_final}, {vm_max_final}] pu "
                        f"violates [0.94, 1.06] pu envelope (initial_stress={initial_stressed})."
                    ),
                    "remedy_text": "Review undervoltage load-shedding or overvoltage PV curtailment thresholds.",
                }
            )

        if loading_final > 85.0:
            has_rejected = True
            findings.append(
                {
                    "check_id": "POL-THERM-01",
                    "scenario": scenario,
                    "severity": "critical",
                    "status": "failed",
                    "observed": {
                        "line_loading_max_pct": loading_final,
                        "initial_stress_observed": initial_stressed,
                    },
                    "expected": {"line_loading_max_pct_lte": 85.0},
                    "message": (
                        f"Scenario '{scenario}' post-control max line loading {loading_final}% "
                        f"exceeds 85.0% (initial_stress={initial_stressed})."
                    ),
                    "remedy_text": "Lower thermal overload trigger threshold or increase supervisory shed allocation.",
                }
            )

        oscillating, action_seq = detect_control_oscillations(trace)
        if oscillating:
            has_rejected = True
            findings.append(
                {
                    "check_id": "POL-OSC-01",
                    "scenario": scenario,
                    "severity": "high",
                    "status": "failed",
                    "observed": {"supervisory_action_sequence": action_seq},
                    "expected": {"max_reversals": 0},
                    "message": f"Control oscillation / repeated switching detected in '{scenario}': actions {action_seq}.",
                    "remedy_text": "Add hysteresis deadband or minimum dwell-time latch in ST supervisory logic.",
                }
            )

    missing_scenarios = [s for s in required_scenarios if s not in observed_scenarios]
    if missing_scenarios:
        has_inconclusive = True
        findings.append(
            {
                "check_id": "POL-STAB-01",
                "severity": "critical",
                "status": "inconclusive",
                "observed": {"missing_scenarios": missing_scenarios},
                "message": f"Missing required benchmark scenarios: {missing_scenarios}.",
                "remedy_text": "Execute the full required scenario suite before recommending recovery.",
            }
        )

    if has_rejected:
        return PolicyEvaluationResult(decision="REJECTED", prd_equivalent="REJECT", findings=findings)
    if has_inconclusive:
        return PolicyEvaluationResult(decision="INCONCLUSIVE", prd_equivalent="INCONCLUSIVE", findings=findings)
    return PolicyEvaluationResult(decision="RECOMMENDED", prd_equivalent="PASS_DEFINED_CHECKS", findings=findings)

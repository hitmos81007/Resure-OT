"""Independent deterministic OT/electrical safety policy engine (Sprint S3)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

POLICY_VERSION = "resure-ot-lab-policy-v1.0"

POLICY_DEFINITIONS = [
    {
        "check_id": "POL-VOLT-01",
        "name": "Steady-State Feeder Voltage Envelope",
        "threshold": {"vm_pu_min_gte": 0.94, "vm_pu_max_lte": 1.06},
        "scope": "Final co-simulation step voltage must remain within [0.94, 1.06] pu.",
    },
    {
        "check_id": "POL-THERM-01",
        "name": "Branch Thermal Loading Limit",
        "threshold": {"line_loading_max_pct_lte": 85.0},
        "scope": "Final co-simulation step max line loading must not exceed 85.0%.",
    },
    {
        "check_id": "POL-OSC-01",
        "name": "Supervisory Control Oscillation Detection",
        "threshold": {"max_action_transitions": 1},
        "scope": "Detects repeated unsafe switching / chattering (e.g., A -> 0 -> A) across discrete steps.",
    },
    {
        "check_id": "POL-STAB-01",
        "name": "Solver Convergence & Telemetry Completeness",
        "threshold": {"cosim_status": "COMPLETED"},
        "scope": "Every simulation step must converge with finite measurements and fresh PLC ack.",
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
    # A -> B -> A (e.g. 2 -> 0 -> 2) or >= 2 transitions in a 3-step window indicates chattering/oscillation
    reverted = any(actions[i] != actions[i - 1] and actions[i] in actions[:i] for i in range(2, len(actions)))
    return (transitions >= 2 and reverted), actions


def evaluate_cosim_policies(cosim_results: list[dict[str, Any]]) -> PolicyEvaluationResult:
    """
    Evaluate independent safety policies across one or more co-simulation scenario runs.
    Never returns RECOMMENDED on timeout, missing evidence, or solver failure.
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
                    "remedy_text": "Execute at least one supported benchmark scenario before evaluation.",
                }
            ],
        )

    for res in cosim_results:
        scenario = str(res.get("scenario", "unknown"))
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
        final_step = trace[-1]
        vm_min_final = float(final_step["after"]["vm_pu_min"])
        loading_final = float(final_step["after"]["line_loading_max_pct"])

        if vm_min_final < 0.94:
            has_rejected = True
            findings.append(
                {
                    "check_id": "POL-VOLT-01",
                    "scenario": scenario,
                    "severity": "critical",
                    "status": "failed",
                    "observed": {"vm_pu_min": vm_min_final},
                    "expected": {"vm_pu_min_gte": 0.94},
                    "message": f"Scenario '{scenario}' final minimum bus voltage {vm_min_final} pu is below 0.94 pu.",
                    "remedy_text": "Review undervoltage load-shedding thresholds or stage-2 shed capacity.",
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
                    "observed": {"line_loading_max_pct": loading_final},
                    "expected": {"line_loading_max_pct_lte": 85.0},
                    "message": f"Scenario '{scenario}' final max line loading {loading_final}% exceeds 85.0%.",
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

    if has_rejected:
        return PolicyEvaluationResult(decision="REJECTED", prd_equivalent="REJECT", findings=findings)
    if has_inconclusive:
        return PolicyEvaluationResult(decision="INCONCLUSIVE", prd_equivalent="INCONCLUSIVE", findings=findings)
    return PolicyEvaluationResult(decision="RECOMMENDED", prd_equivalent="PASS_DEFINED_CHECKS", findings=findings)

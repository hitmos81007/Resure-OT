"""Bounded, non-executing OpenPLC v4 bundle completeness inspection and semantic comparison."""

from __future__ import annotations

import difflib
import io
import json
import re
import zipfile
from typing import Any

from services.api.crypto import inspect_zip_safety

REQUIRED_OPENPLC_V4_FILES = (
    "generated.hpp",
    "program.st",
    "pou_MAIN.cpp",
    "configuration.cpp",
    "debug-map.json",
    "strucpp_runtime/include/iec_std_lib.hpp",
)

LOCATED_VAR_RE = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+AT\s+(%[IQM][XWDL]\d+(?:\.\d+)?)\s*:\s*([A-Za-z0-9_]+)(?:\s*:=\s*([^;]+))?;",
    re.MULTILINE,
)


def _strip_single_root(entries: list[str]) -> tuple[dict[str, str], str | None]:
    """Map normalized archive paths (stripping 'src/' if present) to original archive member names."""
    mapping: dict[str, str] = {}
    root_prefix: str | None = None
    if entries and all(e.startswith("src/") for e in entries):
        root_prefix = "src/"
    for e in entries:
        logical = e[len(root_prefix):] if root_prefix else e
        mapping[logical] = e
    return mapping, root_prefix


def extract_located_st_vars(st_source: str) -> dict[str, dict[str, str]]:
    """Extract IEC 61131-3 AT-located variable declarations from ST source."""
    result: dict[str, dict[str, str]] = {}
    for match in LOCATED_VAR_RE.finditer(st_source):
        name, addr, dtype, init_val = match.groups()
        result[name] = {
            "address": addr,
            "type": dtype,
            "initial": (init_val or "").strip(),
        }
    return result


def inspect_openplc_v4_bundle(raw_bytes: bytes) -> dict[str, Any]:
    """
    Bounded, non-executing inspection of an OpenPLC Runtime v4 deployment bundle.
    Never extracts to disk or executes code.
    """
    archive = inspect_zip_safety(raw_bytes)
    if not archive.safe:
        return {
            "completeness_status": "REJECTED",
            "archive_safe": False,
            "entry_count": archive.entry_count,
            "total_expanded_bytes": archive.total_expanded_bytes,
            "missing_files": [],
            "misplaced_files": [],
            "extracted_io_vars": {},
            "modbus_config": None,
            "findings": [{"check_id": "ARCHIVE_SAFETY", "severity": "critical", "message": e} for e in archive.errors],
        }

    logical_map, root_prefix = _strip_single_root(archive.entries)
    missing_files = [req for req in REQUIRED_OPENPLC_V4_FILES if req not in logical_map]
    misplaced_files: list[str] = []

    # Detect misplaced modbus_slave.json outside conf/
    if "conf/modbus_slave.json" not in logical_map:
        for logical in logical_map:
            if logical.endswith("modbus_slave.json") and logical != "conf/modbus_slave.json":
                misplaced_files.append(logical)

    findings: list[dict[str, str]] = []
    for mf in missing_files:
        findings.append(
            {
                "check_id": "MISSING_REQUIRED_FILE",
                "severity": "critical",
                "message": f"Required OpenPLC v4 bundle file missing: {mf}",
            }
        )
    for mp in misplaced_files:
        findings.append(
            {
                "check_id": "MISPLACED_CONFIG",
                "severity": "warning",
                "message": f"Configuration file misplaced at '{mp}' (expected 'conf/modbus_slave.json').",
            }
        )

    extracted_io_vars: dict[str, dict[str, str]] = {}
    modbus_config: dict[str, Any] | None = None
    unsupported_reason: str | None = None

    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        if "program.st" in logical_map:
            st_text = zf.read(logical_map["program.st"]).decode("utf-8", errors="replace")
            extracted_io_vars = extract_located_st_vars(st_text)
        if "conf/modbus_slave.json" in logical_map:
            try:
                modbus_config = json.loads(zf.read(logical_map["conf/modbus_slave.json"]).decode("utf-8"))
                hr = modbus_config.get("buffer_mapping", {}).get("holding_registers", {})
                if not isinstance(hr, dict) or "qw_count" not in hr or "mw_count" not in hr:
                    findings.append(
                        {
                            "check_id": "MODBUS_CONFIG_INCOMPLETE",
                            "severity": "warning",
                            "message": "modbus_slave.json missing holding_registers qw_count/mw_count mapping.",
                        }
                    )
            except Exception as exc:
                findings.append(
                    {
                        "check_id": "MODBUS_CONFIG_INVALID",
                        "severity": "critical",
                        "message": f"Invalid conf/modbus_slave.json: {exc}",
                    }
                )
        else:
            findings.append(
                {
                    "check_id": "MISSING_MODBUS_CONFIG",
                    "severity": "warning",
                    "message": "conf/modbus_slave.json not present; modbus_slave plugin would remain disabled.",
                }
            )

    if len(missing_files) == len(REQUIRED_OPENPLC_V4_FILES):
        status = "UNSUPPORTED"
        unsupported_reason = "Archive does not match supported OpenPLC Runtime v4 bundle layout."
    elif missing_files or any(f["severity"] == "critical" for f in findings):
        status = "INCOMPLETE"
    else:
        status = "COMPLETE"

    return {
        "completeness_status": status,
        "archive_safe": True,
        "root_prefix": root_prefix,
        "entry_count": archive.entry_count,
        "total_expanded_bytes": archive.total_expanded_bytes,
        "missing_files": missing_files,
        "misplaced_files": misplaced_files,
        "extracted_io_vars": extracted_io_vars,
        "modbus_config": modbus_config,
        "unsupported_reason": unsupported_reason,
        "findings": findings,
    }


def compare_openplc_bundles(baseline_bytes: bytes, candidate_bytes: bytes) -> dict[str, Any]:
    """
    Conservative structured + textual comparison of two OpenPLC v4 bundles.
    Distinguishes structurally parsed differences from raw textual diffs and marks unknown constructs.
    """
    base_insp = inspect_openplc_v4_bundle(baseline_bytes)
    cand_insp = inspect_openplc_v4_bundle(candidate_bytes)

    if not base_insp["archive_safe"] or not cand_insp["archive_safe"]:
        return {
            "comparison_status": "REJECTED",
            "reason": "One or both archives failed archive safety inspection.",
            "baseline_status": base_insp["completeness_status"],
            "candidate_status": cand_insp["completeness_status"],
        }

    def _read_member(raw: bytes, logical_name: str) -> str | None:
        insp = inspect_openplc_v4_bundle(raw)
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            lmap, _ = _strip_single_root([n for n in zf.namelist()])
            # normalize
            norm_map = {k.lstrip("./"): v for k, v in lmap.items()}
            if logical_name in norm_map:
                return zf.read(norm_map[logical_name]).decode("utf-8", errors="replace")
        return None

    base_st = _read_member(baseline_bytes, "program.st") or ""
    cand_st = _read_member(candidate_bytes, "program.st") or ""

    base_vars = base_insp["extracted_io_vars"]
    cand_vars = cand_insp["extracted_io_vars"]

    var_changes: list[dict[str, Any]] = []
    for vname in sorted(set(base_vars.keys()) | set(cand_vars.keys())):
        if vname not in base_vars:
            var_changes.append({"variable": vname, "change": "added", "old": None, "new": cand_vars[vname]})
        elif vname not in cand_vars:
            var_changes.append({"variable": vname, "change": "removed", "old": base_vars[vname], "new": None})
        elif base_vars[vname] != cand_vars[vname]:
            var_changes.append({"variable": vname, "change": "modified", "old": base_vars[vname], "new": cand_vars[vname]})

    modbus_changes: list[dict[str, Any]] = []
    if base_insp["modbus_config"] != cand_insp["modbus_config"]:
        modbus_changes.append(
            {
                "path": "conf/modbus_slave.json",
                "old": base_insp["modbus_config"],
                "new": cand_insp["modbus_config"],
            }
        )

    st_diff_lines = list(
        difflib.unified_diff(
            base_st.splitlines(),
            cand_st.splitlines(),
            fromfile="baseline/program.st",
            tofile="candidate/program.st",
            lineterm="",
        )
    )

    unsupported_constructs = []
    for kw in ("FUNCTION_BLOCK", "STRUCT", "POINTER TO", "EXTERN"):
        if kw in cand_st or kw in base_st:
            unsupported_constructs.append(kw)

    return {
        "comparison_status": "COMPLETED",
        "baseline_completeness": base_insp["completeness_status"],
        "candidate_completeness": cand_insp["completeness_status"],
        "semantic_io_changes": var_changes,
        "modbus_config_changes": modbus_changes,
        "st_unified_diff": st_diff_lines[:200],
        "st_diff_truncated": len(st_diff_lines) > 200,
        "unsupported_syntax_detected": unsupported_constructs,
        "note": "Structured extraction covers AT-located I/O variables and modbus_slave.json; full IEC 61131-3 semantic equivalence is not claimed.",
    }

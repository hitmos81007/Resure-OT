"""Sprint S2 unit & API tests for JWT/RBAC, cross-org isolation, self-approval denial, completeness, and semantic diff."""

from __future__ import annotations

import io
import zipfile
from unittest.mock import MagicMock, patch

import httpx
import jwt
import pytest
from fastapi import HTTPException

from services.api import auth as api_auth
from services.api.main import app
from services.api.vault_inspector import compare_openplc_bundles, inspect_openplc_v4_bundle


def _make_bundle(st_text: str, include_modbus: bool = True, extra_missing: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        files = {
            "src/generated.hpp": "// gen",
            "src/program.st": st_text,
            "src/pou_MAIN.cpp": "// main",
            "src/configuration.cpp": "// cfg",
            "src/debug-map.json": "{}",
            "src/strucpp_runtime/include/iec_std_lib.hpp": "// std",
        }
        if include_modbus:
            files["src/conf/modbus_slave.json"] = '{"network_configuration":{"host":"0.0.0.0","port":502},"buffer_mapping":{"holding_registers":{"qw_count":3,"mw_count":4},"coils":{"qx_bits":8}}}'
        for k, v in files.items():
            if extra_missing and k.endswith(extra_missing):
                continue
            zf.writestr(k, v)
    return buf.getvalue()


def test_openplc_v4_bundle_completeness_and_unsupported() -> None:
    st_ok = "PROGRAM main\nVAR\n  V AT %MW0 : INT := 1000;\nEND_VAR\nEND_PROGRAM\n"
    res_ok = inspect_openplc_v4_bundle(_make_bundle(st_ok))
    assert res_ok["completeness_status"] == "COMPLETE"
    assert "V" in res_ok["extracted_io_vars"]

    res_inc = inspect_openplc_v4_bundle(_make_bundle(st_ok, extra_missing="program.st"))
    assert res_inc["completeness_status"] == "INCOMPLETE"
    assert "program.st" in res_inc["missing_files"]

    buf_unsup = io.BytesIO()
    with zipfile.ZipFile(buf_unsup, "w") as zf:
        zf.writestr("random.txt", "hello")
    res_unsup = inspect_openplc_v4_bundle(buf_unsup.getvalue())
    assert res_unsup["completeness_status"] == "UNSUPPORTED"


def test_semantic_comparison_detects_io_and_st_changes() -> None:
    st1 = "PROGRAM main\nVAR\n  V AT %MW0 : INT := 1000;\nEND_VAR\nEND_PROGRAM\n"
    st2 = "PROGRAM main\nVAR\n  V AT %MW0 : INT := 950;\n  Cmd AT %QX0.0 : BOOL := FALSE;\nEND_VAR\nFUNCTION_BLOCK FB1\nEND_PROGRAM\n"
    b1 = _make_bundle(st1)
    b2 = _make_bundle(st2)

    diff = compare_openplc_bundles(b1, b2)
    assert diff["comparison_status"] == "COMPLETED"
    assert any(c["variable"] == "Cmd" and c["change"] == "added" for c in diff["semantic_io_changes"])
    assert any(c["variable"] == "V" and c["change"] == "modified" for c in diff["semantic_io_changes"])
    assert "FUNCTION_BLOCK" in diff["unsupported_syntax_detected"]
    assert len(diff["st_unified_diff"]) > 0


@pytest.mark.asyncio
async def test_auth_missing_expired_and_role_enforcement() -> None:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        # 1. Missing token -> 401
        r_no = await client.get("/api/v1/assets")
        assert r_no.status_code == 401

        # 2. Expired / invalid JWT -> 401
        with patch.object(api_auth, "verify_supabase_jwt", side_effect=HTTPException(status_code=401, detail="Expired")):
            r_exp = await client.get("/api/v1/assets", headers={"Authorization": "Bearer expired"})
            assert r_exp.status_code == 401

        # 3. Missing membership -> 403
        mock_store = MagicMock()
        mock_store.get_active_membership.return_value = None
        with patch.object(api_auth, "verify_supabase_jwt", return_value={"sub": "u-none", "email": "x@y.com"}), patch(
            "services.api.supabase_store.get_supabase_store", return_value=mock_store
        ):
            r_nomem = await client.get("/api/v1/assets", headers={"Authorization": "Bearer valid"})
            assert r_nomem.status_code == 403

        # 4. Reviewer cannot register asset -> 403
        mock_store.get_active_membership.return_value = {"org_id": "org-1", "user_id": "u-rev", "role": "reviewer", "status": "active"}
        with patch.object(api_auth, "verify_supabase_jwt", return_value={"sub": "u-rev"}), patch(
            "services.api.supabase_store.get_supabase_store", return_value=mock_store
        ):
            r_forb = await client.post(
                "/api/v1/assets",
                headers={"Authorization": "Bearer valid"},
                json={"label": "Feeder-1"},
            )
            assert r_forb.status_code == 403


@pytest.mark.asyncio
async def test_self_approval_and_cross_org_denied() -> None:
    mock_store = MagicMock()
    # Actor is reviewer/approver u-1 in org-1, and artifact uploader_id is ALSO u-1 -> self-approval denied (403)
    mock_store.get_active_membership.return_value = {"org_id": "org-1", "user_id": "u-1", "role": "approver", "status": "active"}
    mock_store.get_artifact.return_value = {
        "id": "art-1",
        "org_id": "org-1",
        "asset_id": "asset-1",
        "uploader_id": "u-1",
        "state": "pending_review",
    }
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        with patch.object(api_auth, "verify_supabase_jwt", return_value={"sub": "u-1"}), patch(
            "services.api.supabase_store.get_supabase_store", return_value=mock_store
        ), patch("services.api.vault_routes.get_supabase_store", return_value=mock_store):
            r_self = await client.post(
                "/api/v1/artifacts/art-1/approve",
                headers={"Authorization": "Bearer valid"},
                json={"action": "approved", "rationale": "self", "promote_baseline": True},
            )
            assert r_self.status_code == 403

            # Cross-org: get_artifact scoped to org-1 returns None for org-2 artifact -> 404
            mock_store.get_artifact.return_value = None
            r_cross = await client.get("/api/v1/artifacts/art-other-org", headers={"Authorization": "Bearer valid"})
            assert r_cross.status_code == 404

"""Live Sprint S2 + S3 end-to-end integration test against real Supabase Auth/DB/Storage and Docker OpenPLC v4."""

from __future__ import annotations

import asyncio
import os
import secrets
import uuid

import httpx
from dotenv import dotenv_values

from scripts.verify_openplc_cosim import BUILD_DIR, package_build_bundle
from services.api import main as api_main
from services.api.crypto import sha256_hex


def _ensure_user(supa_url: str, srv_key: str, email: str, password: str) -> str:
    hdr = {"apikey": srv_key, "Authorization": f"Bearer {srv_key}", "Content-Type": "application/json"}
    with httpx.Client(timeout=15.0) as c:
        r = c.post(
            f"{supa_url}/auth/v1/admin/users",
            headers=hdr,
            json={"email": email, "password": password, "email_confirm": True},
        )
        if r.status_code in (200, 201):
            return str(r.json()["id"])
        # If already exists, list and find
        rl = c.get(f"{supa_url}/auth/v1/admin/users", headers=hdr, params={"per_page": "100"})
        rl.raise_for_status()
        for u in rl.json().get("users", []):
            if u.get("email") == email:
                # Reset password to current ephemeral test password
                c.put(
                    f"{supa_url}/auth/v1/admin/users/{u['id']}",
                    headers=hdr,
                    json={"password": password, "email_confirm": True},
                ).raise_for_status()
                return str(u["id"])
        raise RuntimeError(f"Failed to provision user {email}: {r.status_code} {r.text[:150]}")


def _login_user(supa_url: str, anon_key: str, email: str, password: str) -> str:
    with httpx.Client(timeout=15.0) as c:
        r = c.post(
            f"{supa_url}/auth/v1/token",
            params={"grant_type": "password"},
            headers={"apikey": anon_key, "Content-Type": "application/json"},
            json={"email": email, "password": password},
        )
        r.raise_for_status()
        return str(r.json()["access_token"])


def _ensure_org_and_membership(
    supa_url: str, srv_key: str, slug: str, name: str, user_id: str, role: str
) -> str:
    hdr = {"apikey": srv_key, "Authorization": f"Bearer {srv_key}", "Content-Type": "application/json"}
    with httpx.Client(timeout=15.0) as c:
        ro = c.get(f"{supa_url}/rest/v1/organizations", headers=hdr, params={"slug": f"eq.{slug}"})
        ro.raise_for_status()
        if ro.json():
            org_id = str(ro.json()[0]["id"])
        else:
            rc = c.post(
                f"{supa_url}/rest/v1/organizations",
                headers={**hdr, "Prefer": "return=representation"},
                json={"name": name, "slug": slug},
            )
            rc.raise_for_status()
            org_id = str(rc.json()[0]["id"])

        rm = c.get(
            f"{supa_url}/rest/v1/memberships",
            headers=hdr,
            params={"org_id": f"eq.{org_id}", "user_id": f"eq.{user_id}"},
        )
        rm.raise_for_status()
        if not rm.json():
            c.post(
                f"{supa_url}/rest/v1/memberships",
                headers=hdr,
                json={"org_id": org_id, "user_id": user_id, "role": role, "status": "active"},
            ).raise_for_status()
        return org_id


async def main() -> int:
    env = dotenv_values(".env")
    web_env = dotenv_values("apps/web/.env.local")
    supa_url = env["SUPABASE_URL"].rstrip("/")
    srv_key = env["SUPABASE_SERVICE_ROLE_KEY"]
    anon_key = web_env["VITE_SUPABASE_PUBLISHABLE_KEY"]

    # Configure local OpenPLC sandbox for live S3 run
    from scripts.verify_openplc_cosim import _authenticate_lab_client
    import json
    from pathlib import Path

    _authenticate_lab_client("https://127.0.0.1:8444")
    creds = json.loads(Path("lab/runtime_data/.lab_smoke_creds.json").read_text(encoding="utf-8"))
    api_main.settings.openplc_sandbox_url = "https://127.0.0.1:8444"
    api_main.settings.openplc_allow_insecure_localhost = True
    api_main.settings.openplc_username = creds["username"]
    api_main.settings.openplc_password = creds["password"]

    pw = secrets.token_urlsafe(16)
    u_eng_id = _ensure_user(supa_url, srv_key, "s2_eng@resure-ot.test", pw)
    u_app_id = _ensure_user(supa_url, srv_key, "s2_app@resure-ot.test", pw)
    u_orgb_id = _ensure_user(supa_url, srv_key, "s2_orgb@resure-ot.test", pw)

    org_a = _ensure_org_and_membership(supa_url, srv_key, "resure-lab-a", "ReSure Lab A", u_eng_id, "engineer")
    _ensure_org_and_membership(supa_url, srv_key, "resure-lab-a", "ReSure Lab A", u_app_id, "approver")
    org_b = _ensure_org_and_membership(supa_url, srv_key, "resure-lab-b", "ReSure Lab B", u_orgb_id, "admin")

    tok_eng = _login_user(supa_url, anon_key, "s2_eng@resure-ot.test", pw)
    tok_app = _login_user(supa_url, anon_key, "s2_app@resure-ot.test", pw)
    tok_orgb = _login_user(supa_url, anon_key, "s2_orgb@resure-ot.test", pw)
    print("1. Supabase Auth JWTs obtained for Org A (engineer, approver) and Org B (admin).")

    bundle = package_build_bundle(BUILD_DIR)
    bundle_sha = sha256_hex(bundle)
    api_main.settings.allowlisted_lab_sha256s = bundle_sha

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api_main.app), base_url="http://testserver") as client:
        # 2. Verify /auth/me
        r_me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_eng}"})
        assert r_me.status_code == 200 and r_me.json()["role"] == "engineer"
        print("2. /api/v1/auth/me verified:", r_me.json()["role"], "org_id:", org_a)

        # 3. Engineer registers unique asset
        label = f"Feeder-LV-{uuid.uuid4().hex[:6]}"
        r_asset = await client.post(
            "/api/v1/assets",
            headers={"Authorization": f"Bearer {tok_eng}"},
            json={"label": label, "adapter_type": "openplc_v4", "runtime_version": "v4.4.0"},
        )
        assert r_asset.status_code == 201, r_asset.text
        asset_id = r_asset.json()["asset"]["id"]
        print("3. Asset registered:", label, asset_id)

        # 4. Engineer uploads genuine compiled OpenPLC v4 bundle
        r_up = await client.post(
            f"/api/v1/assets/{asset_id}/artifacts",
            headers={"Authorization": f"Bearer {tok_eng}"},
            files={"file": ("feeder_load_mgmt.zip", bundle, "application/zip")},
            data={"version_label": "v1.0.0-s2-live"},
        )
        assert r_up.status_code == 201, r_up.text
        art_id = r_up.json()["artifact"]["id"]
        assert r_up.json()["artifact"]["sha256"] == bundle_sha
        print("4. Artifact uploaded & signed:", art_id, "completeness:", r_up.json()["artifact"]["inspection_json"]["completeness_status"])

        # 5. Byte-for-byte download round-trip
        r_dl = await client.get(f"/api/v1/artifacts/{art_id}/download", headers={"Authorization": f"Bearer {tok_eng}"})
        assert r_dl.status_code == 200 and r_dl.content == bundle
        print("5. Private storage byte-for-byte download verified:", len(r_dl.content), "bytes")

        # 6. Cross-organization isolation (Org B user -> 404) & Direct Supabase RLS check
        r_cross = await client.get(f"/api/v1/artifacts/{art_id}", headers={"Authorization": f"Bearer {tok_orgb}"})
        assert r_cross.status_code == 404
        with httpx.Client(timeout=10.0) as direct:
            r_rls = direct.get(
                f"{supa_url}/rest/v1/artifacts",
                headers={"apikey": anon_key, "Authorization": f"Bearer {tok_orgb}"},
                params={"id": f"eq.{art_id}"},
            )
            assert r_rls.status_code == 200 and r_rls.json() == []
        print("6. Cross-org API (404) and direct PostgREST RLS ([]) isolation verified.")

        # 7. Self-approval denied (403)
        r_self = await client.post(
            f"/api/v1/artifacts/{art_id}/approve",
            headers={"Authorization": f"Bearer {tok_eng}"},
            json={"action": "approved", "rationale": "self", "promote_baseline": False},
        )
        assert r_self.status_code == 403
        print("7. Self-approval denied (403).")

        # 8. Independent Approver approves & promotes baseline (200)
        r_app = await client.post(
            f"/api/v1/artifacts/{art_id}/approve",
            headers={"Authorization": f"Bearer {tok_app}"},
            json={"action": "approved", "rationale": "Verified baseline", "promote_baseline": True},
        )
        assert r_app.status_code == 200 and r_app.json()["baseline"]["status"] == "active"
        print("8. Independent approval & active baseline promotion verified:", r_app.json()["baseline"]["id"])

        # 9. Semantic comparison
        r_cmp = await client.post(
            "/api/v1/compare",
            headers={"Authorization": f"Bearer {tok_app}"},
            json={"baseline_artifact_id": art_id, "candidate_artifact_id": art_id},
        )
        assert r_cmp.status_code == 200 and r_cmp.json()["comparison_status"] == "COMPLETED"
        print("9. Semantic comparison verified.")

        # 10. Live S3 Assurance Run (OpenPLC v4 + pandapower + DB persistence)
        # Ensure lab OpenPLC credentials exist in env or .lab_smoke_creds.json
        r_run = await client.post(
            "/api/v1/runs",
            headers={"Authorization": f"Bearer {tok_eng}"},
            json={"asset_id": asset_id, "artifact_id": art_id},
            timeout=120.0,
        )
        assert r_run.status_code == 200, r_run.text
        run_data = r_run.json()
        print("10. Live S3 Assurance Run:", run_data["decision"], "run_id:", run_data["run_id"])
        assert run_data["decision"] == "RECOMMENDED"

        # 11. Authorized Human Decision + Duplicate Decision Rejection (409)
        r_dec = await client.post(
            f"/api/v1/runs/{run_data['run_id']}/decision",
            headers={"Authorization": f"Bearer {tok_app}"},
            json={"human_decision": "approved_for_reviewed_recovery", "rationale": "Live S3 verified"},
        )
        assert r_dec.status_code == 200 and r_dec.json()["auto_restore_executed"] is False
        r_dup = await client.post(
            f"/api/v1/runs/{run_data['run_id']}/decision",
            headers={"Authorization": f"Bearer {tok_app}"},
            json={"human_decision": "declined", "rationale": "dup"},
        )
        assert r_dup.status_code == 409
        print("11. Human recovery decision persisted & duplicate rejected (409).")

        # 12. Audit trail check
        r_aud = await client.get("/api/v1/audit?limit=10", headers={"Authorization": f"Bearer {tok_app}"})
        assert r_aud.status_code == 200 and len(r_aud.json()["events"]) >= 4
        print("12. Audit trail verified:", len(r_aud.json()["events"]), "events.")

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

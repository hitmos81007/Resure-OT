"""Sprint S6 Release Verification: PostgreSQL RPC ACLs, unauthorized PostgREST RPC denial, Auth workflows, and signing persistence."""

from __future__ import annotations

import re
import secrets
import uuid

import httpx
import psycopg
from dotenv import dotenv_values

from services.api.crypto import SigningService


def _clean_db_url(raw: str) -> str:
    return re.sub(r":\[([^\]]+)\]@", r":\1@", raw.strip())


def main() -> int:
    env = dotenv_values(".env")
    web_env = dotenv_values("apps/web/.env.local")
    db_url = _clean_db_url(str(env["DATABASE_URL"]))
    supa_url = str(env["SUPABASE_URL"]).rstrip("/")
    srv_key = str(env["SUPABASE_SERVICE_ROLE_KEY"])
    anon_key = str(web_env.get("VITE_SUPABASE_PUBLISHABLE_KEY") or web_env.get("VITE_SUPABASE_ANON_KEY"))

    # 1. Verify PostgreSQL effective function privileges for SECURITY DEFINER RPCs
    privs_sql = """
    SELECT p.proname,
           has_function_privilege('anon', p.oid, 'EXECUTE') AS anon_exec,
           has_function_privilege('authenticated', p.oid, 'EXECUTE') AS auth_exec,
           has_function_privilege('service_role', p.oid, 'EXECUTE') AS srv_exec
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public'
      AND p.proname IN (
        'onboard_private_org_tx',
        'review_org_access_request_tx',
        'persist_validation_run_and_report_tx',
        'is_active_org_member'
      )
    ORDER BY p.proname;
    """
    with psycopg.connect(db_url, connect_timeout=15) as conn:
        rows = conn.execute(privs_sql).fetchall()
    priv_map = {r[0]: (r[1], r[2], r[3]) for r in rows}
    print("S6 1. PostgreSQL function privileges:", priv_map)
    for fn in ("onboard_private_org_tx", "review_org_access_request_tx", "persist_validation_run_and_report_tx"):
        assert priv_map[fn] == (False, False, True), f"Unsafe privileges on {fn}: {priv_map[fn]}"
    assert priv_map["is_active_org_member"] == (False, True, True), f"Unexpected is_active_org_member privs: {priv_map['is_active_org_member']}"

    # 2. Obtain real authenticated JWT for s2_eng@resure-ot.test and verify direct PostgREST RPC calls are DENIED
    pw = f"S6!{secrets.token_hex(8)}"
    hdr_srv = {"apikey": srv_key, "Authorization": f"Bearer {srv_key}", "Content-Type": "application/json"}
    with httpx.Client(timeout=15.0) as c:
        rl = c.get(f"{supa_url}/auth/v1/admin/users", headers=hdr_srv, params={"per_page": "100"})
        rl.raise_for_status()
        eng_user = next(u for u in rl.json().get("users", []) if u.get("email") == "s2_eng@resure-ot.test")
        c.put(f"{supa_url}/auth/v1/admin/users/{eng_user['id']}", headers=hdr_srv, json={"password": pw, "email_confirm": True}).raise_for_status()

        rt = c.post(
            f"{supa_url}/auth/v1/token",
            params={"grant_type": "password"},
            headers={"apikey": anon_key, "Content-Type": "application/json"},
            json={"email": "s2_eng@resure-ot.test", "password": pw},
        )
        rt.raise_for_status()
        auth_jwt = rt.json()["access_token"]

        for role_name, hdr in [
            ("anon", {"apikey": anon_key, "Authorization": f"Bearer {anon_key}", "Content-Type": "application/json"}),
            ("authenticated", {"apikey": anon_key, "Authorization": f"Bearer {auth_jwt}", "Content-Type": "application/json"}),
        ]:
            r1 = c.post(
                f"{supa_url}/rest/v1/rpc/onboard_private_org_tx",
                headers=hdr,
                json={
                    "p_user_id": eng_user["id"],
                    "p_full_name": "Attacker",
                    "p_designation": "Attacker",
                    "p_industry_sector": "Test",
                    "p_org_name": "Evil Org",
                    "p_org_slug": f"evil-{secrets.token_hex(3)}",
                },
            )
            assert r1.status_code in (401, 403), f"{role_name} unexpectedly allowed onboard_private_org_tx: {r1.status_code} {r1.text}"

            r2 = c.post(
                f"{supa_url}/rest/v1/rpc/review_org_access_request_tx",
                headers=hdr,
                json={
                    "p_org_id": str(uuid.uuid4()),
                    "p_request_id": str(uuid.uuid4()),
                    "p_reviewer_id": eng_user["id"],
                    "p_decision": "approved",
                    "p_assigned_role": "approver",
                    "p_rationale": "forged",
                },
            )
            assert r2.status_code in (401, 403), f"{role_name} unexpectedly allowed review_org_access_request_tx: {r2.status_code} {r2.text}"

            r3 = c.post(
                f"{supa_url}/rest/v1/rpc/persist_validation_run_and_report_tx",
                headers=hdr,
                json={"p_run": {}, "p_report": {}},
            )
            assert r3.status_code in (401, 403), f"{role_name} unexpectedly allowed persist_validation_run_and_report_tx: {r3.status_code} {r3.text}"
    print("S6 2. Direct unauthorized PostgREST RPC calls denied (401/403) for both anon and authenticated.")

    # 3. Verify live public signup endpoint behavior (checks whether email confirmation is enforced)
    test_signup_email = f"s6-signup-{secrets.token_hex(4)}@resure-ot.test"
    with httpx.Client(timeout=15.0) as c:
        rs = c.post(
            f"{supa_url}/auth/v1/signup",
            headers={"apikey": anon_key, "Content-Type": "application/json"},
            json={"email": test_signup_email, "password": pw, "data": {"full_name": "S6 Signup Test"}},
        )
        # Clean up synthetic signup user immediately if created
        uid = rs.json().get("id") or (rs.json().get("user") or {}).get("id")
        if uid:
            c.delete(f"{supa_url}/auth/v1/admin/users/{uid}", headers=hdr_srv)
        has_immediate_session = bool(rs.json().get("access_token"))
        print(
            f"S6 3. Public /auth/v1/signup status={rs.status_code}, "
            f"immediate_session={has_immediate_session}, confirmation_sent={bool((rs.json().get('user') or rs.json()).get('confirmation_sent_at'))}"
        )

        # Verify password recovery request endpoint
        r_rec = c.post(
            f"{supa_url}/auth/v1/recover",
            headers={"apikey": anon_key, "Content-Type": "application/json"},
            json={"email": "s2_eng@resure-ot.test"},
        )
        print(f"S6 4. Password recovery /auth/v1/recover status={r_rec.status_code}")

    # 4. Persistent signing identity across SigningService restarts
    s1 = SigningService(key_id="s6-persist-k1")
    payload = {"run_id": "s6-r1", "decision": "RECOMMENDED"}
    sig = s1.sign_canonical_manifest(payload, context="resure-ot:report:v1")
    s2 = SigningService(key_id="s6-persist-k1", private_key_b64=s1.export_private_key_b64(), require_persistent=True)
    ok, msg = s2.verify_canonical_manifest(payload, sig, "s6-persist-k1", context="resure-ot:report:v1")
    assert ok is True, msg
    print("S6 5. Signing identity persistence across restarts verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

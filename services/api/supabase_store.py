"""Supabase PostgREST & Private Storage client using service role key with mandatory server-side org scoping."""

from __future__ import annotations

import uuid
from functools import lru_cache
from typing import Any

import httpx

from services.api.config import get_settings
from services.api.crypto import canonical_json_bytes, sha256_hex


class SupabaseStoreError(RuntimeError):
    """Raised when a Supabase REST or Storage operation fails."""


class SupabaseStore:
    def __init__(self, supabase_url: str, service_role_key: str) -> None:
        self.base_url = supabase_url.rstrip("/")
        self.service_role_key = service_role_key
        self._headers = {
            "apikey": self.service_role_key,
            "Authorization": f"Bearer {self.service_role_key}",
            "Content-Type": "application/json",
        }

    def _rest_url(self, table: str) -> str:
        return f"{self.base_url}/rest/v1/{table}"

    def _storage_url(self, path: str) -> str:
        return f"{self.base_url}/storage/v1/{path.lstrip('/')}"

    def get_active_membership(self, user_id: str) -> dict[str, Any] | None:
        with httpx.Client(timeout=10.0) as c:
            r = c.get(
                self._rest_url("memberships"),
                headers=self._headers,
                params={"user_id": f"eq.{user_id}", "status": "eq.active", "select": "org_id,user_id,role,status"},
            )
            r.raise_for_status()
            rows = r.json()
            return rows[0] if rows else None

    def list_assets(self, org_id: str) -> list[dict[str, Any]]:
        with httpx.Client(timeout=10.0) as c:
            r = c.get(
                self._rest_url("assets"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "order": "created_at.desc"},
            )
            r.raise_for_status()
            return r.json()

    def get_asset(self, org_id: str, asset_id: str) -> dict[str, Any] | None:
        with httpx.Client(timeout=10.0) as c:
            r = c.get(
                self._rest_url("assets"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "id": f"eq.{asset_id}"},
            )
            r.raise_for_status()
            rows = r.json()
            return rows[0] if rows else None

    def create_asset(
        self,
        org_id: str,
        label: str,
        adapter_type: str = "openplc_v4",
        runtime_version: str = "v4.4.0",
    ) -> dict[str, Any]:
        payload = {
            "org_id": org_id,
            "label": label,
            "adapter_type": adapter_type,
            "runtime_version": runtime_version,
            "status": "registered",
        }
        with httpx.Client(timeout=10.0) as c:
            r = c.post(
                self._rest_url("assets"),
                headers={**self._headers, "Prefer": "return=representation"},
                json=payload,
            )
            if r.status_code >= 400:
                raise SupabaseStoreError(f"Asset creation failed ({r.status_code}): {r.text[:200]}")
            return r.json()[0]

    def ensure_trusted_key(self, key_id: str, public_key_b64: str, purpose: str = "artifact_manifest") -> None:
        with httpx.Client(timeout=10.0) as c:
            r = c.get(
                self._rest_url("trusted_keys"),
                headers=self._headers,
                params={"key_id": f"eq.{key_id}"},
            )
            r.raise_for_status()
            if not r.json():
                ins = c.post(
                    self._rest_url("trusted_keys"),
                    headers=self._headers,
                    json={"key_id": key_id, "public_key_b64": public_key_b64, "purpose": purpose},
                )
                ins.raise_for_status()

    def upload_private_object(self, object_key: str, raw_bytes: bytes) -> None:
        headers = {
            "apikey": self.service_role_key,
            "Authorization": f"Bearer {self.service_role_key}",
            "Content-Type": "application/zip",
            "x-upsert": "false",
        }
        with httpx.Client(timeout=20.0) as c:
            r = c.post(
                self._storage_url(f"object/recovery-artifacts/{object_key}"),
                headers=headers,
                content=raw_bytes,
            )
            if r.status_code >= 400:
                raise SupabaseStoreError(f"Private storage upload failed ({r.status_code}): {r.text[:200]}")

    def download_private_object(self, object_key: str) -> bytes:
        headers = {
            "apikey": self.service_role_key,
            "Authorization": f"Bearer {self.service_role_key}",
        }
        with httpx.Client(timeout=20.0) as c:
            r = c.get(self._storage_url(f"object/recovery-artifacts/{object_key}"), headers=headers)
            if r.status_code >= 400:
                raise SupabaseStoreError(f"Private storage download failed ({r.status_code}).")
            return r.content

    def insert_artifact_and_manifest(
        self,
        artifact_row: dict[str, Any],
        manifest_row: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        with httpx.Client(timeout=10.0) as c:
            ra = c.post(
                self._rest_url("artifacts"),
                headers={**self._headers, "Prefer": "return=representation"},
                json=artifact_row,
            )
            if ra.status_code >= 400:
                raise SupabaseStoreError(f"Artifact insert failed ({ra.status_code}): {ra.text[:200]}")
            created_art = ra.json()[0]

            rm = c.post(
                self._rest_url("artifact_manifests"),
                headers={**self._headers, "Prefer": "return=representation"},
                json=manifest_row,
            )
            if rm.status_code >= 400:
                raise SupabaseStoreError(f"Manifest insert failed ({rm.status_code}): {rm.text[:200]}")
            created_man = rm.json()[0]
            return created_art, created_man

    def list_artifacts(self, org_id: str, asset_id: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, str] = {"org_id": f"eq.{org_id}", "order": "created_at.desc"}
        if asset_id:
            params["asset_id"] = f"eq.{asset_id}"
        with httpx.Client(timeout=10.0) as c:
            r = c.get(self._rest_url("artifacts"), headers=self._headers, params=params)
            r.raise_for_status()
            return r.json()

    def get_artifact(self, org_id: str, artifact_id: str) -> dict[str, Any] | None:
        with httpx.Client(timeout=10.0) as c:
            r = c.get(
                self._rest_url("artifacts"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "id": f"eq.{artifact_id}"},
            )
            r.raise_for_status()
            rows = r.json()
            return rows[0] if rows else None

    def get_manifest_for_artifact(self, org_id: str, artifact_id: str) -> dict[str, Any] | None:
        with httpx.Client(timeout=10.0) as c:
            r = c.get(
                self._rest_url("artifact_manifests"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "artifact_id": f"eq.{artifact_id}", "order": "created_at.desc"},
            )
            r.raise_for_status()
            rows = r.json()
            return rows[0] if rows else None

    def record_approval_and_promote_baseline(
        self,
        org_id: str,
        artifact_id: str,
        asset_id: str,
        manifest_id: str,
        actor_id: str,
        action: str,
        rationale: str,
        promote_baseline: bool,
    ) -> dict[str, Any]:
        new_state = "approved" if action == "approved" else "rejected"
        with httpx.Client(timeout=10.0) as c:
            # 1. Insert append-only approval record
            r_app = c.post(
                self._rest_url("approvals"),
                headers={**self._headers, "Prefer": "return=representation"},
                json={
                    "org_id": org_id,
                    "artifact_id": artifact_id,
                    "actor_id": actor_id,
                    "action": action,
                    "rationale": rationale,
                },
            )
            r_app.raise_for_status()
            approval = r_app.json()[0]

            # 2. Update artifact state
            r_upd = c.patch(
                self._rest_url("artifacts"),
                headers={**self._headers, "Prefer": "return=representation"},
                params={"org_id": f"eq.{org_id}", "id": f"eq.{artifact_id}"},
                json={"state": new_state},
            )
            r_upd.raise_for_status()

            baseline = None
            if action == "approved" and promote_baseline:
                # Supersede any existing active baseline for this asset
                c.patch(
                    self._rest_url("baselines"),
                    headers=self._headers,
                    params={"org_id": f"eq.{org_id}", "asset_id": f"eq.{asset_id}", "status": "eq.active"},
                    json={"status": "superseded"},
                ).raise_for_status()

                r_base = c.post(
                    self._rest_url("baselines"),
                    headers={**self._headers, "Prefer": "return=representation"},
                    json={
                        "org_id": org_id,
                        "asset_id": asset_id,
                        "artifact_id": artifact_id,
                        "manifest_id": manifest_id,
                        "status": "active",
                        "approved_by": actor_id,
                    },
                )
                r_base.raise_for_status()
                baseline = r_base.json()[0]

            return {"approval": approval, "artifact": r_upd.json()[0], "baseline": baseline}

    def list_baselines(self, org_id: str, asset_id: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, str] = {"org_id": f"eq.{org_id}", "order": "approved_at.desc"}
        if asset_id:
            params["asset_id"] = f"eq.{asset_id}"
        with httpx.Client(timeout=10.0) as c:
            r = c.get(self._rest_url("baselines"), headers=self._headers, params=params)
            r.raise_for_status()
            return r.json()

    def append_audit_event(
        self,
        org_id: str,
        actor_id: str | None,
        action: str,
        resource_type: str,
        resource_id: str,
        outcome: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        corr_id = str(uuid.uuid4())
        clean_meta = metadata or {}
        with httpx.Client(timeout=10.0) as c:
            # Fetch latest event hash for org chain
            r_prev = c.get(
                self._rest_url("audit_events"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "order": "seq.desc", "limit": "1", "select": "event_hash"},
            )
            prev_hash = r_prev.json()[0]["event_hash"] if (r_prev.status_code == 200 and r_prev.json()) else None

            event_payload = {
                "org_id": org_id,
                "actor_id": actor_id,
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "outcome": outcome,
                "correlation_id": corr_id,
                "metadata_json": clean_meta,
                "prev_hash": prev_hash,
            }
            event_hash = sha256_hex(canonical_json_bytes(event_payload))
            event_payload["event_hash"] = event_hash

            r_ins = c.post(
                self._rest_url("audit_events"),
                headers={**self._headers, "Prefer": "return=representation"},
                json=event_payload,
            )
            r_ins.raise_for_status()
            return r_ins.json()[0]

    def list_audit_events(self, org_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with httpx.Client(timeout=10.0) as c:
            r = c.get(
                self._rest_url("audit_events"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "order": "created_at.desc", "limit": str(limit)},
            )
            r.raise_for_status()
            return r.json()

    def persist_validation_run_and_report(
        self,
        run_row: dict[str, Any],
        report_row: dict[str, Any],
    ) -> dict[str, Any]:
        with httpx.Client(timeout=15.0) as c:
            r = c.post(
                f"{self.base_url}/rest/v1/rpc/persist_validation_run_and_report_tx",
                headers=self._headers,
                json={"p_run": run_row, "p_report": report_row},
            )
            if r.status_code >= 400:
                raise SupabaseStoreError(f"Transactional run/report persist failed ({r.status_code}): {r.text[:200]}")
            return r.json()

    def list_validation_runs(self, org_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with httpx.Client(timeout=10.0) as c:
            rr = c.get(
                self._rest_url("validation_runs"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "order": "started_at.desc", "limit": str(limit)},
            )
            rr.raise_for_status()
            runs = rr.json()
            rd = c.get(
                self._rest_url("recovery_decisions"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}"},
            )
            rd.raise_for_status()
            dec_by_run = {d["run_id"]: d for d in rd.json()}
            for r in runs:
                r["recovery_decision"] = dec_by_run.get(r["id"])
            return runs

    def get_organization_by_slug(self, slug: str) -> dict[str, Any] | None:
        with httpx.Client(timeout=10.0) as c:
            r = c.get(self._rest_url("organizations"), headers=self._headers, params={"slug": f"eq.{slug}"})
            r.raise_for_status()
            rows = r.json()
            return rows[0] if rows else None

    def onboard_new_private_org(
        self,
        user_id: str,
        full_name: str,
        designation: str,
        industry_sector: str,
        org_name: str,
        org_slug: str,
    ) -> dict[str, Any]:
        with httpx.Client(timeout=15.0) as c:
            r = c.post(
                f"{self.base_url}/rest/v1/rpc/onboard_private_org_tx",
                headers=self._headers,
                json={
                    "p_user_id": user_id,
                    "p_full_name": full_name,
                    "p_designation": designation,
                    "p_industry_sector": industry_sector,
                    "p_org_name": org_name,
                    "p_org_slug": org_slug,
                },
            )
            if r.status_code >= 400:
                raise SupabaseStoreError(f"Organization onboarding failed ({r.status_code}): {r.text[:200]}")
            res = r.json()
            org = res["organization"]
            mem = res["membership"]
            return {
                "org_id": org["id"],
                "org_name": org["name"],
                "org_slug": org["slug"],
                "role": mem["role"],
                "organization": org,
                "membership": mem,
                "idempotent": bool(res.get("idempotent", False)),
            }

    def get_onboarding_status(self, user_id: str) -> dict[str, Any]:
        membership = self.get_active_membership(user_id)
        with httpx.Client(timeout=10.0) as c:
            rp = c.get(
                self._rest_url("user_profiles"),
                headers=self._headers,
                params={"user_id": f"eq.{user_id}"},
            )
            rp.raise_for_status()
            profiles = rp.json()

            rr = c.get(
                self._rest_url("org_access_requests"),
                headers=self._headers,
                params={"user_id": f"eq.{user_id}", "order": "created_at.desc"},
            )
            rr.raise_for_status()
            reqs = rr.json()
            for req in reqs:
                ro = c.get(
                    self._rest_url("organizations"),
                    headers=self._headers,
                    params={"id": f"eq.{req['org_id']}", "select": "id,name,slug"},
                )
                if ro.status_code == 200 and ro.json():
                    req["organization"] = ro.json()[0]
        return {
            "has_membership": membership is not None,
            "membership": membership,
            "profile": profiles[0] if profiles else None,
            "access_requests": reqs,
        }

    def list_org_access_requests(self, org_id: str) -> list[dict[str, Any]]:
        with httpx.Client(timeout=10.0) as c:
            r = c.get(
                self._rest_url("org_access_requests"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "order": "created_at.desc"},
            )
            r.raise_for_status()
            rows = r.json()
            for row in rows:
                rp = c.get(
                    self._rest_url("user_profiles"),
                    headers=self._headers,
                    params={"user_id": f"eq.{row['user_id']}"},
                )
                if rp.status_code == 200 and rp.json():
                    row["profile"] = rp.json()[0]
            return rows

    def review_org_access_request(
        self,
        org_id: str,
        request_id: str,
        reviewer_id: str,
        decision: str,
        assigned_role: str,
        rationale: str,
    ) -> dict[str, Any]:
        with httpx.Client(timeout=15.0) as c:
            r = c.post(
                f"{self.base_url}/rest/v1/rpc/review_org_access_request_tx",
                headers=self._headers,
                json={
                    "p_org_id": org_id,
                    "p_request_id": request_id,
                    "p_reviewer_id": reviewer_id,
                    "p_decision": decision,
                    "p_assigned_role": assigned_role,
                    "p_rationale": rationale,
                },
            )
            if r.status_code >= 400:
                raise SupabaseStoreError(f"Access request review failed ({r.status_code}): {r.text[:200]}")
            return r.json()

    def invite_org_member(self, org_id: str, email: str, role: str) -> dict[str, Any]:
        if role not in ("engineer", "reviewer", "approver"):
            raise SupabaseStoreError("Invited role must be engineer, reviewer, or approver.")
        target_user_id: str | None = None
        invited_via_email = False
        with httpx.Client(timeout=15.0) as c:
            rl = c.get(f"{self.base_url}/auth/v1/admin/users", headers=self._headers, params={"per_page": "200"})
            if rl.status_code < 400:
                for u in rl.json().get("users", []):
                    if str(u.get("email", "")).lower() == email.lower():
                        target_user_id = str(u["id"])
                        break
            if target_user_id is None:
                ri = c.post(
                    f"{self.base_url}/auth/v1/invite",
                    headers=self._headers,
                    json={"email": email},
                )
                if ri.status_code >= 400:
                    raise SupabaseStoreError(f"User invitation failed ({ri.status_code}): {ri.text[:160]}")
                target_user_id = str(ri.json()["id"])
                invited_via_email = True

            rm = c.post(
                self._rest_url("memberships"),
                headers={**self._headers, "Prefer": "resolution=merge-duplicates,return=representation"},
                json={"org_id": org_id, "user_id": target_user_id, "role": role, "status": "active"},
            )
            if rm.status_code >= 400:
                raise SupabaseStoreError(f"Membership provisioning failed ({rm.status_code}): {rm.text[:160]}")
            return {
                "membership": rm.json()[0],
                "email": email,
                "invited_via_email": invited_via_email,
            }

    def request_existing_org_access(
        self,
        user_id: str,
        full_name: str,
        designation: str,
        industry_sector: str,
        org_slug: str,
    ) -> dict[str, Any]:
        org = self.get_organization_by_slug(org_slug)
        if org is None:
            raise SupabaseStoreError(f"Organization '{org_slug}' not found.")
        with httpx.Client(timeout=10.0) as c:
            c.post(
                self._rest_url("user_profiles"),
                headers={**self._headers, "Prefer": "resolution=merge-duplicates"},
                json={
                    "user_id": user_id,
                    "full_name": full_name,
                    "designation": designation,
                    "industry_sector": industry_sector,
                },
            ).raise_for_status()
            rr = c.post(
                self._rest_url("org_access_requests"),
                headers={**self._headers, "Prefer": "return=representation"},
                json={"org_id": org["id"], "user_id": user_id, "requested_role": "engineer", "status": "pending"},
            )
            if rr.status_code >= 400:
                raise SupabaseStoreError(f"Access request failed ({rr.status_code}): {rr.text[:160]}")
            return rr.json()[0]

    def get_validation_run_and_report(self, org_id: str, run_id: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        with httpx.Client(timeout=10.0) as c:
            rr = c.get(
                self._rest_url("validation_runs"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "id": f"eq.{run_id}"},
            )
            rr.raise_for_status()
            runs = rr.json()
            if not runs:
                return None, None
            rp = c.get(
                self._rest_url("reports"),
                headers=self._headers,
                params={"org_id": f"eq.{org_id}", "run_id": f"eq.{run_id}"},
            )
            rp.raise_for_status()
            reports = rp.json()
            return runs[0], (reports[0] if reports else None)

    def record_human_recovery_decision(
        self,
        org_id: str,
        run_id: str,
        reviewer_id: str,
        decision: str,
        rationale: str,
    ) -> dict[str, Any]:
        with httpx.Client(timeout=10.0) as c:
            r = c.post(
                self._rest_url("recovery_decisions"),
                headers={**self._headers, "Prefer": "return=representation"},
                json={
                    "org_id": org_id,
                    "run_id": run_id,
                    "reviewer_id": reviewer_id,
                    "decision": decision,
                    "rationale": rationale,
                },
            )
            if r.status_code >= 400:
                raise SupabaseStoreError(f"Recovery decision insert failed ({r.status_code}): {r.text[:200]}")
            return r.json()[0]


@lru_cache(maxsize=1)
def get_supabase_store() -> SupabaseStore:
    s = get_settings()
    if not s.supabase_url.strip() or not s.supabase_service_role_key.strip():
        raise SupabaseStoreError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured.")
    return SupabaseStore(s.supabase_url, s.supabase_service_role_key)

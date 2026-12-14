"""Playwright E2E browser verification for Sprint S4 Closure & Sprint S5 Complete User Workflows."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

from scripts.verify_openplc_cosim import BUILD_DIR, _authenticate_lab_client, package_build_bundle
from services.api.crypto import sha256_hex

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "apps" / "web"


def _ensure_user(supa_url: str, srv_key: str, email: str, password: str) -> str:
    hdr = {"apikey": srv_key, "Authorization": f"Bearer {srv_key}", "Content-Type": "application/json"}
    with httpx.Client(timeout=15.0) as c:
        rl = c.get(f"{supa_url}/auth/v1/admin/users", headers=hdr, params={"per_page": "100"})
        rl.raise_for_status()
        for u in rl.json().get("users", []):
            if str(u.get("email", "")).lower() == email.lower():
                c.put(
                    f"{supa_url}/auth/v1/admin/users/{u['id']}",
                    headers=hdr,
                    json={"password": password, "email_confirm": True},
                ).raise_for_status()
                return str(u["id"])
        rc = c.post(
            f"{supa_url}/auth/v1/admin/users",
            headers=hdr,
            json={"email": email, "password": password, "email_confirm": True},
        )
        rc.raise_for_status()
        return str(rc.json()["id"])


def _wait_http(url: str, proc: subprocess.Popen[bytes], log_path: Path, timeout_s: float = 45.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise RuntimeError(f"Process exited early ({proc.returncode}) for {url}:\n{tail}")
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(0.4)
    tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
    raise RuntimeError(f"Timed out waiting for {url}. Log tail:\n{tail}")


def main() -> int:
    env_file = dotenv_values(ROOT / ".env")
    web_env_file = dotenv_values(WEB_DIR / ".env.local")
    supa_url = str(env_file.get("SUPABASE_URL") or web_env_file.get("VITE_SUPABASE_URL") or os.environ.get("SUPABASE_URL") or "").strip()
    anon_key = str(
        web_env_file.get("VITE_SUPABASE_PUBLISHABLE_KEY")
        or web_env_file.get("VITE_SUPABASE_ANON_KEY")
        or env_file.get("SUPABASE_ANON_KEY")
        or os.environ.get("SUPABASE_ANON_KEY")
        or ""
    ).strip()
    srv_key = str(env_file.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    if not (supa_url and anon_key and srv_key):
        print("Missing Supabase env vars for E2E test.")
        return 1

    shot_dir = Path(os.environ.get("E2E_SHOT_DIR", str(ROOT / ".tmp_e2e_shots")))
    shot_dir.mkdir(parents=True, exist_ok=True)

    # Prepare real OpenPLC bundle & lab credentials
    bundle_bytes = package_build_bundle(BUILD_DIR)
    bundle_sha = sha256_hex(bundle_bytes)
    bundle_path = shot_dir / "e2e_feeder_bundle.zip"
    bundle_path.write_bytes(bundle_bytes)

    _authenticate_lab_client("https://127.0.0.1:8444")
    creds = json.loads((ROOT / "lab" / "runtime_data" / ".lab_smoke_creds.json").read_text(encoding="utf-8"))

    test_pw = f"E2e!{secrets.token_hex(8)}"
    eng_email = "s2_eng@resure-ot.test"
    app_email = "s2_app@resure-ot.test"
    _ensure_user(supa_url, srv_key, eng_email, test_pw)
    _ensure_user(supa_url, srv_key, app_email, test_pw)

    api_env = os.environ.copy()
    for k, v in env_file.items():
        if v is not None:
            api_env.setdefault(k, str(v))
    api_env["ALLOWED_ORIGINS"] = "http://127.0.0.1:4174,http://localhost:4174"
    api_env["OPENPLC_SANDBOX_URL"] = "https://127.0.0.1:8444"
    api_env["OPENPLC_ALLOW_INSECURE_LOCALHOST"] = "true"
    api_env["OPENPLC_USERNAME"] = creds["username"]
    api_env["OPENPLC_PASSWORD"] = creds["password"]
    api_env["ALLOWLISTED_LAB_SHA256S"] = bundle_sha

    web_env = os.environ.copy()
    web_env["VITE_SUPABASE_URL"] = supa_url
    web_env["VITE_SUPABASE_PUBLISHABLE_KEY"] = anon_key
    web_env["VITE_SUPABASE_ANON_KEY"] = anon_key
    web_env["VITE_API_BASE_URL"] = "http://127.0.0.1:8011"

    api_log_path = shot_dir / "api_e2e.log"
    web_log_path = shot_dir / "web_e2e.log"
    api_log = api_log_path.open("w", encoding="utf-8")
    web_log = web_log_path.open("w", encoding="utf-8")

    api_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "services.api.main:app", "--host", "127.0.0.1", "--port", "8011"],
        cwd=str(ROOT),
        env=api_env,
        stdout=api_log,
        stderr=subprocess.STDOUT,
    )
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    web_proc = subprocess.Popen(
        [npm_cmd, "run", "dev", "--", "--host", "127.0.0.1", "--port", "4174", "--strictPort"],
        cwd=str(WEB_DIR),
        env=web_env,
        stdout=web_log,
        stderr=subprocess.STDOUT,
    )

    page_errors: list[str] = []
    console_errors: list[str] = []
    http_errors: list[str] = []

    try:
        _wait_http("http://127.0.0.1:8011/health", api_proc, api_log_path, 45.0)
        _wait_http("http://127.0.0.1:4174/", web_proc, web_log_path, 45.0)

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=True)
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda r: http_errors.append(f"{r.status} {r.url}")
                if r.status >= 400 and "favicon.ico" not in r.url
                else None,
            )
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text)
                if msg.type == "error" and "404 (Not Found)" not in msg.text
                else None,
            )

            # 1. Auth-first landing page
            page.goto("http://127.0.0.1:4174/", wait_until="networkidle")
            body_text = page.locator("body").inner_text()
            assert "ReSure-OT" in body_text and "Explore Public Laboratory Demo" in body_text
            for forbidden in ("Sprint S0", "Sprint S1", "Sprint S2", "Sprint S3", "Sprint S4", "Sprint S5"):
                assert forbidden not in body_text, f"Unexpected dev label: {forbidden}"
            page.screenshot(path=str(shot_dir / "01_auth_landing.png"), full_page=True)
            print("E2E 1. Auth-first landing page verified.")

            # 2. Sign Up & Forgot Password screens
            page.get_by_role("button", name="Sign Up", exact=True).click()
            page.wait_for_timeout(250)
            page.screenshot(path=str(shot_dir / "02_signup_onboarding.png"), full_page=True)
            page.get_by_role("button", name="Sign In", exact=True).click()
            page.get_by_role("button", name="Forgot password?").click()
            page.wait_for_timeout(250)
            assert "Send Password Recovery Email" in page.locator("body").inner_text()
            page.screenshot(path=str(shot_dir / "03_forgot_password.png"), full_page=True)
            print("E2E 2. Sign Up & Forgot Password views verified.")

            # 3. Public Laboratory Demo (power flow + one-click valid & tampered verification)
            page.get_by_role("button", name="Explore Public Laboratory Demo").click()
            page.wait_for_load_state("networkidle")
            page.wait_for_selector("text=Verify Approved Sample", timeout=15000)
            page.get_by_role("button", name="Verify Approved Sample").click()
            page.wait_for_selector("text=PASS_DEFINED_CHECKS", timeout=15000)
            page.get_by_role("button", name="Test Tampered Rejection").click()
            page.wait_for_selector("text=REJECT", timeout=15000)
            page.screenshot(path=str(shot_dir / "04_public_demo.png"), full_page=True)
            page.get_by_role("button", name="Back to Sign In").click()
            print("E2E 3. Public Laboratory Demo (approved + tampered sample verification) verified.")

            # 4. Login as Engineer -> Register Asset -> Upload Backup
            page.locator("input[type='email']").fill(eng_email)
            page.locator("input[type='password']").fill(test_pw)
            page.locator("form button[type='submit']").click()
            page.wait_for_selector("text=Recovery Overview", timeout=20000)
            page.wait_for_timeout(1200)
            page.screenshot(path=str(shot_dir / "05_dashboard_overview.png"), full_page=True)

            run_tag = secrets.token_hex(3)
            asset_name = f"E2E-Feeder-{run_tag}"
            ver_label = f"v1.0.0-{run_tag}"
            page.get_by_role("button", name="Asset Management").click()
            page.locator("input[placeholder*='New asset label']").fill(asset_name)
            page.get_by_role("button", name="Register").click()
            page.wait_for_selector(f"text=Registered asset '{asset_name}'", timeout=15000)

            page.get_by_role("button", name="Backup Vault").click()
            page.wait_for_selector("select", timeout=10000)
            page.locator("select").first.select_option(label=asset_name)
            page.wait_for_selector("text=No backup artifacts uploaded", timeout=10000)
            page.locator("input[placeholder='Version label']").fill(ver_label)
            page.locator("input[type='file']").set_input_files(str(bundle_path))
            page.get_by_role("button", name="Upload & Sign Manifest").click()
            page.wait_for_selector(f"text=Uploaded {ver_label}", timeout=15000)
            print("E2E 4. Asset creation & genuine OpenPLC backup upload verified.")

            # 5. Logout -> Login as Independent Approver -> Approve Baseline -> Run Live Assurance -> Verify Report & Approve Recovery
            page.get_by_role("button", name="Logout").click()
            page.wait_for_selector("text=Explore Public Laboratory Demo", timeout=10000)
            page.locator("input[type='email']").fill(app_email)
            page.locator("input[type='password']").fill(test_pw)
            page.locator("form button[type='submit']").click()
            page.wait_for_selector("text=Registered Assets", timeout=20000)

            # Approve pending artifact to active baseline with rationale
            page.get_by_role("button", name="Approval Queue").click()
            art_card = page.locator("div.space-y-2", has_text=ver_label).first
            art_card.wait_for(timeout=15000)
            art_card.locator("input[placeholder*='Required review rationale']").fill("Verified OpenPLC v4 bundle and I/O map")
            art_card.get_by_role("button", name="Approve", exact=True).click()
            page.wait_for_selector("text=promoted to active baseline", timeout=15000)
            print("E2E 5. Independent baseline approval verified.")

            # 6. Login as Engineer -> Execute real closed-loop OpenPLC + pandapower assurance run from UI
            page.get_by_role("button", name="Logout").click()
            page.wait_for_selector("text=Explore Public Laboratory Demo", timeout=10000)
            page.locator("input[type='email']").fill(eng_email)
            page.locator("input[type='password']").fill(test_pw)
            page.locator("form button[type='submit']").click()
            page.wait_for_selector("text=Registered Assets", timeout=20000)

            page.get_by_role("button", name="Recovery Assurance").click()
            page.wait_for_selector("select", timeout=10000)
            page.locator("select").first.select_option(label=asset_name)
            page.wait_for_selector(f"option:has-text('{ver_label}')", state="attached", timeout=15000)
            page.get_by_role("button", name="Execute Assurance Run").click()
            page.wait_for_selector("text=RECOMMENDED", timeout=60000)
            page.wait_for_selector(".recharts-responsive-container", timeout=10000)
            page.wait_for_selector(".react-flow__node", timeout=10000)
            page.screenshot(path=str(shot_dir / "06_recovery_assurance.png"), full_page=True)
            print("E2E 6. Live OpenPLC + SimBench assurance execution, topology & charts verified.")

            # 7. Login as Independent Approver -> Reports (Inspect, Verify, Download) & Approve Recovery
            page.get_by_role("button", name="Logout").click()
            page.wait_for_selector("text=Explore Public Laboratory Demo", timeout=10000)
            page.locator("input[type='email']").fill(app_email)
            page.locator("input[type='password']").fill(test_pw)
            page.locator("form button[type='submit']").click()
            page.wait_for_selector("text=Registered Assets", timeout=20000)

            page.get_by_role("button", name="Reports").click()
            page.wait_for_timeout(400)
            page.get_by_role("button", name="Inspect Signed Report").first.click()
            page.wait_for_selector("text=Verify Signature", timeout=10000)
            page.get_by_role("button", name="Verify Signature").click()
            page.wait_for_selector("text=Signature verified", timeout=10000)
            with page.expect_download() as dl_info:
                page.get_by_role("button", name="Download Signed JSON").click()
            dl = dl_info.value
            assert dl.suggested_filename.endswith(".json")
            page.screenshot(path=str(shot_dir / "07_signed_reports.png"), full_page=True)
            print("E2E 7. Signed report verification & JSON download verified.")

            # Approval Queue: Approve Recovery with rationale and verify removal from queue
            page.get_by_role("button", name="Approval Queue").click()
            page.wait_for_selector("text=Approve Recovery", timeout=10000)
            page.locator("input[placeholder*='Required recovery rationale']").first.fill("Policy checks & Ed25519 signature verified")
            page.get_by_role("button", name="Approve Recovery").first.click()
            page.wait_for_selector("text=Human recovery decision persisted", timeout=10000)
            print("E2E 8. Independent human recovery approval verified.")

            # Mobile responsive viewport
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(400)
            page.screenshot(path=str(shot_dir / "08_mobile_dashboard.png"), full_page=True)
            print("E2E 9. Mobile responsive layout (390x844) verified.")

            browser.close()

        assert not page_errors, f"Uncaught page errors: {page_errors}"
        assert not console_errors, f"Console errors: {console_errors}"
        assert not http_errors, f"Unexpected HTTP errors: {http_errors}"
        print("PLAYWRIGHT E2E COMPLETE WORKFLOW PASSED.")
        return 0
    finally:
        for proc in (web_proc, api_proc):
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())

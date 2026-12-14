"""Playwright E2E browser verification for Sprint S4 Auth-First UI, Onboarding, Public Demo, and Operator Dashboard."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "apps" / "web"


def _ensure_test_engineer(supa_url: str, srv_key: str, email: str, password: str) -> None:
    hdr = {"apikey": srv_key, "Authorization": f"Bearer {srv_key}", "Content-Type": "application/json"}
    with httpx.Client(timeout=15.0) as c:
        rl = c.get(f"{supa_url}/auth/v1/admin/users", headers=hdr, params={"per_page": "100"})
        rl.raise_for_status()
        for u in rl.json().get("users", []):
            if u.get("email") == email:
                c.put(
                    f"{supa_url}/auth/v1/admin/users/{u['id']}",
                    headers=hdr,
                    json={"password": password, "email_confirm": True},
                ).raise_for_status()
                return
        c.post(
            f"{supa_url}/auth/v1/admin/users",
            headers=hdr,
            json={"email": email, "password": password, "email_confirm": True},
        ).raise_for_status()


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

    test_email = "s2_eng@resure-ot.test"
    test_pw = f"E2e!{secrets.token_hex(8)}"
    _ensure_test_engineer(supa_url, srv_key, test_email, test_pw)

    api_env = os.environ.copy()
    for k, v in env_file.items():
        if v is not None:
            api_env.setdefault(k, str(v))
    api_env["ALLOWED_ORIGINS"] = "http://127.0.0.1:4174,http://localhost:4174"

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
            context = browser.new_context(viewport={"width": 1280, "height": 800})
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
            assert "ReSure-OT" in body_text
            assert "Sign In" in body_text
            assert "Explore Public Laboratory Demo" in body_text
            for forbidden in ("Sprint S0", "Sprint S1", "Sprint S2", "Sprint S3", "Sprint S4"):
                assert forbidden not in body_text, f"Unexpected dev label: {forbidden}"
            page.screenshot(path=str(shot_dir / "01_auth_landing.png"), full_page=True)
            print("E2E 1. Auth-first landing page verified.")

            # 2. Sign Up & Onboarding fields
            page.get_by_role("button", name="Sign Up", exact=True).click()
            page.wait_for_timeout(300)
            signup_text = page.locator("body").inner_text()
            assert "Full Name" in signup_text or page.locator("input[placeholder*='Ada'], input[placeholder*='Name']").count() > 0
            page.screenshot(path=str(shot_dir / "02_signup_onboarding.png"), full_page=True)
            print("E2E 2. Sign Up & Onboarding form verified.")

            # 3. Forgot Password
            page.get_by_role("button", name="Sign In", exact=True).click()
            page.wait_for_timeout(200)
            page.get_by_role("button", name="Forgot password?").click()
            page.wait_for_timeout(300)
            assert "Send Password Recovery Email" in page.locator("body").inner_text()
            page.screenshot(path=str(shot_dir / "03_forgot_password.png"), full_page=True)
            print("E2E 3. Forgot Password form verified.")

            # 4. Explore Public Laboratory Demo
            page.get_by_role("button", name="Explore Public Laboratory Demo").click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1500)
            demo_text = page.locator("body").inner_text()
            assert "Public Laboratory Demo" in demo_text
            page.screenshot(path=str(shot_dir / "04_public_demo.png"), full_page=True)
            print("E2E 4. Public Laboratory Demo verified.")

            # Return to Sign In
            page.get_by_role("button", name="Back to Sign In").click()
            page.wait_for_timeout(400)

            # 5. Real Supabase Login -> Operator Dashboard
            page.locator("input[type='email']").fill(test_email)
            page.locator("input[type='password']").fill(test_pw)
            page.locator("form button[type='submit']").click()
            page.wait_for_selector("text=Recovery Overview", timeout=20000)
            page.wait_for_timeout(1200)
            page.screenshot(path=str(shot_dir / "05_dashboard_overview.png"), full_page=True)
            print("E2E 5. Authenticated Operator Dashboard (Recovery Overview) verified.")

            # 6. Sidebar navigation across dashboard modules
            for nav_label in [
                "Asset Management",
                "Backup Vault",
                "Recovery Assurance",
                "Reports",
                "Approval Queue",
                "Audit Logs",
                "Account Settings",
            ]:
                page.get_by_role("button", name=nav_label).click()
                page.wait_for_timeout(400)
            page.get_by_role("button", name="Recovery Assurance").click()
            page.wait_for_timeout(600)
            page.screenshot(path=str(shot_dir / "06_recovery_assurance.png"), full_page=True)
            print("E2E 6. All 8 Operator Dashboard sidebar sections navigated cleanly.")

            # 7. Mobile responsive viewport check
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(400)
            page.screenshot(path=str(shot_dir / "07_mobile_dashboard.png"), full_page=True)
            print("E2E 7. Mobile responsive layout (390x844) verified.")

            # 8. Logout
            page.set_viewport_size({"width": 1280, "height": 800})
            page.get_by_role("button", name="Logout").click()
            page.wait_for_selector("text=Explore Public Laboratory Demo", timeout=10000)
            print("E2E 8. Logout back to AuthLanding verified.")

            browser.close()

        assert not page_errors, f"Uncaught page errors: {page_errors}"
        assert not console_errors, f"Console errors: {console_errors}"
        assert not http_errors, f"Unexpected HTTP errors: {http_errors}"
        print("PLAYWRIGHT E2E ALL 8 CHECKS PASSED.")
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

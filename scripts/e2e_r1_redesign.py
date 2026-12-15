"""Playwright R1 UI/UX Redesign visual & functional verification across 1920x1080, 1440x900, and 390x844."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "apps" / "web"


def _ensure_user(supa_url: str, srv_key: str, email: str, password: str) -> None:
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
                return
        raise RuntimeError(f"User {email} not found")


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
    raise RuntimeError(f"Timed out waiting for {url}")


def _assert_no_overflow_and_light_theme(page: Page, label: str) -> None:
    metrics = page.evaluate(
        """() => ({
            scrollW: document.documentElement.scrollWidth,
            innerW: window.innerWidth,
            bodyBg: getComputedStyle(document.body).backgroundColor
        })"""
    )
    assert metrics["scrollW"] <= metrics["innerW"] + 2, (
        f"Horizontal overflow at {label}: scrollWidth={metrics['scrollW']} > innerWidth={metrics['innerW']}"
    )
    assert metrics["bodyBg"] in ("rgb(255, 255, 255)", "rgb(245, 247, 250)"), (
        f"Unexpected body background at {label}: {metrics['bodyBg']}"
    )


def main() -> int:
    env_file = dotenv_values(ROOT / ".env")
    web_env_file = dotenv_values(WEB_DIR / ".env.local")
    supa_url = str(env_file.get("SUPABASE_URL") or web_env_file.get("VITE_SUPABASE_URL") or "").strip()
    anon_key = str(
        web_env_file.get("VITE_SUPABASE_PUBLISHABLE_KEY")
        or web_env_file.get("VITE_SUPABASE_ANON_KEY")
        or ""
    ).strip()
    srv_key = str(env_file.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    if not (supa_url and anon_key and srv_key):
        print("Missing Supabase env vars.")
        return 1

    shot_dir = Path(os.environ.get("R1_SHOT_DIR", str(ROOT / ".tmp_r1_shots")))
    shot_dir.mkdir(parents=True, exist_ok=True)

    app_email = "s2_app@resure-ot.test"
    test_pw = f"R1!{secrets.token_hex(8)}"
    _ensure_user(supa_url, srv_key, app_email, test_pw)

    api_env = os.environ.copy()
    for k, v in env_file.items():
        if v is not None:
            api_env.setdefault(k, str(v))
    api_env["ALLOWED_ORIGINS"] = "http://127.0.0.1:4175,http://localhost:4175"

    web_env = os.environ.copy()
    web_env["VITE_SUPABASE_URL"] = supa_url
    web_env["VITE_SUPABASE_PUBLISHABLE_KEY"] = anon_key
    web_env["VITE_SUPABASE_ANON_KEY"] = anon_key
    web_env["VITE_API_BASE_URL"] = "http://127.0.0.1:8012"

    api_log_path = shot_dir / "api_r1.log"
    web_log_path = shot_dir / "web_r1.log"
    api_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "services.api.main:app", "--host", "127.0.0.1", "--port", "8012"],
        cwd=str(ROOT),
        env=api_env,
        stdout=api_log_path.open("w", encoding="utf-8"),
        stderr=subprocess.STDOUT,
    )
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    web_proc = subprocess.Popen(
        [npm_cmd, "run", "dev", "--", "--host", "127.0.0.1", "--port", "4175", "--strictPort"],
        cwd=str(WEB_DIR),
        env=web_env,
        stdout=web_log_path.open("w", encoding="utf-8"),
        stderr=subprocess.STDOUT,
    )

    page_errors: list[str] = []
    console_errors: list[str] = []
    http_errors: list[str] = []

    try:
        _wait_http("http://127.0.0.1:8012/health", api_proc, api_log_path, 45.0)
        _wait_http("http://127.0.0.1:4175/", web_proc, web_log_path, 45.0)

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            context = browser.new_context(viewport={"width": 1920, "height": 1080})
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

            # 1920x1080 Auth Landing
            page.goto("http://127.0.0.1:4175/", wait_until="networkidle")
            _assert_no_overflow_and_light_theme(page, "auth_1920")
            page.screenshot(path=str(shot_dir / "r1_01_auth_landing_1920.png"), full_page=True)
            print("R1 1. Auth Landing (1920x1080) verified.")

            # 1440x900 Sign Up & Forgot Password
            page.set_viewport_size({"width": 1440, "height": 900})
            page.get_by_role("button", name="Sign Up", exact=True).click()
            page.wait_for_timeout(200)
            _assert_no_overflow_and_light_theme(page, "signup_1440")
            page.screenshot(path=str(shot_dir / "r1_02_signup_1440.png"), full_page=True)

            page.get_by_role("button", name="Sign In", exact=True).click()
            page.get_by_role("button", name="Forgot password?").click()
            page.wait_for_timeout(200)
            _assert_no_overflow_and_light_theme(page, "forgot_1440")
            page.screenshot(path=str(shot_dir / "r1_03_forgot_password_1440.png"), full_page=True)
            print("R1 2. Sign Up & Forgot Password (1440x900) verified.")

            # 1440x900 Public Laboratory Demo (sample verify + power flow)
            page.get_by_role("button", name="Explore Public Laboratory Demo").click()
            page.wait_for_selector("text=Verify Approved Sample", timeout=15000)
            page.get_by_role("button", name="Verify Approved Sample").click()
            page.wait_for_selector("text=PASS_DEFINED_CHECKS", timeout=15000)
            page.get_by_role("button", name="Run Power Flow").click()
            page.wait_for_selector(".react-flow__node", timeout=20000)
            page.wait_for_timeout(400)
            _assert_no_overflow_and_light_theme(page, "public_demo_1440")
            page.screenshot(path=str(shot_dir / "r1_04_public_demo_1440.png"), full_page=True)
            page.get_by_role("button", name="Back to Sign In").click()
            print("R1 3. Public Laboratory Demo (1440x900) verified.")

            # Login as Approver -> Inspect all Dashboard screens
            page.locator("input[type='email']").fill(app_email)
            page.locator("input[type='password']").fill(test_pw)
            page.locator("form button[type='submit']").click()
            page.wait_for_selector("text=Registered Assets", timeout=20000)

            page.set_viewport_size({"width": 1920, "height": 1080})
            page.wait_for_timeout(300)
            _assert_no_overflow_and_light_theme(page, "overview_1920")
            page.screenshot(path=str(shot_dir / "r1_05_overview_1920.png"), full_page=True)

            page.set_viewport_size({"width": 1440, "height": 900})
            for nav_label, shot_name in [
                ("Asset Management", "r1_06_assets_1440.png"),
                ("Backup Vault", "r1_07_vault_1440.png"),
                ("Recovery Assurance", "r1_08_assurance_1440.png"),
                ("Reports", "r1_09_reports_1440.png"),
                ("Approval Queue", "r1_10_approvals_1440.png"),
                ("Audit Logs", "r1_11_audit_1440.png"),
                ("Account Settings", "r1_12_settings_1440.png"),
            ]:
                page.get_by_role("button", name=nav_label).click()
                page.wait_for_timeout(450)
                if nav_label == "Reports":
                    inspect_btns = page.get_by_role("button", name="Inspect Signed Report")
                    if inspect_btns.count() > 0:
                        inspect_btns.first.click()
                        page.wait_for_selector("text=Verify Signature", timeout=10000)
                        page.get_by_role("button", name="Verify Signature").click()
                        page.wait_for_selector("text=/Signature|key_id|Unknown|verified/i", timeout=10000)
                        page.wait_for_timeout(400)
                _assert_no_overflow_and_light_theme(page, nav_label)
                page.screenshot(path=str(shot_dir / shot_name), full_page=True)
            print("R1 4. All 8 Dashboard screens (1920x1080 & 1440x900) verified with zero overflow.")

            # 390x844 Mobile check
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="Open navigation").click()
            page.wait_for_timeout(250)
            page.get_by_role("button", name="Recovery Overview").click()
            page.wait_for_timeout(300)
            _assert_no_overflow_and_light_theme(page, "mobile_390")
            page.screenshot(path=str(shot_dir / "r1_13_mobile_390.png"), full_page=True)
            print("R1 5. Mobile responsive layout (390x844) verified with zero overflow.")

            browser.close()

        assert not page_errors, f"Uncaught page errors: {page_errors}"
        assert not console_errors, f"Console errors: {console_errors}"
        assert not http_errors, f"Unexpected HTTP errors: {http_errors}"
        print("R1 REDESIGN PLAYWRIGHT VERIFICATION PASSED.")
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

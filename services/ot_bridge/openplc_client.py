"""Authenticated REST client for OpenPLC Runtime v4."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx


class OpenPLCBridgeError(RuntimeError):
    """Raised when an OpenPLC Runtime v4 REST operation fails or times out."""


@dataclass(frozen=True)
class CompilationResult:
    status: str
    exit_code: int | None
    logs: list[str]
    elapsed_seconds: float


class OpenPLCRuntimeClient:
    """Bounded HTTPS REST adapter for OpenPLC Runtime v4.4.0."""

    def __init__(
        self,
        base_url: str,
        ca_path: str = "",
        verify_ssl: bool = True,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        parsed = urlparse(self.base_url)
        is_localhost = parsed.hostname in ("127.0.0.1", "localhost", "::1")

        if ca_path.strip():
            self.verify: bool | str = ca_path.strip()
        elif not verify_ssl:
            if not is_localhost:
                raise OpenPLCBridgeError(
                    "Insecure TLS verification (verify_ssl=False) is restricted to localhost development only."
                )
            self.verify = False
        else:
            self.verify = True

        self.timeout_seconds = timeout_seconds
        self._token: str | None = None

    def _client(self) -> httpx.Client:
        return httpx.Client(verify=self.verify, timeout=self.timeout_seconds)

    def _auth_headers(self) -> dict[str, str]:
        if not self._token:
            raise OpenPLCBridgeError("Not authenticated with OpenPLC Runtime v4. Call login() first.")
        return {"Authorization": f"Bearer {self._token}"}

    def get_version(self) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"{self.base_url}/api/version")
            resp.raise_for_status()
            return resp.json()

    def get_capabilities(self) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"{self.base_url}/api/capabilities")
            resp.raise_for_status()
            return resp.json()

    def login(self, username: str, password: str) -> None:
        with self._client() as client:
            resp = client.post(
                f"{self.base_url}/api/login",
                json={"username": username, "password": password},
            )
            if resp.status_code != 200:
                raise OpenPLCBridgeError(f"OpenPLC login failed with HTTP {resp.status_code}.")
            data = resp.json()
            token = data.get("access_token")
            if not token:
                raise OpenPLCBridgeError("OpenPLC login response missing access_token.")
            self._token = str(token)

    def ping(self) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"{self.base_url}/api/ping", headers=self._auth_headers())
            resp.raise_for_status()
            return resp.json()

    def get_status(self) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"{self.base_url}/api/status", headers=self._auth_headers())
            resp.raise_for_status()
            return resp.json()

    def get_compilation_status(self) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"{self.base_url}/api/compilation-status", headers=self._auth_headers())
            resp.raise_for_status()
            return resp.json()

    def start_plc(self) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"{self.base_url}/api/start-plc", headers=self._auth_headers())
            resp.raise_for_status()
            return resp.json()

    def stop_plc(self) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"{self.base_url}/api/stop-plc", headers=self._auth_headers())
            resp.raise_for_status()
            return resp.json()

    def get_runtime_logs(self) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"{self.base_url}/api/runtime-logs", headers=self._auth_headers())
            resp.raise_for_status()
            return resp.json()

    def upload_and_compile(
        self,
        zip_bytes: bytes,
        filename: str = "program.zip",
        poll_timeout_seconds: float = 60.0,
        poll_interval_seconds: float = 1.0,
    ) -> CompilationResult:
        """Upload an authorized OpenPLC v4 bundle ZIP and poll compilation status with bounded timeout."""
        t0 = time.monotonic()
        with self._client() as client:
            resp = client.post(
                f"{self.base_url}/api/upload-file",
                headers=self._auth_headers(),
                files={"file": (filename, zip_bytes, "application/zip")},
            )
            if resp.status_code != 200:
                raise OpenPLCBridgeError(f"OpenPLC upload-file failed with HTTP {resp.status_code}: {resp.text[:200]}")
            upload_data = resp.json()
            if upload_data.get("UploadFileFail"):
                raise OpenPLCBridgeError(f"OpenPLC rejected upload: {upload_data['UploadFileFail']}")

        while (time.monotonic() - t0) < poll_timeout_seconds:
            comp = self.get_compilation_status()
            status = str(comp.get("status", "UNKNOWN"))
            if status in ("SUCCESS", "FAILED"):
                return CompilationResult(
                    status=status,
                    exit_code=comp.get("exit_code"),
                    logs=[str(x) for x in comp.get("logs", [])],
                    elapsed_seconds=round(time.monotonic() - t0, 3),
                )
            time.sleep(poll_interval_seconds)

        raise OpenPLCBridgeError(f"OpenPLC compilation polling timed out after {poll_timeout_seconds}s.")

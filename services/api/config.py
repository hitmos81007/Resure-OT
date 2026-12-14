"""Application settings loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ReSure-OT API"
    app_version: str = "0.1.1"
    environment: str = "development"  # development | test | staging | production

    # CORS: comma-separated list of exact allowed origins
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Signing configuration (Ed25519)
    signing_key_id: str = "resure-ot-lab-key-1"
    signing_private_key_b64: str = ""
    require_persistent_signing_key: bool = False

    # SimBench / execution bounds
    simbench_code: str = "1-LV-rural1--0-sw"
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MiB
    max_json_body_bytes: int = 256 * 1024  # 256 KiB
    max_archive_entries: int = 200
    max_archive_expanded_bytes: int = 50 * 1024 * 1024  # 50 MiB

    # Rate limit & compute concurrency bounds
    rate_limit_requests_per_minute: int = 30
    max_concurrent_solves: int = 2
    solve_timeout_seconds: float = 15.0

    # Demo feature toggle
    demo_enabled: bool = True

    # Supabase Auth, PostgREST & Private Storage
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_issuer: str = ""
    supabase_jwt_audience: str = "authenticated"
    openplc_operational_url: str = ""
    openplc_sandbox_url: str = ""
    openplc_modbus_host: str = "127.0.0.1"
    openplc_modbus_port: int = 503
    openplc_modbus_mw_base: int = 3
    openplc_username: str = ""
    openplc_password: str = ""
    openplc_ca_path: str = ""
    openplc_allow_insecure_localhost: bool = False
    allowlisted_lab_sha256s: str = ""

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def is_hosted_env(self) -> bool:
        return self.environment.lower() in {"production", "staging"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

"""Application settings loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ReSure-OT API"
    app_version: str = "0.1.0"
    environment: str = "development"

    # CORS: comma-separated list of exact allowed origins
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Signing configuration (Ed25519)
    signing_key_id: str = "resure-ot-lab-key-1"
    signing_private_key_b64: str = ""

    # SimBench / execution bounds
    simbench_code: str = "1-LV-rural1--0-sw"
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MiB
    max_archive_entries: int = 200
    max_archive_expanded_bytes: int = 50 * 1024 * 1024  # 50 MiB

    # Optional external services (only probed when configured)
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    openplc_operational_url: str = ""
    openplc_sandbox_url: str = ""
    demo_enabled: bool = True

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    app_origin: str = "http://localhost:5173"
    log_level: str = "INFO"

    database_url: str = (
        "postgresql+psycopg://briefready_app:briefready_app_dev@localhost:5432/briefready"
    )
    database_migration_url: str = (
        "postgresql+psycopg://briefready_owner:briefready_owner_dev@localhost:5432/briefready"
    )
    database_purge_url: str = (
        "postgresql+psycopg://briefready_purge:briefready_purge_dev@localhost:5432/briefready"
    )

    ip_hash_secret: str = ""
    purge_cron_secret: str = ""
    cron_secret: str = ""

    cookie_secure: bool = False
    session_ttl_days: int = 30
    trusted_proxy_ip_header: str = "x-forwarded-for"
    max_body_bytes: int = 65_536  # 64 KB

    ai_mode: Literal["mock", "prototype", "live"] = "mock"
    openrouter_api_key: str = ""
    openrouter_model: str = "nvidia/nemotron-3.5-lightning:free"
    paid_llm_api_key: str = ""
    paid_llm_base_url: str = ""
    paid_llm_model: str = ""
    daily_global_model_call_cap: int = 200
    llm_total_timeout_seconds: float = 15.0

    turnstile_site_key: str = "1x00000000000000000000AA"
    turnstile_secret_key: str = ""
    turnstile_verify_url: str = "https://challenges.cloudflare.com/turnstile/v0/siteverify"

    frontend_dist_dir: str = "frontend/dist"

    @property
    def session_cookie_name(self) -> str:
        # __Host- prefix requires Secure, Path=/, and no Domain attribute (enforced over HTTPS)
        return "__Host-briefready_session" if self.cookie_secure else "briefready_session"

    @property
    def allowed_origins(self) -> set[str]:
        origins = {self.app_origin.rstrip("/")}
        if self.app_env in {"development", "test"}:
            origins.update(
                {"http://localhost:5173", "http://localhost:8000", "http://127.0.0.1:8000"}
            )
        return origins


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

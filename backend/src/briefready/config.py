from __future__ import annotations

import logging
from functools import lru_cache
from typing import Literal, Self

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

TURNSTILE_TEST_SITE_KEY = "1x00000000000000000000AA"
TURNSTILE_TEST_SECRETS = frozenset(
    {
        "1x0000000000000000000000000000000AA",
        "2x0000000000000000000000000000000AA",
        "3x0000000000000000000000000000000AA",
    }
)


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
    trusted_proxy_hops: int = 1
    max_body_bytes: int = 65_536  # 64 KB
    max_projects_per_workspace: int = 100
    max_questions_per_project: int = 50
    max_checklist_per_project: int = 200
    max_scope_versions_per_project: int = 50
    max_messages_per_project: int = 100

    ai_mode: Literal["mock", "prototype", "live"] = "mock"
    openrouter_api_key: str = ""
    openrouter_model: str = "nvidia/nemotron-3.5-lightning:free"
    paid_llm_api_key: str = ""
    paid_llm_base_url: str = ""
    paid_llm_model: str = ""
    daily_global_model_call_cap: int = 200
    llm_total_timeout_seconds: float = 15.0

    turnstile_enabled: bool = True
    turnstile_site_key: str = "1x00000000000000000000AA"
    turnstile_secret_key: str = ""
    turnstile_verify_url: str = "https://challenges.cloudflare.com/turnstile/v0/siteverify"

    frontend_dist_dir: str = "frontend/dist"

    @field_validator("database_url", "database_migration_url", "database_purge_url", mode="before")
    @classmethod
    def normalize_postgres_scheme(cls, v: object) -> object:
        if not isinstance(v, str):
            return v
        if v.startswith("postgres://"):
            return "postgresql+psycopg://" + v.removeprefix("postgres://")
        if v.startswith("postgresql://"):
            return "postgresql+psycopg://" + v.removeprefix("postgresql://")
        return v

    @model_validator(mode="after")
    def validate_production_security(self) -> Self:
        if self.trusted_proxy_hops < 1:
            raise ValueError("TRUSTED_PROXY_HOPS must be >= 1.")
        if self.app_env != "production":
            return self
        errors: list[str] = []
        if not self.cookie_secure:
            errors.append("COOKIE_SECURE must be true in production.")
        if not self.app_origin.startswith("https://"):
            errors.append("APP_ORIGIN must use https:// in production.")
        if len(self.ip_hash_secret) < 32:
            errors.append("IP_HASH_SECRET must be at least 32 characters in production.")
        if max(len(self.purge_cron_secret), len(self.cron_secret)) < 32:
            errors.append("PURGE_CRON_SECRET or CRON_SECRET must be >= 32 characters in prod.")
        if self.turnstile_enabled:
            if not self.turnstile_secret_key or self.turnstile_secret_key in TURNSTILE_TEST_SECRETS:
                errors.append("TURNSTILE_SECRET_KEY must be a real key in production.")
            if not self.turnstile_site_key or self.turnstile_site_key == TURNSTILE_TEST_SITE_KEY:
                errors.append("TURNSTILE_SITE_KEY must be a real key in production.")
        else:
            logging.getLogger("briefready.config").warning(
                "turnstile_disabled_in_production: "
                "enable TURNSTILE_ENABLED=true once domain is ready"
            )
        if (
            self.ai_mode == "live"
            and self.paid_llm_base_url
            and not self.paid_llm_base_url.startswith("https://")
        ):
            errors.append("PAID_LLM_BASE_URL must use https:// in production.")
        if errors:
            raise ValueError("Invalid production configuration: " + " ".join(errors))
        return self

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

"""Application configuration loaded from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_PLACEHOLDER_MARKERS = (
    "change_me",
    "replace_with",
    "dev-secret",
    "insecure",
    "placeholder",
)


class Settings(BaseSettings):
    """Runtime settings for the SQIP modular monolith backend."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_ENV) if ROOT_ENV.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Product Defect Investigation Intelligence Platform (SQIP)"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173"

    database_url: str = Field(default="")
    migrator_database_url: str = Field(default="")
    jwt_secret_key: str = Field(default="")
    auth_login_account_rate_limit_attempts: int = 5
    auth_login_ip_rate_limit_attempts: int = 100
    auth_register_ip_rate_limit_attempts: int = 60
    auth_rate_limit_window_seconds: int = 60
    storage_root: str = str(Path(__file__).resolve().parents[3] / "storage")
    max_upload_bytes: int = 100 * 1024 * 1024  # 100 MB default
    max_zip_uncompressed_bytes: int = 250 * 1024 * 1024  # 250 MB decompression guard
    max_pdf_pages: int = 200
    max_tabular_inspect_rows: int = 200_000

    # Replaceable Retrieval & Model Provider configuration (Milestone 6 / 7)
    embedding_provider: str = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_provider: str = "fastembed"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    colbert_model: str = "answerdotai/answerai-colbert-small-v1"
    llm_provider: str = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "gemma3:latest"

    @model_validator(mode="after")
    def validate_security_settings(self) -> Settings:
        env_norm = self.app_env.strip().lower()
        is_dev_or_test = env_norm in {"development", "dev", "test"}

        if not self.database_url.strip():
            raise ValueError("DATABASE_URL must be explicitly configured (no hardcoded fallback).")
        if not self.migrator_database_url.strip():
            raise ValueError(
                "MIGRATOR_DATABASE_URL must be explicitly configured (no hardcoded fallback)."
            )
        if not self.jwt_secret_key.strip():
            raise ValueError(
                "JWT_SECRET_KEY must be explicitly configured (no hardcoded fallback)."
            )

        if not is_dev_or_test:
            if len(self.jwt_secret_key.strip()) < 32 or any(
                m in self.jwt_secret_key.lower() for m in _PLACEHOLDER_MARKERS
            ):
                raise ValueError(
                    "Non-development deployment requires strong JWT_SECRET_KEY (>= 32 chars, "
                    "non-placeholder)."
                )
            for label, dsn in (
                ("DATABASE_URL", self.database_url),
                ("MIGRATOR_DATABASE_URL", self.migrator_database_url),
            ):
                if any(m in dsn.lower() for m in _PLACEHOLDER_MARKERS):
                    raise ValueError(
                        f"Non-development deployment refuses placeholder credentials in {label}."
                    )
            db_username = (urlsplit(self.database_url).username or "").strip().lower()
            if db_username in {"sqip_migrator", "postgres"}:
                raise ValueError(
                    "Runtime DATABASE_URL must not run as sqip_migrator or postgres superuser."
                )

        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

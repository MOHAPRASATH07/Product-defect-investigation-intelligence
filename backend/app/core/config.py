"""Application configuration loaded from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"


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

    database_url: str = Field(
        default="postgresql+psycopg://sqip_app:change_me_local_app@localhost:5432/sqip"
    )
    migrator_database_url: str = Field(
        default="postgresql+psycopg://sqip_migrator:change_me_local_migrator@localhost:5432/sqip"
    )
    jwt_secret_key: str = "change_me_generate_strong_secret_before_milestone_1"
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

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

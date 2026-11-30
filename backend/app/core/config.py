"""Application settings loaded from environment / .env (pydantic-settings).

No secret has a usable default: database passwords and the JWT secret must be
provided through the environment. The OpenRouter key may be empty, in which
case the LLM gateway reports itself unconfigured instead of failing obscurely.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    app_host: str = "127.0.0.1"
    app_port: int = 8000

    jwt_secret: str = Field(default="", description="HS256 signing secret")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    business_db_host: str = "127.0.0.1"
    business_db_port: int = 3306
    business_db_name: str = "a_ashfaque_dev"
    business_db_user: str = "secapp_ro"
    business_db_password: str = ""

    app_db_host: str = "127.0.0.1"
    app_db_port: int = 5432
    app_db_name: str = "security_assistant_app"
    app_db_user: str = "secapp_app"
    app_db_password: str = ""

    redis_url: str = "redis://127.0.0.1:6379/0"
    qdrant_url: str = "http://127.0.0.1:6333"

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model_routing: str = "openai/gpt-4o-mini"
    openrouter_model_planning: str = "openai/gpt-4o-mini"
    openrouter_model_sql: str = "openai/gpt-4o"
    openrouter_model_rag: str = "openai/gpt-4o-mini"
    openrouter_model_verification: str = "openai/gpt-4o-mini"
    openrouter_model_response: str = "openai/gpt-4o-mini"
    openrouter_allowed_providers: str = "OpenAI,Anthropic,Google,Meta"
    openrouter_timeout_seconds: float = 60.0
    openrouter_max_retries: int = 2

    schema_catalog_path: str = "docs/schema_catalog.json"

    # --- Phase 4: document RAG + spreadsheet analysis ---
    document_storage_dir: str = "storage/documents"
    document_max_size_mb: int = 20
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    qdrant_documents_collection: str = "documents"
    rag_top_k: int = 5
    rag_candidate_k: int = 30
    rag_min_dense_score: float = 0.22
    chunk_target_chars: int = 800
    chunk_overlap_chars: int = 100
    spreadsheet_max_rows: int = 20000

    @property
    def document_storage_root(self) -> Path:
        p = Path(self.document_storage_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def business_db_url(self) -> str:
        return (
            f"mariadb+pymysql://{self.business_db_user}:{self.business_db_password}"
            f"@{self.business_db_host}:{self.business_db_port}/{self.business_db_name}"
        )

    @property
    def app_db_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.app_db_user}:{self.app_db_password}"
            f"@{self.app_db_host}:{self.app_db_port}/{self.app_db_name}"
        )

    @property
    def catalog_file(self) -> Path:
        p = Path(self.schema_catalog_path)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def allowed_providers(self) -> list[str]:
        return [p.strip() for p in self.openrouter_allowed_providers.split(",") if p.strip()]

    def model_for(self, task: str) -> str:
        mapping = {
            "routing": self.openrouter_model_routing,
            "planning": self.openrouter_model_planning,
            "sql": self.openrouter_model_sql,
            "rag": self.openrouter_model_rag,
            "verification": self.openrouter_model_verification,
            "response": self.openrouter_model_response,
        }
        if task not in mapping:
            raise ValueError(f"Unknown LLM task: {task!r}")
        return mapping[task]


@lru_cache
def get_settings() -> Settings:
    return Settings()

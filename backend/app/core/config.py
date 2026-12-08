"""Application settings loaded from environment / .env (pydantic-settings).

No secret has a usable default: database passwords and the JWT secret must be
provided through the environment. The OpenRouter key may be empty, in which
case the LLM gateway reports itself unconfigured instead of failing obscurely.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from app.llm.task_policy import TaskPolicy, validate_task_policies
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings,
                                   env_settings, dotenv_settings, file_secret_settings):
        """Prefer explicitly configured .env LLM settings over injected secrets.

        Keep normal environment precedence for database, security and deployment
        settings. Missing .env LLM fields may still use the process environment;
        an explicitly empty API key or fallback list takes precedence as well.
        Explicit constructor values remain highest priority.
        """
        def llm_dotenv_settings():
            return {name: value for name, value in dotenv_settings().items()
                    if name in settings_cls.model_fields
                    and name.startswith(("gemini_", "openrouter_", "llm_"))}
        return (init_settings, llm_dotenv_settings, env_settings,
                dotenv_settings, file_secret_settings)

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

    # --- LLM provider selection (Phase 6 follow-up: Gemini support) ---
    # LLM_PRIMARY_PROVIDER picks which provider the gateway tries first
    # ("openrouter" | "gemini"). Default stays "openrouter" so existing
    # deployments see no behaviour change. The gateway fails over ONCE to
    # the other provider on transient errors (HTTP 429 / 5xx / timeout)
    # when that provider's key is configured; see app/llm/gateway.py.
    llm_primary_provider: str = "openrouter"

    # Google Gemini via its OpenAI-compatible endpoint. The key is read
    # ONLY from the environment / .env (GEMINI_API_KEY) — it is never
    # stored in code or in this repo.
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_fallback_models: str = "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-flash-lite-latest"
    openrouter_fallback_models: str = ""
    llm_model_cooldown_seconds: float = 60.0
    llm_shared_runtime_enabled: bool = False  # opt-in pending deployment evaluation
    llm_http_attempt_limit: int = Field(default=8, ge=0, le=100)
    llm_task_policies: dict[str, TaskPolicy] = Field(default_factory=dict)

    @field_validator("llm_task_policies")
    @classmethod
    def check_llm_task_policies(cls, value):
        return validate_task_policies(value)
    llm_retry_max_wait_seconds: float = Field(default=8.0, ge=0, le=60)
    llm_retry_after_cooldown_cap_seconds: float = Field(default=300.0, ge=0, le=3600)
    sql_approved_queries_enabled: bool = False  # legacy setting; production SQL is always generated
    sql_schema_drift_check: bool = False
    sql_schema_detailed_drift_check: bool = False  # optional types/indexes comparison
    sql_semantic_review_enabled: bool = True
    routing_scope_review_enabled: bool = True
    sql_independent_planning_enabled: bool = False
    sql_candidate_count: int = Field(default=1, ge=1, le=3)
    sql_joint_planning_enabled: bool = True  # independent candidate review remains mandatory
    adaptive_execution_enabled: bool = True  # conservative route-specific execution
    sql_adaptive_candidates_enabled: bool = True  # generate alternatives only on failure
    sql_fast_response_enabled: bool = True  # verified empty/numeric scalar results
    llm_turn_budget_seconds: float = Field(default=45.0, ge=5, le=300)
    llm_turn_http_attempt_limit: int = Field(default=0, ge=0, le=1000)
    llm_turn_reported_token_limit: int = Field(default=0, ge=0, le=10_000_000)
    # Serialized UTF-8 input bytes, not model tokens. Zero disables enforcement.
    llm_input_budget_bytes: int = Field(default=0, ge=0, le=50_000_000)
    hybrid_parallel_enabled: bool = True
    sql_symbolic_enabled: bool = True  # supported contracts compile deterministically
    sql_semantic_requirements_enabled: bool = True  # independent intent before SQL generation
    # Per-task overrides; empty string means "use gemini_model".
    gemini_model_routing: str = ""
    gemini_model_planning: str = ""
    gemini_model_sql: str = ""
    gemini_model_rag: str = ""
    gemini_model_verification: str = ""
    gemini_model_response: str = ""
    gemini_timeout_seconds: float = 60.0
    gemini_max_retries: int = 2
    # gemini-2.5-flash spends output tokens on internal "thinking" before
    # any visible text; a small max_tokens can therefore return EMPTY
    # visible output. Gemini calls always carry at least this budget
    # (floor: 2048, comfortably >= the 1024 minimum) unless the caller
    # explicitly requests more. See docs/gemini_provider.md.
    gemini_max_tokens: int = 2048

    company_profile_path: str = "company_profiles/security_company/profile.json"
    company_deployment_id: str = Field(default="", pattern=r"^(?:[0-9a-f]{32})?$")
    company_require_bound_tokens: bool = True
    company_membership_required: bool = False  # enable only after operator provisioning
    company_require_scoped_records: bool = False  # legacy records require reviewed migration
    company_pilot_enabled: bool = False  # separate, operator-prepared admin-only deployment
    company_onboarding_ui_enabled: bool = False  # explicit operator opt-in for private drafts
    schema_catalog_path: str = "docs/schema_catalog.json"
    semantic_table_review_ui_enabled: bool = False  # explicitly enable current-company review
    benchmark_relationship_suite_enabled: bool = False  # optional FK smoke suite
    benchmark_structural_suite_enabled: bool = False  # separate catalog-derived smoke suite
    semantic_schema_rank_enabled: bool = False  # optional local embedding hints, no hard pruning
    progressive_schema_selection_enabled: bool = False  # opt-in after live evaluation
    progressive_schema_top_k: int = Field(default=8, ge=2, le=50)
    semantic_table_registry_enabled: bool = False  # reviewed descriptive hints; admin-only initially
    schema_semantic_enabled: bool = True
    schema_min_semantic_score: float = 0.30
    rag_adaptive_enabled: bool = True
    rag_evidence_recovery_enabled: bool = False  # opt-in pending live recall evaluation

    # --- Phase 4: document RAG + spreadsheet analysis ---
    document_storage_dir: str = "storage/documents"
    document_max_size_mb: int = 20
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    qdrant_documents_collection: str = "documents"
    rag_top_k: int = Field(default=5, ge=1, le=30)
    rag_candidate_k: int = Field(default=30, ge=1, le=100)
    rag_min_dense_score: float = Field(default=0.22, ge=0, le=1)
    chunk_target_chars: int = 800
    chunk_overlap_chars: int = 100
    spreadsheet_max_rows: int = 20000

    @property
    def document_storage_root(self) -> Path:
        p = Path(self.document_storage_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def business_db_url(self) -> str:
        from sqlalchemy.engine import URL
        return URL.create("mariadb+pymysql",username=self.business_db_user,password=self.business_db_password,
                          host=self.business_db_host,port=self.business_db_port,database=self.business_db_name).render_as_string(hide_password=False)

    @property
    def app_db_url(self) -> str:
        from sqlalchemy.engine import URL
        return URL.create("postgresql+psycopg",username=self.app_db_user,password=self.app_db_password,
                          host=self.app_db_host,port=self.app_db_port,database=self.app_db_name).render_as_string(hide_password=False)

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

    def gemini_model_for(self, task: str) -> str:
        """Per-task Gemini model; GEMINI_MODEL_<TASK> overrides GEMINI_MODEL."""
        mapping = {
            "routing": self.gemini_model_routing,
            "planning": self.gemini_model_planning,
            "sql": self.gemini_model_sql,
            "rag": self.gemini_model_rag,
            "verification": self.gemini_model_verification,
            "response": self.gemini_model_response,
        }
        if task not in mapping:
            raise ValueError(f"Unknown LLM task: {task!r}")
        return mapping[task] or self.gemini_model

    def model_for_provider(self, provider: str, task: str) -> str:
        if provider == "gemini":
            return self.gemini_model_for(task)
        if provider == "openrouter":
            return self.model_for(task)
        raise ValueError(f"Unknown LLM provider: {provider!r}")

    @property
    def primary_provider(self) -> str:
        """Normalised LLM_PRIMARY_PROVIDER ('openrouter' unless set to gemini)."""
        return "gemini" if self.llm_primary_provider.strip().lower() == "gemini" else "openrouter"

    def provider_configured(self, provider: str) -> bool:
        if provider == "gemini":
            return bool(self.gemini_api_key)
        if provider == "openrouter":
            return bool(self.openrouter_api_key)
        raise ValueError(f"Unknown LLM provider: {provider!r}")


@lru_cache
def get_settings() -> Settings:
    return Settings()
